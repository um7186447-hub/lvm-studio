# LVM Studio

**A safety-first graphical manager for Linux LVM — plan, preview, then apply.**

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-alpha-orange)

Managing LVM from the terminal means chaining `pvcreate`, `vgcreate`, `lvcreate`,
`lvextend --resizefs` and filesystem tools by hand — powerful, but one wrong device
name can destroy data. LVM Studio makes the storage layout visible
(**Disk → PV → VG → LV**), lets you build an operation graphically, and shows the
**exact commands** it will run before anything is executed.

> ⚠️ **Alpha software.** Execution is guarded (typed confirmation, command
> allow-list, audit log, pkexec) and the full lifecycle was lab-verified on a
> real loop device in a Fedora VM on 2026-12-20 (init → create LV → extend →
> snapshot, integration test passed). Still alpha: do not point it at disks
> holding data you care about without a backup.

## Features

| Capability | Status |
|---|---|
| Visual Disk → PV → VG → LV model with pool usage | ✅ demo (`demo/index.html`) |
| Read-only system scan (`lsblk`, `pvs`/`vgs`/`lvs` JSON) | ✅ |
| Plan: initialise PVs + create a VG | ✅ preview |
| Plan: create LV (+ `mkfs`, mount, fstab guidance) | ✅ preview |
| Plan: extend LV with `--resizefs` | ✅ preview |
| Plan: LV snapshot | ✅ preview |
| Input validation (names, sizes, devices; injection-safe) | ✅ tested |
| Desktop GUI (PySide6) on real scan data, system-disk locking, plan preview + copy | ✅ |
| Guarded execution: typed confirmation, preflight revalidation, allow-list, pkexec, audit log | ✅ (lab-verified 2026-12-20) |
| Windows backend (Storage Spaces) | 🗓 later |

## Safety model

LVM Studio borrows the *plan / apply* discipline of infrastructure tools:

1. **Read first** — inventory is read-only and needs no privileges.
2. **Plan** — every operation becomes an explicit, validated list of commands.
3. **Preview** — the user sees exactly what would run, with warnings.
4. **Confirm** — destructive steps (e.g. `pvcreate`) require typing the device name.
5. **Apply & verify** — execution through polkit, then `lvs`/`df -h` verification and an audit log.

The system disk is never offered as a PV candidate. See [docs/SAFETY.md](docs/SAFETY.md).

## Requirements

Linux, Python 3.10+, `lsblk` (util-linux), `lvm2` for LVM data/operations,
`polkit` (`pkexec`) to apply plans as a non-root user, PySide6 for the GUI.
See [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Quick start (development)

```bash
git clone https://github.com/um7186447-hub/lvm-studio.git
cd lvm-studio
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pip install -e ".[gui]"   # for the desktop GUI

lvm-studio scan
lvm-studio plan-init --vg vg_data --pv /dev/sdb --pv /dev/sdc
lvm-studio plan-create-lv --vg vg_data --lv lv_projects --size 10G --fs ext4 --mount /mnt/projects
lvm-studio plan-extend-lv --vg vg_data --lv lv_projects --add 5G
lvm-studio plan-snapshot --vg vg_data --lv lv_projects --size 2G

# Applying a plan requires typing the exact confirmation token from the preview:
lvm-studio plan-create-lv --vg vg_data --lv lv_projects --size 10G --apply --confirm vg_data/lv_projects

pytest -q

# Integration test on a throwaway loop device (lab VM, root, lvm2 installed):
sudo LVM_STUDIO_INTEGRATION=1 pytest tests/test_integration_loop.py -v
```

Launch the desktop GUI (real read-only scan of this machine), or try it with
labelled sample data:

```bash
lvm-studio-gui            # real scan
lvm-studio-gui --demo     # sample data, for demos/screenshots
```

![LVM Studio GUI (demo data)](docs/assets/gui-demo.png)


## Architecture

```mermaid
flowchart LR
    GUI["Desktop GUI (PySide6)"] --> Core["Core library<br/>models · validation · plans"]
    CLI["CLI"] --> Core
    Core --> Scan["Read-only scan<br/>lsblk · pvs/vgs/lvs --reportformat json"]
    Core --> Plan["Plan<br/>explicit command list"]
    Plan --> Preview["Preview + confirmation"]
    Preview --> Exec["Guarded executor<br/>pkexec · audit log"]
```

Details in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ·
Safety model in [docs/SAFETY.md](docs/SAFETY.md) ·
Technical audit in [docs/TECHNICAL_AUDIT.md](docs/TECHNICAL_AUDIT.md) ·
Installation in [docs/INSTALLATION.md](docs/INSTALLATION.md) ·
User guide in [docs/USER_GUIDE.md](docs/USER_GUIDE.md) ·
Roadmap in [docs/ROADMAP.md](docs/ROADMAP.md)

## Project layout

```
src/lvm_studio/   core library, CLI, PySide6 GUI, storage model, scanner
tests/            unit tests (plans, validation, injection rejection)
demo/             original HTML design demo (sample data, not the product)
docs/             architecture, safety model, roadmap
.github/          CI (lint + tests on Python 3.10–3.12)
```

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md)
and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Security reports:
[SECURITY.md](SECURITY.md). Never test destructive operations on a disk
that holds real data — use loop devices or a VM.

## License

MIT — see [LICENSE](LICENSE).
