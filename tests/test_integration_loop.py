"""Integration test on a throwaway loop device — disposable VM only.

Skipped unless LVM_STUDIO_INTEGRATION=1, running as root, with lvm2 and
loop devices available. See docs/INTEGRATION_TESTING.md for VM preparation:

    sudo LVM_STUDIO_INTEGRATION=1 python3 -m pytest tests/test_integration_loop.py -v

Safety contract:
- Resource names are unique per run (random suffix); the test refuses to
  start if its VG name somehow already exists.
- The test tracks exactly what it created and verifies ownership
  (the VG's only PV must be this test's loop device) before any removal.
- Cleanup removes only verified test-owned resources, in reverse order.
- On failure, diagnostics (audit log, pvs/vgs/lvs) are printed and the
  image/audit files are kept for inspection instead of being deleted.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from lvm_studio.core import plan_create_lv, plan_extend_lv, plan_init, plan_snapshot
from lvm_studio.executor import PlanExecutor

ENABLED = os.environ.get("LVM_STUDIO_INTEGRATION") == "1"
SUFFIX = uuid.uuid4().hex[:8]
VG = f"vg_lvmstudio_test_{SUFFIX}"
LV = f"lv_test_{SUFFIX}"


def _run(*command: str) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=120)


def _vg_pvs(vg: str) -> list[str]:
    proc = _run("pvs", "--noheadings", "-o", "pv_name", "--select", f"vg_name={vg}")
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


@unittest.skipUnless(ENABLED, "set LVM_STUDIO_INTEGRATION=1 in a disposable VM to run")
class LoopIntegrationTests(unittest.TestCase):
    def setUp(self):
        if os.geteuid() != 0:
            self.skipTest("must run as root in a disposable VM")
        for tool in ("losetup", "pvcreate", "vgcreate", "lvcreate", "mkfs.ext4"):
            if not shutil.which(tool):
                self.skipTest(f"{tool} not installed")
        if _vg_pvs(VG) or _run("vgs", VG).returncode == 0:
            self.fail(f"Refusing to start: VG {VG} already exists (not created by this test)")
        self.tmp = tempfile.mkdtemp(prefix="lvm-studio-itest-")
        self.image = Path(self.tmp) / "disk.img"
        with self.image.open("wb") as handle:
            handle.truncate(512 * 1024 * 1024)
        proc = _run("losetup", "--find", "--show", str(self.image))
        if proc.returncode != 0:
            self.skipTest(f"loop devices unavailable here: {proc.stderr.strip()}")
        self.loop = proc.stdout.strip()
        self.created_vg = False
        self.audit = Path(self.tmp) / "audit.log"
        self.executor = PlanExecutor(audit_path=self.audit, privilege="direct")

    def _owned_vg(self) -> bool:
        """True only if the VG exists and its sole PV is this test's loop device."""
        return _vg_pvs(VG) == [self.loop]

    def tearDown(self):
        failed = getattr(self, "_outcome", None) is not None and not self._outcome.success
        if getattr(self, "created_vg", False):
            if self._owned_vg():
                _run("lvremove", "--force", VG)
                _run("vgremove", "--force", VG)
            else:
                print(f"WARNING: VG {VG} ownership not verified; leaving it untouched")
        if getattr(self, "loop", None):
            # Only pvremove if the loop device is no longer in any VG we own-check.
            if not _vg_pvs(VG):
                _run("pvremove", "--force", "--yes", self.loop)
            _run("losetup", "--detach", self.loop)
        if failed:
            print(f"Integration test failed; diagnostics kept in {self.tmp}")
            for cmd in (("pvs",), ("vgs",), ("lvs",)):
                print(cmd[0], _run(*cmd).stdout)
            if self.audit.exists():
                print("audit log:\n", self.audit.read_text())
        else:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_full_lifecycle_on_loop_device(self):
        result = self.executor.apply(plan_init([self.loop], VG), confirmation=self.loop)
        self.assertTrue(result.success)
        self.created_vg = True
        self.assertTrue(self._owned_vg())

        result = self.executor.apply(
            plan_create_lv(VG, LV, "128M", "ext4"), confirmation=f"{VG}/{LV}")
        self.assertTrue(result.success)

        result = self.executor.apply(
            plan_extend_lv(VG, LV, "64M"), confirmation=f"{VG}/{LV}")
        self.assertTrue(result.success)

        result = self.executor.apply(
            plan_snapshot(VG, LV, "64M"), confirmation=f"{VG}/{LV}")
        self.assertTrue(result.success)

        proc = _run("lvs", "--noheadings", "-o", "lv_name,lv_size", "--units", "m",
                    "--nosuffix", VG)
        self.assertEqual(proc.returncode, 0)
        self.assertIn(LV, proc.stdout)


if __name__ == "__main__":
    unittest.main()
