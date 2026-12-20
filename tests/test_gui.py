"""GUI workflow tests (offscreen). Skipped when PySide6 is not installed."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from lvm_studio.core import plan_create_lv
    from lvm_studio.gui import ApplyWorker, MainWindow
    from lvm_studio.scanner import sample_snapshot

    HAS_QT = True
except ImportError:  # pragma: no cover - depends on environment
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PySide6 not installed")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow(sample_snapshot())

    def tearDown(self):
        self.window.close()

    def test_demo_mode_disables_apply(self):
        self.assertFalse(self.window.apply_button.isEnabled())
        self.assertIn("demo", self.window.apply_button.text().lower())

    def test_preview_shows_exact_commands_without_sudo(self):
        text = self.window.plan_view.toPlainText()
        self.assertIn("lvcreate -L 4G -n lv_projects vg_data", text)
        self.assertNotIn("sudo", text)
        self.assertIn("nothing has run", text)

    def test_system_disk_is_locked_in_list(self):
        labels = [self.window.disk_list.item(i).text()
                  for i in range(self.window.disk_list.count())]
        self.assertTrue(any("/dev/sda" in label and "locked" in label for label in labels))

    def test_hierarchy_and_summary_show_real_model_data(self):
        self.assertIn("VGs: 1", self.window.summary.text())
        self.assertIn("LVs: 2", self.window.summary.text())
        top = self.window.tree.topLevelItem(0)
        children = [top.child(i).text(0) for i in range(top.childCount())]
        self.assertTrue(any(child.startswith("PV ") for child in children))
        self.assertIn("lv_home", children)

    def test_worker_propagates_unexpected_exception(self):
        worker = ApplyWorker(plan_create_lv("vg_data", "lv_x", "1G"), "vg_data/lv_x")
        failures = []
        worker.failed.connect(failures.append)
        # Force an unexpected error inside the executor construction path.
        import lvm_studio.gui as gui_module
        original = gui_module.PlanExecutor
        gui_module.PlanExecutor = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            worker.run()
        finally:
            gui_module.PlanExecutor = original
        self.assertEqual(len(failures), 1)
        self.assertIn("boom", failures[0][0])

    def test_plan_updates_with_form(self):
        self.window.new_lv_name.setText("lv_data2")
        self.window.new_lv_size.setValue(3)
        text = self.window.plan_view.toPlainText()
        self.assertIn("lvcreate -L 3G -n lv_data2 vg_data", text)
        self.assertEqual(self.window.current_plan.confirm_token, "vg_data/lv_data2")


if __name__ == "__main__":
    unittest.main()
