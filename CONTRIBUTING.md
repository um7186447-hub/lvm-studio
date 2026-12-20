# Contributing to LVM Studio

Thanks for your interest. This is a storage tool: correctness and safety
matter more than feature count.

## Ground rules

- **Never test destructive operations on real disks.** Use the demo mode,
  mocked runners, or the loop-device integration test inside a lab VM.
- The GUI is never the only safety boundary: any new operation needs
  executor preflight checks in `safety.py` and tests proving refusal cases.
- No shell strings: subprocess calls are argument lists, allow-listed in
  `executor.py`.
- Documentation must stay honest: no claimed support, screenshots, or test
  results that were not actually produced.

## Development setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,gui]"
pytest -q
ruff check src tests
mypy src/lvm_studio --ignore-missing-imports
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the full workflow,
including the loop-device integration test.

## Pull requests

- One logical change per PR, with tests.
- Update `CHANGELOG.md` under *Unreleased*.
- Describe the safety impact of the change, even if it is "none".
