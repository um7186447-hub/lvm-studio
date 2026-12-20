"""
LVM Studio core — Linux first, safety first.

This module never executes a destructive command. It scans the machine
(read-only) and builds validated plans: explicit command lists with warnings
and a confirmation token. Applying a plan is the executor's job
(lvm_studio.executor), and only after typed confirmation.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)([KMGTPE])$", re.IGNORECASE)
FILESYSTEMS = {"ext4", "xfs", "btrfs", "none"}


def valid_name(value: str, label: str) -> str:
    if not NAME_RE.match(value) or ".." in value:
        raise ValueError(f"{label} invalid: {value!r} (letters, digits, _ . - only)")
    return value


def valid_size(value: str) -> str:
    m = SIZE_RE.match(value.strip())
    if not m or float(m.group(1)) <= 0:
        raise ValueError(f"Invalid size: {value!r} (example: 10G, 512M, 1.5T)")
    return f"{m.group(1)}{m.group(2).upper()}"


_UNIT_GB = {"K": 1e-6, "M": 1e-3, "G": 1.0, "T": 1e3, "P": 1e6, "E": 1e9}


def size_to_gb(size: str) -> float:
    m = SIZE_RE.match(size.strip())
    if not m:
        raise ValueError(f"Invalid size: {size!r}")
    return float(m.group(1)) * _UNIT_GB[m.group(2).upper()]


def valid_device(value: str) -> str:
    if not re.match(r"^/dev/[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*)*$", value):
        raise ValueError(f"Invalid device: {value!r} (example: /dev/sdb, /dev/nvme0n1p2)")
    return value


@dataclass
class Plan:
    title: str
    commands: list[list[str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Exact text the user must type to apply this plan (device or LV name).
    confirm_token: str = ""
    destructive: bool = False
    # Structured metadata for executor preflight revalidation.
    kind: str = ""
    vg: str = ""
    lv: str = ""
    target_name: str = ""
    size_gb: float = 0.0
    devices: list[str] = field(default_factory=list)
    # path -> (size, type, fstype, maj:min, serial) recorded at preview time.
    expected_devices: dict[str, tuple[str, str, str, str, str]] = field(default_factory=dict)

    def render(self) -> str:
        lines = [f"# Plan: {self.title}",
                 "# Preview only — nothing has run. Privileged steps execute via pkexec.", ""]
        for warning in self.warnings:
            lines.append(f"# ⚠ {warning}")
        if self.warnings:
            lines.append("")
        for cmd in self.commands:
            lines.append(" ".join(cmd))
        return "\n".join(lines)


def plan_init(pvs: list[str], vg: str) -> Plan:
    """Create PV(s) then a VG. The most destructive plan: pvcreate wipes signatures."""
    vg = valid_name(vg, "VG name")
    devices = [valid_device(d) for d in pvs]
    if not devices:
        raise ValueError("Choose at least one disk/partition for the PV.")
    plan = Plan(
        title=f"Create VG {vg} on {', '.join(devices)}",
        warnings=[
            "pvcreate wipes existing signatures on the chosen disk.",
            "Double-check this is not the system disk.",
            "Back up first, and test on a lab disk before real hardware.",
        ],
        confirm_token=" ".join(devices),
        destructive=True,
        kind="init",
        vg=vg,
        devices=list(devices),
    )
    for dev in devices:
        plan.commands.append(["pvcreate", dev])
    plan.commands.append(["vgcreate", vg, *devices])
    plan.commands.append(["vgs", vg])
    return plan


def plan_create_lv(vg: str, lv: str, size: str, filesystem: str = "ext4",
                   mountpoint: str | None = None) -> Plan:
    vg, lv, size = valid_name(vg, "VG name"), valid_name(lv, "LV name"), valid_size(size)
    if filesystem not in FILESYSTEMS:
        raise ValueError(f"Unsupported filesystem: {filesystem} ({', '.join(sorted(FILESYSTEMS))})")
    plan = Plan(title=f"Create LV {lv} ({size}) in {vg}", confirm_token=f"{vg}/{lv}",
                destructive=True, kind="create_lv", vg=vg, lv=lv, size_gb=size_to_gb(size))
    plan.commands.append(["lvcreate", "-L", size, "-n", lv, vg])
    device = f"/dev/{vg}/{lv}"
    if filesystem != "none":
        force = {"ext4": "-F", "xfs": "-f", "btrfs": "-f"}[filesystem]
        plan.commands.append([f"mkfs.{filesystem}", force, device])
    if mountpoint:
        if not mountpoint.startswith("/") or ".." in mountpoint:
            raise ValueError(f"Invalid mount point: {mountpoint!r}")
        plan.commands.append(["mkdir", "-p", mountpoint])
        plan.commands.append(["mount", device, mountpoint])
        plan.warnings.append(
            f"For mounting at boot, add a line to /etc/fstab "
            f"(using the UUID of {device}, not just its name)."
        )
    plan.commands.append(["lvs", device])
    return plan


def plan_extend_lv(vg: str, lv: str, add: str) -> Plan:
    vg, lv, add = valid_name(vg, "VG name"), valid_name(lv, "LV name"), valid_size(add)
    device = f"/dev/{vg}/{lv}"
    return Plan(
        title=f"Extend {device} by +{add}",
        commands=[
            ["lvextend", "-L", f"+{add}", "--resizefs", device],
            ["lvs", device],
            ["df", "-h", device],
        ],
        warnings=["--resizefs also grows the filesystem (ext4/xfs/btrfs). Check VG free space first."],
        confirm_token=f"{vg}/{lv}",
        destructive=True,
        kind="extend_lv",
        vg=vg,
        lv=lv,
        size_gb=size_to_gb(add),
    )


def plan_snapshot(vg: str, lv: str, size: str, name: str | None = None) -> Plan:
    vg, lv, size = valid_name(vg, "VG name"), valid_name(lv, "LV name"), valid_size(size)
    snap = valid_name(name or f"{lv}_snap", "Snapshot name")
    return Plan(
        title=f"Snapshot {snap} of {vg}/{lv} ({size})",
        commands=[
            ["lvcreate", "--snapshot", "-L", size, "-n", snap, f"/dev/{vg}/{lv}"],
            ["lvs", f"/dev/{vg}/{snap}"],
        ],
        warnings=["A classic LVM snapshot fills up with changes: watch its usage (lvs, Data% column)."],
        confirm_token=f"{vg}/{lv}",
        destructive=True,
        kind="snapshot",
        vg=vg,
        lv=lv,
        target_name=snap,
        size_gb=size_to_gb(size),
    )


def scan() -> dict:
    """Read-only inventory as a plain dict (single scanner implementation)."""
    from dataclasses import asdict

    from .scanner import collect_snapshot

    return asdict(collect_snapshot())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LVM Studio — plan preview by default; --apply executes with typed confirmation.")
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("scan", help="Read-only inventory (lsblk + pvs/vgs/lvs)")

    p = sub.add_parser("plan-init", help="Plan: pvcreate + vgcreate")
    p.add_argument("--vg", required=True)
    p.add_argument("--pv", action="append", required=True, help="Repeatable: --pv /dev/sdb --pv /dev/sdc")

    p = sub.add_parser("plan-create-lv", help="Plan: lvcreate (+ mkfs + mount)")
    p.add_argument("--vg", required=True); p.add_argument("--lv", required=True)
    p.add_argument("--size", required=True); p.add_argument("--fs", default="ext4", choices=sorted(FILESYSTEMS))
    p.add_argument("--mount", default=None)

    p = sub.add_parser("plan-extend-lv", help="Plan: lvextend --resizefs")
    p.add_argument("--vg", required=True); p.add_argument("--lv", required=True); p.add_argument("--add", required=True)

    p = sub.add_parser("plan-snapshot", help="Plan: LV snapshot")
    p.add_argument("--vg", required=True); p.add_argument("--lv", required=True)
    p.add_argument("--size", required=True); p.add_argument("--name", default=None)

    for plan_parser in sub.choices.values():
        if plan_parser.prog.endswith(("plan-init", "plan-create-lv", "plan-extend-lv", "plan-snapshot")):
            plan_parser.add_argument("--apply", action="store_true",
                                     help="Execute the plan (requires --confirm with the exact token)")
            plan_parser.add_argument("--confirm", default=None,
                                     help="Typed confirmation token shown in the preview")
    args = parser.parse_args(argv)
    try:
        if args.action == "scan":
            print(json.dumps(scan(), indent=2, ensure_ascii=False))
        elif args.action in {"plan-init", "plan-create-lv", "plan-extend-lv", "plan-snapshot"}:
            if args.action == "plan-init":
                plan = plan_init(args.pv, args.vg)
            elif args.action == "plan-create-lv":
                plan = plan_create_lv(args.vg, args.lv, args.size, args.fs, args.mount)
            elif args.action == "plan-extend-lv":
                plan = plan_extend_lv(args.vg, args.lv, args.add)
            else:
                plan = plan_snapshot(args.vg, args.lv, args.size, args.name)
            print(plan.render())
            if args.apply:
                from .executor import ConfirmationError, ExecutorError, PlanExecutor

                try:
                    result = PlanExecutor().apply(plan, confirmation=args.confirm or "")
                except (ConfirmationError, ExecutorError) as exc:
                    print(f"Refused/failed: {exc}", file=sys.stderr)
                    return 3
                for step in result.steps:
                    print(f"[{step.returncode}] {' '.join(step.command)}")
                    if step.stdout:
                        print(step.stdout)
                print("Applied and verified. Audit log:", result.audit_path)
                if result.audit_error:
                    print(f"Warning: audit log could not be written: {result.audit_error}",
                          file=sys.stderr)
            else:
                print(f"\n# To apply, re-run with: --apply --confirm {plan.confirm_token!r}")
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
