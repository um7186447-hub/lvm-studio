"""Read-only collection of the storage layout. No privileges required."""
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
    if not shutil.which(cmd[0]):
        return None
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def collect_snapshot() -> StorageSnapshot:
    lsblk = _json(LSBLK_CMD)
    disks = parse_lsblk(lsblk) if lsblk else []
    pvs, vgs, lvs = _json(PVS_CMD), _json(VGS_CMD), _json(LVS_CMD)
    lvm_available = pvs is not None and vgs is not None and lvs is not None
    if lvm_available and pvs is not None and vgs is not None and lvs is not None:
        pv_list, vg_list, lv_list = parse_lvm_reports(pvs, vgs, lvs)
    else:
        pv_list, vg_list, lv_list = [], [], []
    return StorageSnapshot(
        disks=disks, pvs=pv_list, vgs=vg_list, lvs=lv_list,
        lvm_available=lvm_available, source="real scan",
    )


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
        lvm_available=True,
        source="demo data",
    )
