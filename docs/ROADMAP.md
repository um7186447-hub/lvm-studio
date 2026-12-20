# Roadmap

## v0.1 — Concept (done, 2026-12-20)
- [x] Interactive interface demo with sample data
- [x] Read-only scan + validated command plans
- [x] Unit tests incl. injection rejection

## v0.2 — Professional project structure (done, 2026-12-20)
- [x] `src/` layout, `pyproject.toml`, MIT license
- [x] README, architecture, safety model, changelog
- [x] CI: ruff + pytest on Python 3.10–3.12
- [ ] Publish on GitHub, add screenshots/GIF to README

## v0.3 — Real data GUI (done, 2026-12-20)
- [x] PySide6 desktop app bound to the real read-only scan (`--demo` for sample data)
- [x] System-disk detection and locking (/, /boot, ESP; mounted and existing PVs locked too)
- [x] Plan preview panel with copy-to-clipboard, VG pool visualisation
- [x] Storage model + parser tests (9 tests total), GUI screenshot in README

## v0.4 — Guarded execution (implemented 2026-12-20, lab-verified same day)
- [x] Executor via pkexec (per privileged command), typed confirmation, audit log
- [x] Command allow-list, stop-on-first-failure with partial-state reporting
- [x] GUI Apply dialog (disabled in demo mode); CLI `--apply --confirm`
- [x] Integration test written for loop devices (init → create → extend → snapshot)
- [x] Integration test passed in a Fedora VMware VM on a loop device (2026-12-20, 1 passed in 5.07s)
- [x] Post-apply verification steps (`lvs`, `df -h`) included in plans

## v0.5 — Audit & hardening (done, 2026-12-20)
- [x] Technical audit with classified findings
- [x] Executor preflight revalidation (system-disk, identity, free space)
- [x] Async GUI apply, storage hierarchy, dashboard summary
- [x] Full docs set, GitHub templates, CI with ruff + mypy + GUI tests

## v1.0 — Release
- [ ] `.deb` package + AppImage
- [ ] User documentation with screenshots
- [ ] Demo video

## Later
- [ ] Windows backend (Storage Spaces) behind the same interface
- [ ] Thin pools, RAID LVs, cache LVs
- [ ] French / Arabic (Darija) localisation
