# Changelog

All notable changes to LVM Studio are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); versions follow SemVer.

## [Unreleased]

### Added
- "+ New VG" button next to the volume-group selector, opening the
  New VG tab directly (creating a VG was previously only discoverable
  through the tab).

- "Scan with privileges" button: when PV/VG/LV listing needs privileges,
  the GUI offers a pkexec read-only scan (pvs/vgs/lvs only) instead of
  requiring the whole GUI to run as root.

### Fixed
- Scanner no longer reports "LVM tools not found" when pvs/vgs/lvs fail
  for lack of privileges (Fedora non-root: exit 5, Permission denied on
  /run/lock/lvm — found in the VM lab test). Status is now classified
  ok/missing/permission/error, with a read-only --nolocking retry, and
  the GUI/safety messages say which case it is.

### Planned
- PySide6 desktop GUI bound to the real read-only scan
- Guarded execution (plan → confirm → apply → verify) tested on loop devices in a VM
- Packaging: `.deb` and AppImage

## [Unreleased]

### Verified
- Loop-device integration test passed on real LVM in a Fedora VMware VM
  (2026-12-20): full lifecycle init → create LV (ext4) → extend → snapshot,
  1 passed in 5.07s. Unit suite in the same VM: 33 passed, 1 skipped.

## [0.5.1] - 2026-12-20

### Added
- Hardening plan and final report (`docs/V0.5.1_HARDENING_PLAN.md`,
  `docs/V0.5.1_FINAL_REPORT.md`), privilege/TOCTOU analysis
  (`docs/PRIVILEGE_MODEL.md`), integration-testing guide.
- Device identity now includes `maj:min` and serial/WWN in the preview
  fingerprint, revalidated at apply time.
- Structured partial-failure reporting: per-step success/failed/skipped/
  unknown states, recovery guidance, resulting-state summary; timeout and
  pkexec-cancellation classification; GUI per-step progress (no invented
  percentages) and close-while-applying guard.
- Integration test: unique per-run resource names, ownership-verified
  cleanup, diagnostics preserved on failure.

### Changed
- No new operations, no license change, nothing published.

## [0.5.0] - 2026-12-20

### Added
- Full technical audit (`docs/TECHNICAL_AUDIT.md`) with classified findings.
- Executor preflight revalidation (`safety.py`): fresh-scan checks for
  system/mounted/existing-PV targets, device identity fingerprint, VG/LV
  existence, and VG free space — the GUI is no longer the only boundary.
- GUI: storage hierarchy tree (PVs → VGs → LVs), dashboard summary,
  asynchronous apply on a worker thread with busy state.
- Docs: CONTRIBUTING, SECURITY, INSTALLATION, USER_GUIDE, DEVELOPMENT;
  GitHub issue/PR templates; CI now runs ruff, mypy, and offscreen GUI tests.
- Safety and GUI workflow tests (28 passing, 1 integration skip).

### Changed
- Confirmation token for LV operations is now `vg/lv`.
- Preview shows exact commands (privileged steps via pkexec), no `sudo` prefix.
- `mkfs` uses explicit force flags, visible in the preview.
- Audit-log failures are surfaced instead of swallowed; log file is `0600`.
- Single scanner implementation; README CI badge removed until publication.

## [0.4.0] - 2026-12-20

### Added
- Guarded executor (`executor.py`): typed confirmation matching the plan token,
  command allow-list, shell-metacharacter rejection, stop-on-first-failure with
  partial-state reporting, JSON-lines audit log, pkexec escalation for
  privileged steps only.
- GUI Apply dialog (exact commands, typed token, backup/target checkbox;
  disabled in demo mode) and CLI `--apply --confirm`.
- Executor unit tests with a fake runner (15 tests passing total) and a
  loop-device integration test (`LVM_STUDIO_INTEGRATION=1`, lab VM only).
  It could not run in the development container (no loop devices), so lab
  verification is still pending and stated as such.

## [0.3.0] - 2026-12-20

### Added
- PySide6 desktop GUI (`lvm-studio-gui`) bound to the real read-only scan,
  with `--demo` sample-data mode and `--screenshot` for documentation.
- Storage model (`models.py`) and scanner (`scanner.py`): lsblk + LVM JSON
  parsing, system-disk detection/locking, PV-candidate filtering.
- VG pool visualisation, operation tabs (create/extend/snapshot/new VG),
  plan preview with copy-to-clipboard.
- Parser/model tests (9 tests total).

### Changed
- Plan messages are now in English, matching the GUI and documentation.

## [0.2.0] - 2026-12-20

### Changed
- Reframed from a quick prototype into a professional, CV-grade project:
  `src/` layout, `pyproject.toml`, CI, license, architecture/safety/roadmap docs.
- Renamed to **LVM Studio** (working name, to confirm).

## [0.1.0] - 2026-12-20

### Added
- Interactive interface demo (sample data): Disk → PV → VG → LV, pool visualisation,
  create / extend / snapshot / new VG with exact command preview.
- Python core: read-only scan (`lsblk`, `pvs/vgs/lvs` JSON) and validated
  command plans. No destructive command is executed.
- Unit tests, including rejection of shell-injection style input.
