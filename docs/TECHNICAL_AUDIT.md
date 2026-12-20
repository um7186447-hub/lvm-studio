# Technical Audit — LVM Studio v0.4 → v0.5

Date: 2026-12-20 · Scope: full repository (core, executor, GUI, CLI, scanner,
models, tests, docs, CI). Method: code reading, `ruff`, `mypy`, test run,
secret scan. No destructive operation was run during this audit.

## Summary

The v0.4 architecture is sound for an alpha: a plan/apply split, validated
inputs, an allow-listed executor, typed confirmation, an audit log, and
honest documentation. The main weakness was that **the executor trusted the
plan it was handed**: system-disk locking lived only in the GUI, and nothing
re-checked the machine between preview and execution. That is the class of
bug that loses data, so it dominates the findings below.

## Critical

| # | Finding | Status in v0.5 |
|---|---|---|
| C1 | **GUI was the only system-disk boundary.** A plan built by hand (CLI, script, future bug) could `pvcreate` the system disk; the executor never re-checked. | **Fixed** — executor preflight re-scans and refuses system/mounted/existing-PV targets (`safety.py`), independent of the GUI. |
| C2 | **No revalidation between preview and apply.** A disk could be mounted, swapped, or filled between preview and confirmation; the stale plan would still run. | **Fixed** — preflight runs immediately before execution: device presence, identity fingerprint (size/type/fstype when recorded), VG/LV existence, and VG free-space checks. |
| C3 | **Execution never lab-verified.** Loop-device integration test exists but could not run in the dev container (no loop devices). | **Open** — must be run in a lab VM before any real-disk use. Stated in README/roadmap; not claimed as done. |

## High

| # | Finding | Status |
|---|---|---|
| H1 | Confirmation token for LV operations was just the LV name the user had typed seconds earlier — weak friction, no VG context. | **Fixed** — token is now `vg/lv`. |
| H2 | Preview showed `sudo …` while the executor uses `pkexec` — preview did not match execution. | **Fixed** — preview shows exact commands and states privileged steps run via pkexec. |
| H3 | Audit-log write failures were silently swallowed. | **Fixed** — surfaced on the result (`audit_error`) and in CLI/GUI; log file created `0600`. |
| H4 | No free-space validation: creating/extending beyond VG free space failed mid-plan, after earlier steps. | **Fixed** — preflight checks requested size against fresh VG free space. |
| H5 | GUI executed synchronously — window froze during `mkfs`, no progress or cancellation affordance. | **Fixed** — apply runs in a worker thread with busy state; UI stays responsive. |
| H6 | `mkfs` on a fresh LV could prompt/refuse on existing signatures depending on filesystem. | **Fixed** — explicit force flags per filesystem, visible in the preview. |

## Medium

| # | Finding | Status |
|---|---|---|
| M1 | Duplicated scan logic in `core.scan()` vs `scanner.py`, with diverging `lvs` columns. | **Fixed** — single scanner; `core.scan()` delegates. |
| M2 | `valid_device` accepted odd paths (`/dev/.`, trailing dots). | **Fixed** — stricter pattern. |
| M3 | Sizes had no sanity bound (`999999T` passed validation). | **Mitigated** — preflight free-space check rejects impossible sizes against real data. |
| M4 | pkexec prompts once per privileged command (no privileged helper). | **Open** — documented limitation; a polkit helper is the v1.x fix. |
| M5 | No remove/rename/`vgextend` operations — half the LV lifecycle. | **Open** — roadmap; deliberate scope, not an oversight. |
| M6 | GUI showed VG→LV but not PVs or a dashboard summary; hierarchy incomplete. | **Fixed** — Disks → PVs → VGs → LVs tree plus summary strip. |
| M7 | Docs drift: architecture/safety still said GUI/executor "(planned)"; README CI badge pointed at an unpublished repo. | **Fixed** — docs corrected; badge removed until the repo is published. |
| M8 | No GUI tests; executor failure modes (missing device, identity change, permission) untested. | **Fixed** — preflight + GUI workflow tests added (offscreen, skipped without PySide6). |
| M9 | `mypy` errors in scanner (3); `ruff` findings (9). | **Fixed** — both clean; added to CI. |

## Low

| # | Finding | Status |
|---|---|---|
| L1 | Legacy HTML demo (`demo/`) duplicates the GUI concept and can confuse. | Kept, labelled as the original design demo in README. |
| L2 | No icon / `.desktop` entry / packaging. | **Open** — v1.0 packaging milestone. |
| L3 | English-only UI; no i18n. | **Open** — roadmap (FR first). |
| L4 | LICENSE file says MIT but the owner has not explicitly confirmed the license choice. | **Decision needed** before publishing — flagged, not changed. |
| L5 | Version strings duplicated (`__init__`, `pyproject.toml`). | Accepted for now; release checklist covers both. |

## What was already good (kept)

- Plan/apply separation; plans are data, executor is the only runner.
- Argument-list subprocess everywhere — no shell anywhere in the codebase.
- Input validation with injection-rejection tests.
- Stop-on-first-failure with partial-state reporting; no fake rollback.
- Honest alpha labelling; demo data clearly marked and non-applicable.
- No secrets, credentials, or build artifacts in the repository (verified by scan).

## Remaining risks / next steps

1. Run the loop-device integration test in a lab VM (C3) — blocks any
   "verified" claim and any real-disk use.
2. Privileged helper via polkit to replace per-command pkexec prompts (M4).
3. Lifecycle operations: `vgextend`, LV/VG removal with the same guardrails (M5).
4. Packaging (`.deb`/AppImage), icon, desktop entry (L2).
5. Owner decisions: project name, license confirmation (L4), GitHub publication.

## Addendum — v0.5.1 hardening

Identity fingerprint extended with `maj:min`/serial; partial-failure
reporting structured (states, recovery guidance, final state); integration
test cleanup made ownership-verified with unique names; GUI step feedback
and lifecycle guard; privilege/TOCTOU analysis documented. C3 (lab
verification) remains open and blocking for real-disk use.
