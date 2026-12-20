"""Read-only collection of the storage layout.

lsblk works unprivileged; pvs/vgs/lvs may need privileges on some
 distributions (Fedora: /run/lock/lvm and /dev/mapper/control are
root-only). That case is reported as lvm_status="permission", never
confused with the tools being missing.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from .models import Disk, StorageSnapshot, parse_lsblk, parse_lvm_reports

LSBLK_CMD = ["lsblk", "-o", "NAME,MAJ:MIN,SIZE,TYPE,FSTYPE,SERIAL,WWN,MOUNTPOINTS", "-J"]
PVS_CMD = ["pvs", "--reportformat", "json", "--units", "g", "--nosuffix",
           "-o", "pv_name,vg_name,pv_size,pv_free"]
VGS_CMD = ["vgs", "--reportformat", "json", "--units", "g", "--nosuffix",
           "-o", "vg_name,vg_size,vg_free,pv_count,lv_count"]
LVS_CMD = ["lvs", "--reportformat", "json", "--units", "g", "--nosuffix",
           "-o", "lv_name,vg_name,lv_size,lv_attr,origin"]


def _json(cmd: list[str]) -> dict | None:
    data, _status = _json_status(cmd)
    return data


def _json_status(cmd: list[str]) -> tuple[dict | None, str]:
    if not shutil.which(cmd[0]):
        return None, "missing"
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None, "error"
    if proc.returncode != 0 or not proc.stdout.strip():
        stderr = (proc.stderr or "").lower()
        if "permission denied" in stderr or "non-root" in stderr:
            return None, "permission"
        return None, "error"
    try:
        return json.loads(proc.stdout), "ok"
    except json.JSONDecodeError:
        return None, "error"


def _lvm_report(cmd: list[str]) -> tuple[dict | None, str]:
    data, status = _json_status(cmd)
    if status == "permission":
        # Read-only retry without locking: enough to list metadata on
        # some systems, still never writes anything.
        data, retry_status = _json_status([cmd[0], "--nolocking", *cmd[1:]])
        if retry_status == "ok":
            return data, "ok"
    return data, status


def collect_snapshot_privileged() -> StorageSnapshot:
    """Read PV/VG/LV state via pkexec (read-only commands only).

    For systems where pvs/vgs/lvs need privileges (Fedora non-root).
    Authentication is handled by polkit; cancelling leaves the plain
    snapshot untouched. Only the three allow-listed report commands run.
    """
    lsblk = _json(LSBLK_CMD)
    disks = parse_lsblk(lsblk) if lsblk else []
    if not shutil.which("pkexec"):
        return StorageSnapshot(disks=disks, lvm_status="error",
                               source="privileged scan")
    reports = []
    for cmd in (PVS_CMD, VGS_CMD, LVS_CMD):
        data, status = _json_status(["pkexec", *cmd])
        if status != "ok" or data is None:
            return StorageSnapshot(
                disks=disks,
                lvm_status="permission" if status == "permission" else "error",
                source="privileged scan")
        reports.append(data)
    pv_list, vg_list, lv_list = parse_lvm_reports(*reports)
    return StorageSnapshot(
        disks=disks, pvs=pv_list, vgs=vg_list, lvs=lv_list,
        lvm_available=True, lvm_status="ok", source="privileged scan")


def collect_snapshot() -> StorageSnapshot:
    lsblk = _json(LSBLK_CMD)
    disks = parse_lsblk(lsblk) if lsblk else []
    (pvs, s1), (vgs, s2), (lvs, s3) = (
        _lvm_report(PVS_CMD), _lvm_report(VGS_CMD), _lvm_report(LVS_CMD))
    statuses = {s1, s2, s3}
    if statuses == {"ok"} and pvs is not None and vgs is not None and lvs is not None:
        pv_list, vg_list, lv_list = parse_lvm_reports(pvs, vgs, lvs)
        # --nolocking can "succeed" with empty reports when metadata is
        # unreadable (Fedora VM lab test). lsblk seeing an LVM2_member
        # while pvs reports nothing means we still lack privileges.
        has_lvm_member = any(
            node.fstype == "LVM2_member"
            for disk in disks for node in disk.walk())
        if has_lvm_member and not pv_list:
            return StorageSnapshot(
                disks=disks, lvm_available=False, lvm_status="permission",
                source="real scan")
        return StorageSnapshot(
            disks=disks, pvs=pv_list, vgs=vg_list, lvs=lv_list,
            lvm_available=True, lvm_status="ok", source="real scan")
    status = ("missing" if "missing" in statuses
              else "permission" if "permission" in statuses else "error")
    return StorageSnapshot(
        disks=disks, lvm_available=False, lvm_status=status, source="real scan")


def sample_snapshot() -> StorageSnapshot:
    """Clearly-labelled sample data, for demos and screenshots only."""
    disks = [
        Disk("sda", "120G", "disk", children=[
            Disk("sda1", "1G", "part", "vfat", ["/boot/efi"]),
            Disk("sda2", "119G", "part", "ext4", ["/"]),
        ]),
        Disk("sdb", "20G", "disk", "LVM2_member", maj_min="8:16", serial="DEMO-SDB"),
        Disk("sdc", "10G", "disk", maj_min="8:32", serial="DEMO-SDC"),
    ]
    from .models import LogicalVolume, PhysicalVolume, VolumeGroup

    return StorageSnapshot(
        disks=disks,
        pvs=[PhysicalVolume("/dev/sdb", "vg_data", 20.0, 5.0)],
        vgs=[VolumeGroup("vg_data", 20.0, 5.0, pv_count=1, lv_count=2)],
        lvs=[
            LogicalVolume("lv_home", "vg_data", 10.0),
            LogicalVolume("lv_backup", "vg_data", 5.0),
        ],
        lvm_available=True, lvm_status="ok",
        source="demo data",
    )
