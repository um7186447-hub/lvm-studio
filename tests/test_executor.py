import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from lvm_studio.core import Plan, plan_create_lv, plan_init
from lvm_studio.executor import ConfirmationError, ExecutorError, PlanExecutor
from lvm_studio.models import Disk, LogicalVolume, StorageSnapshot, VolumeGroup


def lab_snapshot():
    """A machine where /dev/sdb is free and vg_data has room."""
    return StorageSnapshot(
        disks=[
            Disk("sda", "120G", "disk", children=[
                Disk("sda2", "119G", "part", "ext4", ["/"])]),
            Disk("sdb", "20G", "disk"),
        ],
        vgs=[VolumeGroup("vg_data", 20.0, 15.0, pv_count=1, lv_count=1)],
        lvs=[LogicalVolume("lv_existing", "vg_data", 5.0)],
        lvm_available=True,
        source="real scan",
    )


def fake_runner(calls, fail_on=None):
    def run(command):
        calls.append(command)
        if fail_on and command[0] == fail_on:
            return subprocess.CompletedProcess(command, 5, stdout="", stderr="boom")
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")
    return run


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audit = Path(self.tmp.name) / "audit.log"

    def tearDown(self):
        self.tmp.cleanup()

    def executor(self, calls, fail_on=None):
        return PlanExecutor(runner=fake_runner(calls, fail_on),
                            audit_path=self.audit, privilege="direct",
                            snapshot_provider=lab_snapshot)

    def test_wrong_confirmation_runs_nothing(self):
        calls = []
        plan = plan_init(["/dev/sdb"], "vg_data")
        with self.assertRaises(ConfirmationError):
            self.executor(calls).apply(plan, confirmation="/dev/sda")
        self.assertEqual(calls, [])

    def test_apply_runs_plan_and_audits(self):
        calls = []
        plan = plan_create_lv("vg_data", "lv_home", "10G", "ext4", "/mnt/home")
        result = self.executor(calls).apply(plan, confirmation="vg_data/lv_home")
        self.assertTrue(result.success)
        self.assertEqual([c[0] for c in calls],
                         ["lvcreate", "mkfs.ext4", "mkdir", "mount", "lvs"])
        entry = json.loads(self.audit.read_text().strip())
        self.assertTrue(entry["success"])
        self.assertEqual(entry["plan"], plan.title)
        self.assertEqual(len(entry["steps"]), 5)

    def test_stops_at_first_failure_and_reports_partial(self):
        calls = []
        plan = plan_create_lv("vg_data", "lv_home", "10G", "ext4", "/mnt/home")
        with self.assertRaises(ExecutorError) as ctx:
            self.executor(calls, fail_on="mkfs.ext4").apply(plan, confirmation="vg_data/lv_home")
        self.assertEqual([c[0] for c in calls], ["lvcreate", "mkfs.ext4"])
        steps = ctx.exception.result.steps
        self.assertEqual([st.status for st in steps],
                         ["success", "failed", "skipped", "skipped", "skipped"])
        self.assertIn("without a filesystem", ctx.exception.result.recovery_guidance)
        self.assertIn("vg_data", ctx.exception.result.final_state)
        entry = json.loads(self.audit.read_text().strip())
        self.assertFalse(entry["success"])
        self.assertIn("mkfs.ext4", entry["error"])

    def test_non_allowlisted_command_refuses_whole_plan(self):
        calls = []
        plan = Plan(title="evil", commands=[["rm", "-rf", "/"]],
                    confirm_token="x", destructive=True, kind="create_lv", vg="vg_data", lv="x")
        with self.assertRaises(ExecutorError):
            self.executor(calls).apply(plan, confirmation="x")
        self.assertEqual(calls, [])

    def test_shell_metacharacters_refused(self):
        calls = []
        plan = Plan(title="evil", commands=[["lvcreate", "-n", "a;reboot", "vg"]],
                    confirm_token="x", destructive=True, kind="create_lv", vg="vg_data", lv="x")
        with self.assertRaises(ExecutorError):
            self.executor(calls).apply(plan, confirmation="x")
        self.assertEqual(calls, [])

    def test_timeout_marks_step_unknown_and_skips_rest(self):
        def timeout_runner(command):
            raise subprocess.TimeoutExpired(command, 300)

        plan = plan_create_lv("vg_data", "lv_home", "10G", "ext4")
        executor = PlanExecutor(runner=timeout_runner, audit_path=self.audit,
                                privilege="direct", snapshot_provider=lab_snapshot)
        with self.assertRaises(ExecutorError) as ctx:
            executor.apply(plan, confirmation="vg_data/lv_home")
        statuses = [st.status for st in ctx.exception.result.steps]
        self.assertEqual(statuses[0], "unknown")
        self.assertTrue(all(st == "skipped" for st in statuses[1:]))
        self.assertIn("unknown", str(ctx.exception))

    def test_pkexec_cancellation_is_reported_clearly(self):
        calls = []
        executor = PlanExecutor(runner=fake_runner(calls, fail_on="pkexec"),
                                audit_path=self.audit, privilege="pkexec",
                                snapshot_provider=lab_snapshot)
        import lvm_studio.executor as executor_module
        original = executor_module.shutil.which
        executor_module.shutil.which = lambda name: "/usr/bin/pkexec"
        # fake_runner fails with code 5; use a cancelling runner instead
        def cancel_runner(command):
            calls.append(command)
            return subprocess.CompletedProcess(command, 126, stdout="", stderr="")
        executor.runner = cancel_runner
        try:
            with self.assertRaises(ExecutorError) as ctx:
                executor.apply(plan_create_lv("vg_data", "lv_home", "10G", "none"),
                               confirmation="vg_data/lv_home")
        finally:
            executor_module.shutil.which = original
        self.assertIn("Authentication was cancelled", str(ctx.exception))

    def test_audit_failure_is_surfaced_not_swallowed(self):
        calls = []
        executor = PlanExecutor(
            runner=fake_runner(calls),
            audit_path=Path("/proc/lvm-studio-cannot-write/audit.log"),
            privilege="direct", snapshot_provider=lab_snapshot)
        result = executor.apply(plan_create_lv("vg_data", "lv_home", "10G", "none"),
                                confirmation="vg_data/lv_home")
        self.assertTrue(result.success)
        self.assertIsNone(result.audit_path)
        self.assertTrue(result.audit_error)

    def test_on_step_reports_progress(self):
        calls, seen = [], []
        plan = plan_create_lv("vg_data", "lv_home", "10G", "none")
        self.executor(calls).apply(
            plan, confirmation="vg_data/lv_home",
            on_step=lambda i, total, cmd: seen.append((i, total, cmd[0])))
        self.assertEqual(seen, [(1, 2, "lvcreate"), (2, 2, "lvs")])

    def test_pkexec_prefix_for_writes_not_reads(self):
        calls = []
        executor = PlanExecutor(runner=fake_runner(calls),
                                audit_path=self.audit, privilege="pkexec",
                                snapshot_provider=lab_snapshot)
        # pkexec may not exist on the test machine: stub the lookup.
        import lvm_studio.executor as executor_module
        original = executor_module.shutil.which
        executor_module.shutil.which = lambda name: "/usr/bin/pkexec"
        try:
            plan = plan_create_lv("vg_data", "lv_home", "10G", "none")
            executor.apply(plan, confirmation="vg_data/lv_home")
        finally:
            executor_module.shutil.which = original
        self.assertEqual(calls[0][:2], ["pkexec", "lvcreate"])
        self.assertEqual(calls[-1][0], "lvs")  # verification stays unprivileged


if __name__ == "__main__":
    unittest.main()
