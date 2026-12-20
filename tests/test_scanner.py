"""Scanner status classification: missing vs permission vs ok.

Regression from the Fedora VM lab test (2026-12-20): pvs as a normal
user exits 5 with "Permission denied" on /run/lock/lvm, and the GUI
wrongly reported "LVM tools not found".
"""
import subprocess
import unittest
from unittest import mock

from lvm_studio import scanner


def _proc(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


class ScannerStatusTests(unittest.TestCase):
    def test_permission_denied_is_not_missing(self):
        denied = _proc(5, stderr="WARNING: Running as a non-root user. "
                                 "/run/lock/lvm/P_global:aux: open failed: Permission denied")
        with mock.patch.object(scanner.shutil, "which", return_value="/usr/sbin/pvs"), \
                mock.patch.object(scanner.subprocess, "run", return_value=denied):
            data, status = scanner._lvm_report(scanner.PVS_CMD)
        self.assertIsNone(data)
        self.assertEqual(status, "permission")

    def test_missing_tool(self):
        with mock.patch.object(scanner.shutil, "which", return_value=None):
            data, status = scanner._json_status(scanner.PVS_CMD)
        self.assertIsNone(data)
        self.assertEqual(status, "missing")

    def test_nolocking_retry_can_recover(self):
        denied = _proc(5, stderr="Permission denied")
        ok = _proc(0, stdout='{"report": []}')
        with mock.patch.object(scanner.shutil, "which", return_value="/usr/sbin/pvs"), \
                mock.patch.object(scanner.subprocess, "run", side_effect=[denied, ok]):
            data, status = scanner._lvm_report(scanner.PVS_CMD)
        self.assertEqual(status, "ok")
        self.assertEqual(data, {"report": []})


    def test_privileged_scan_uses_pkexec_readonly_commands(self):
        empty = _proc(0, stdout='{"report": [{"pv": [], "vg": [], "lv": []}]}')
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return empty

        with mock.patch.object(scanner.shutil, "which", return_value="/usr/bin/pkexec"), \
                mock.patch.object(scanner.subprocess, "run", side_effect=fake_run):
            snap = scanner.collect_snapshot_privileged()
        self.assertTrue(snap.lvm_available)
        self.assertEqual(snap.source, "privileged scan")
        pkexec_calls = [c for c in calls if c[0] == "pkexec"]
        self.assertEqual([c[1] for c in pkexec_calls], ["pvs", "vgs", "lvs"])


    def test_empty_reports_with_lvm_member_means_permission(self):
        lsblk = {"blockdevices": [
            {"name": "sdc", "size": "2G", "type": "disk", "fstype": "LVM2_member"}]}
        empty = {"report": [{"pv": [], "vg": [], "lv": []}]}

        def fake_json(cmd):
            return lsblk if cmd[0] == "lsblk" else empty

        with mock.patch.object(scanner, "_json", side_effect=fake_json), \
                mock.patch.object(scanner, "_lvm_report",
                                  return_value=(empty, "ok")):
            snap = scanner.collect_snapshot()
        self.assertFalse(snap.lvm_available)
        self.assertEqual(snap.lvm_status, "permission")


if __name__ == "__main__":
    unittest.main()
