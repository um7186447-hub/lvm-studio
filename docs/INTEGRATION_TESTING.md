# Integration Testing (Loop Devices)

The integration test drives the **real** executor against **real** LVM on a
throwaway loop device. It must only run in a dedicated disposable VM —
never on a workstation, never against real disks.

## Prepare the VM

1. Create a fresh VM (e.g. Ubuntu Server 24.04, 2 GB RAM, 10 GB disk).
   Snapshot it before testing so you can roll back.
2. Install dependencies:
   ```bash
   sudo apt update && sudo apt install -y lvm2 python3-venv python3-pip
   ```
3. Copy the project into the VM and install it:
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e ".[dev]"
   ```
4. Confirm loop devices work: `sudo losetup --find --show --help` and
   `ls /dev/loop-control`.

## Run

```bash
sudo LVM_STUDIO_INTEGRATION=1 .venv/bin/python -m pytest tests/test_integration_loop.py -v
```

## What it does and how it stays safe

- Creates a 512M image file in a temp directory and attaches a loop device.
- Uses per-run unique VG/LV names (random suffix) and refuses to start if
  the VG name already exists.
- Runs init → create LV (ext4) → extend → snapshot through the real
  `PlanExecutor`, including preflight revalidation against the live scan.
- Cleanup verifies ownership first: the VG is removed only if its sole PV
  is this test's loop device. Anything unverified is left untouched with a
  warning.
- On failure, diagnostics (audit log, `pvs`/`vgs`/`lvs`) are printed and
  the temp directory is kept for inspection.

## Interpreting results

- **Passed**: the full lifecycle worked on real LVM in that VM. Record the
  distribution, kernel, and lvm2 version with the result.
- **Skipped**: loop devices/privileges/tools unavailable. A skip is not a
  pass and must never be reported as one.
- **Failed**: keep the diagnostics directory; do not re-run against the
  same VM state until you understand the failure.
