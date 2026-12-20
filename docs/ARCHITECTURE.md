# Architecture

## Principle

Separate **deciding** from **doing**. The core library never executes a
destructive command; it produces a `Plan` — an explicit, validated list of
commands plus warnings. A future executor is the only component allowed to
run a plan, and only after user confirmation.

## Layers

| Layer | Responsibility | Privileges |
|---|---|---|
| GUI (PySide6) | Visualise Disk → PV → VG → LV, build operations | user |
| CLI | Same operations from the terminal, scriptable | user |
| Core (`lvm_studio.core`) | Validation, plan building, read-only scan | user |
| Executor | Run an approved plan via polkit, audit log, verify | root, per-action |

## Data sources (read-only)

- `lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS -J`
- `pvs/vgs/lvs --reportformat json` with explicit column lists

JSON output is parsed, never scraped from human tables, so locale and
column-width changes cannot break the model.

## Validation

All user input is validated before it reaches a plan:

- VG/LV names: `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`, no `..`
- Sizes: number + unit (`512M`, `10G`, `1.5T`), strictly positive
- Devices: must match `/dev/...`, no shell metacharacters
- Filesystems: allow-list (`ext4`, `xfs`, `btrfs`, `none`)
- Commands are argument lists, never shell strings — no injection surface.

## Future backends

The plan model is OS-agnostic. A Windows backend (Storage Spaces:
pool ≈ VG, virtual disk ≈ LV) can generate PowerShell plans behind the
same interface once the Linux version is solid.

Execution safety layers: plan validation → typed confirmation → preflight revalidation (identity incl. maj:min/serial) → allow-listed pkexec steps → verification → audit log. See [PRIVILEGE_MODEL.md](PRIVILEGE_MODEL.md).
