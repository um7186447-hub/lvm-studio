"""Preflight revalidation: the executor's independent safety boundary.

A plan is built from a preview-time snapshot. Before anything runs, the
executor takes a *fresh* snapshot and checks the plan against reality:
targets still exist, are still the same devices, are not system/mounted,
and the VG still has room. The GUI's locking is a convenience; this module
is the guarantee.
"""
from __future__ import annotations

from .core import Plan
from .models import Disk, StorageSnapshot

EPSILON_GB = 0.02  # LVM rounds to physical extents (usually 4 MiB)


def _find_device(snapshot: StorageSnapshot, path: str) -> Disk | None:
    for disk in snapshot.disks:
        for node in disk.walk():
            if node.path == path:
                return node
    return None


def preflight(plan: Plan, snapshot: StorageSnapshot) -> list[str]:
    """Return a list of blocking problems; empty means safe to apply."""
    errors: list[str] = []

    if snapshot.source == "demo data":
        return ["Refusing to apply against demo data."]
    if not snapshot.disks:
        return ["Could not read block devices (lsblk unavailable); refusing to apply."]

    if plan.kind == "init":
        existing_vgs = {vg.name for vg in snapshot.vgs}
        if plan.vg in existing_vgs:
            errors.append(f"Volume group {plan.vg!r} already exists.")
        for path in plan.devices:
            device = _find_device(snapshot, path)
            if device is None:
                errors.append(f"Device {path} no longer exists.")
                continue
            if device.is_system:
                errors.append(f"{path} is a system disk (hosts /, /boot or EFI) — locked.")
            if device.is_mounted:
                errors.append(f"{path} is mounted ({', '.join(device.mountpoints)}) — locked.")
            if device.fstype == "LVM2_member":
                errors.append(f"{path} is already an LVM physical volume.")
            if device.type not in {"disk", "part", "loop"}:
                errors.append(f"{path} is a {device.type}, not a disk/partition.")
            expected = plan.expected_devices.get(path)
            if expected:
                exp_size, exp_type, exp_fstype, exp_majmin, exp_serial = expected
                actual = (device.size, device.type, device.fstype or "",
                          device.maj_min, device.serial)
                identity_changed = (
                    (device.size, device.type, device.fstype or "")
                    != (exp_size, exp_type, exp_fstype)
                    or (exp_majmin and device.maj_min != exp_majmin)
                    or (exp_serial and device.serial != exp_serial)
                )
                if identity_changed:
                    errors.append(
                        f"{path} identity changed since preview "
                        f"(was {expected}, now {actual}); re-preview before applying."
                    )
        return errors

    if plan.kind in {"create_lv", "extend_lv", "snapshot"}:
        if not snapshot.lvm_available:
            reason = {
                "missing": "LVM tools not installed",
                "permission": "LVM state needs privileges to read",
            }.get(snapshot.lvm_status, "LVM scan failed")
            return [f"{reason}; cannot revalidate VG/LV state. Refusing."]
        vg = next((v for v in snapshot.vgs if v.name == plan.vg), None)
        if vg is None:
            return [f"Volume group {plan.vg!r} no longer exists."]
        lv_names = {lv.name for lv in snapshot.lvs_in(plan.vg)}
        if plan.kind == "create_lv" and plan.lv in lv_names:
            errors.append(f"Logical volume {plan.vg}/{plan.lv} already exists.")
        if plan.kind in {"extend_lv", "snapshot"} and plan.lv not in lv_names:
            errors.append(f"Logical volume {plan.vg}/{plan.lv} no longer exists.")
        if plan.kind == "snapshot" and plan.target_name in lv_names:
            errors.append(f"Snapshot {plan.vg}/{plan.target_name} already exists.")
        if plan.size_gb > vg.free_gb + EPSILON_GB:
            errors.append(
                f"Not enough free space in {plan.vg}: need {plan.size_gb:g}G, "
                f"only {vg.free_gb:g}G free."
            )
        return errors

    return [f"Unknown plan kind {plan.kind!r}; refusing to apply."]
