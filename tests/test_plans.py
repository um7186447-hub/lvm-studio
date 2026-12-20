import unittest

from lvm_studio.core import plan_create_lv, plan_extend_lv, plan_init, plan_snapshot


class PlanTests(unittest.TestCase):
    def test_init_plan(self):
        text = plan_init(["/dev/sdb", "/dev/sdc"], "vg_data").render()
        self.assertIn("pvcreate /dev/sdb", text)
        self.assertIn("vgcreate vg_data /dev/sdb /dev/sdc", text)
        self.assertIn("nothing has run", text)

    def test_create_lv_plan(self):
        text = plan_create_lv("vg_data", "lv_home", "10G", "ext4", "/mnt/home").render()
        self.assertIn("lvcreate -L 10G -n lv_home vg_data", text)
        self.assertIn("mkfs.ext4 -F /dev/vg_data/lv_home", text)
        self.assertIn("mount /dev/vg_data/lv_home /mnt/home", text)

    def test_extend_and_snapshot(self):
        self.assertIn("--resizefs", plan_extend_lv("vg_data", "lv_home", "5G").render())
        self.assertIn("--snapshot", plan_snapshot("vg_data", "lv_home", "2G").render())

    def test_rejects_injection_and_bad_input(self):
        for bad in [
            lambda: plan_init(["/dev/sdb; rm -rf /"], "vg_data"),
            lambda: plan_create_lv("vg_data", "lv;reboot", "10G"),
            lambda: plan_create_lv("vg_data", "lv_home", "dix"),
            lambda: plan_create_lv("vg_data", "lv_home", "0G"),
            lambda: plan_extend_lv("../etc", "lv_home", "5G"),
        ]:
            with self.assertRaises(ValueError):
                bad()


if __name__ == "__main__":
    unittest.main()
