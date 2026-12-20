import subprocess
import tempfile
import unittest
from pathlib import Path

from lvm_studio.core import plan_create_lv, plan_extend_lv, plan_init, plan_snapshot
from lvm_studio.executor import ExecutorError, PlanExecutor
from lvm_studio.models import Disk, LogicalVolume, StorageSnapshot, VolumeGroup
from lvm_studio.safety import preflight


def snapshot(disks=None, vgs=None, lvs=None, source="real scan", lvm=True):
    return StorageSnapshot(
        disks=disks if disks is not None else [
            Disk("sda", "120G", "disk", children=[
                Disk("sda2", "119G", "part", "ext4", ["/"])]),
            Disk("sdb", "20G", "disk"),
        ],
        vgs=vgs if vgs is not None else [VolumeGroup("vg_data", 20.0, 5.0, 1, 1)],
        lvs=lvs if lvs is not None else [LogicalVolume("lv_home", "vg_data", 15.0)],
        lvm_available=lvm,
        source=source,
    )


class PreflightTests(unittest.TestCase):
    def test_system_disk_refused_even_if_plan_built_by_hand(self):
        plan = plan_init(["/dev/sda"], "vg_new")
        problems = preflight(plan, snapshot())
        self.assertTrue(any("system disk" in p for p in problems))

    def test_missing_device_refused(self):
        plan = plan_init(["/dev/sdz"], "vg_new")
        self.assertTrue(any("no longer exists" in p for p in preflight(plan, snapshot())))

    def test_mounted_and_existing_pv_refused(self):
        snap = snapshot(disks=[
            Disk("sdb", "20G", "disk", "ext4", ["/mnt/data"]),
            Disk("sdc", "10G", "disk", "LVM2_member"),
        ])
        self.assertTrue(any("mounted" in p for p in preflight(plan_init(["/dev/sdb"], "vg_new"), snap)))
        self.assertTrue(any("already an LVM" in p for p in preflight(plan_init(["/dev/sdc"], "vg_new"), snap)))

    def test_device_identity_change_refused(self):
        plan = plan_init(["/dev/sdb"], "vg_new")
        plan.expected_devices["/dev/sdb"] = ("20G", "disk", "", "8:16", "SER1")
        changed = snapshot(disks=[Disk("sdb", "500G", "disk", maj_min="8:16", serial="SER1")])
        self.assertTrue(any("changed since preview" in p for p in preflight(plan, changed)))
        same = snapshot(disks=[Disk("sdb", "20G", "disk", maj_min="8:16", serial="SER1")])
        self.assertEqual(preflight(plan, same), [])
        swapped = snapshot(disks=[Disk("sdb", "20G", "disk", maj_min="8:48", serial="SER2")])
        self.assertTrue(any("identity changed" in p for p in preflight(plan, swapped)))

    def test_existing_vg_refused(self):
        plan = plan_init(["/dev/sdb"], "vg_data")
        self.assertTrue(any("already exists" in p for p in preflight(plan, snapshot())))

    def test_free_space_and_existence_checks(self):
        snap = snapshot()  # vg_data: 5G free, lv_home exists
        self.assertTrue(any("Not enough free space" in p
                            for p in preflight(plan_create_lv("vg_data", "lv_new", "10G"), snap)))
        self.assertEqual(preflight(plan_create_lv("vg_data", "lv_new", "4G"), snap), [])
        self.assertTrue(any("already exists" in p
                            for p in preflight(plan_create_lv("vg_data", "lv_home", "1G"), snap)))
        self.assertTrue(any("no longer exists" in p
                            for p in preflight(plan_extend_lv("vg_data", "lv_gone", "1G"), snap)))
        self.assertTrue(any("Not enough free space" in p
                            for p in preflight(plan_snapshot("vg_data", "lv_home", "9G"), snap)))

    def test_demo_data_and_missing_lvm_refused(self):
        plan = plan_create_lv("vg_data", "lv_new", "1G")
        self.assertTrue(preflight(plan, snapshot(source="demo data")))
        self.assertTrue(preflight(plan, snapshot(lvm=False)))

    def test_executor_runs_nothing_when_preflight_fails(self):
        calls = []

        def runner(command):
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            executor = PlanExecutor(
                runner=runner, audit_path=Path(tmp) / "audit.log",
                privilege="direct", snapshot_provider=snapshot,
            )
            with self.assertRaises(ExecutorError):
                executor.apply(plan_init(["/dev/sda"], "vg_new"), confirmation="/dev/sda")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
