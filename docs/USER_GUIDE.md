# User Guide

## Concepts in 30 seconds

- **Disk / partition** — physical storage.
- **PV (Physical Volume)** — a disk prepared for LVM (`pvcreate`).
- **VG (Volume Group)** — a pool made of one or more PVs (`vgcreate`).
- **LV (Logical Volume)** — a slice of the pool you format and mount (`lvcreate`).
- **Snapshot** — a point-in-time copy of an LV that grows with changes.

LVM Studio shows this hierarchy from your real system and builds each
operation as a **plan**: the exact commands, warnings, and a confirmation
token. Nothing runs during preview.

## GUI workflow

1. Launch `lvm-studio-gui`. The left panel lists disks; system, mounted,
   and existing-PV disks are locked with the reason shown.
2. Pick an operation tab: **Create LV**, **Extend LV**, **Snapshot**, or
   **New VG** (tick candidate disks on the left for a new VG).
3. Read the preview panel: exact commands, in order. Privileged steps will
   ask for authentication via `pkexec` when applied.
4. Click **Apply plan…**, re-read the commands in the dialog, tick the
   backup/target check, and type the exact confirmation token
   (e.g. `vg_data/lv_projects`, or the device path for a new VG).
5. The executor revalidates against a fresh scan before running anything,
   stops at the first failure, verifies with `lvs`/`df -h`, and writes an
   audit entry to `~/.local/state/lvm-studio/audit.log`.

Demo mode (`--demo`) uses labelled sample data and can never apply.

## CLI workflow

```bash
lvm-studio scan
lvm-studio plan-init --vg vg_data --pv /dev/sdb
lvm-studio plan-create-lv --vg vg_data --lv lv_projects --size 10G --fs ext4 --mount /mnt/projects
lvm-studio plan-extend-lv --vg vg_data --lv lv_projects --add 5G
lvm-studio plan-snapshot --vg vg_data --lv lv_projects --size 2G
```

Plans print a preview plus the exact `--apply --confirm <token>` needed to
execute. Without `--apply`, nothing is executed.

## If something fails mid-plan

Execution stops at the first failing command and reports which steps ran.
There is no automatic rollback (for storage operations a fake rollback is
more dangerous than none). Check the audit log, inspect the real state with
`pvs`/`vgs`/`lvs`, and fix forward manually.

Partial failures report each step as success/failed/skipped/unknown with recovery guidance; nothing is automatically rolled back.
