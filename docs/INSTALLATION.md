# Installation

## Requirements

- Linux with `lsblk` (util-linux) — required for scanning
- `lvm2` (`pvs`, `vgs`, `lvs`, …) — required for LVM data and operations
- Python 3.10+
- `polkit` (`pkexec`) — required to apply plans as a non-root user
- PySide6 — only for the desktop GUI

No distribution packages are published yet (`.deb`/AppImage are on the
roadmap); installation is currently from source. Only Debian/Ubuntu-family
tooling has been used during development so far — other distributions are
untested, not claimed as supported.

## From source

```bash
git clone <repository-url> lvm-studio
cd lvm-studio
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[gui]"

lvm-studio scan          # CLI, read-only
lvm-studio-gui           # desktop GUI (real scan)
lvm-studio-gui --demo    # desktop GUI with labelled sample data
```

## First run safety check

1. Start with `--demo` and read the preview panel.
2. Run `lvm-studio scan` and compare with `lsblk` / `vgs` output.
3. Only apply plans on a lab VM with a throwaway disk until the
   loop-device integration test has passed on your setup
   (see [DEVELOPMENT.md](DEVELOPMENT.md)).

Supported environment today: Linux with the tools above, developed/tested on Debian/Ubuntu-family tooling; not production-ready and not yet lab-verified on real LVM.
