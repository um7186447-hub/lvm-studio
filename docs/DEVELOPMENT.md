# Development

## Layout

```
src/lvm_studio/
  core.py      plan builders + validation (never executes)
  safety.py    preflight revalidation against a fresh scan
  executor.py  the only runner: confirmation, allow-list, pkexec, audit log
  scanner.py   read-only lsblk + LVM JSON collection (+ demo snapshot)
  models.py    Disk / PV / VG / LV dataclasses and parsers
  gui.py       PySide6 desktop GUI (apply runs on a worker thread)
tests/         unit tests + opt-in loop-device integration test
demo/          original HTML design demo (sample data, not the product)
docs/          architecture, safety, audit, roadmap, guides
```

## Checks

```bash
pip install -e ".[dev,gui]"
pytest -q                                    # unit + GUI (offscreen)
ruff check src tests
mypy src/lvm_studio --ignore-missing-imports
```

## Integration test (lab VM only)

Creates a 512M image, attaches a loop device, and drives the real executor
through init → create → extend → snapshot, then cleans up. It only ever
touches resources it created and verified as its own.

```bash
sudo LVM_STUDIO_INTEGRATION=1 pytest tests/test_integration_loop.py -v
```

Requirements: root in a disposable VM, `lvm2`, loop devices available.
It is skipped everywhere else, with the reason printed — a skip is not a pass.

## Adding an operation

1. Plan builder in `core.py` with structured metadata (`kind`, `vg`, `lv`,
   `size_gb`, `devices`, confirmation token).
2. Preflight rules in `safety.py`, including refusal tests.
3. Allow-list any new command in `executor.py` — consciously.
4. GUI tab/form wired to the same plan builder.
5. Docs + changelog. Preview must show exactly what will run.

Full VM preparation and safety contract: [INTEGRATION_TESTING.md](INTEGRATION_TESTING.md).
