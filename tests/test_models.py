import unittest

from lvm_studio.models import parse_lsblk, parse_lvm_reports
from lvm_studio.scanner import sample_snapshot

LSBLK = {
    "blockdevices": [
        {"name": "sda", "size": "120G", "type": "disk", "fstype": None,
         "mountpoints": [None], "children": [
             {"name": "sda1", "size": "1G", "type": "part", "fstype": "vfat",
              "mountpoints": ["/boot/efi"]},
             {"name": "sda2", "size": "119G", "type": "part", "fstype": "ext4",
              "mountpoints": ["/"]},
         ]},
        {"name": "sdb", "size": "20G", "type": "disk", "fstype": "LVM2_member",
         "mountpoints": [None]},
        {"name": "sdc", "size": "10G", "type": "disk", "fstype": None,
         "mountpoints": [None], "children": [
             {"name": "sdc1", "size": "10G", "type": "part", "fstype": None,
              "mountpoints": [None]},
         ]},
        {"name": "loop0", "size": "1G", "type": "loop", "fstype": None,
         "mountpoints": ["/snap/core"]},
    ]
}


class ModelTests(unittest.TestCase):
    def test_system_disk_is_locked(self):
        disks = parse_lsblk(LSBLK)
        system = disks[0]
        self.assertTrue(system.is_system)
        self.assertFalse(system.pv_candidate)
        self.assertIn("System disk", system.lock_reason)

    def test_existing_pv_is_not_a_candidate(self):
        disks = parse_lsblk(LSBLK)
        self.assertFalse(disks[1].pv_candidate)
        self.assertEqual(disks[1].lock_reason, "Already a PV")

    def test_candidates_prefer_partition_over_parent(self):
        from lvm_studio.models import StorageSnapshot

        snap = StorageSnapshot(disks=parse_lsblk(LSBLK))
        self.assertEqual([d.path for d in snap.pv_candidates()], ["/dev/sdc1"])

    def test_parse_lvm_reports(self):
        pvs, vgs, lvs = parse_lvm_reports(
            {"report": [{"pv": [{"pv_name": "/dev/sdb", "vg_name": "vg_data",
                                 "pv_size": "20.00", "pv_free": "5.00"}]}]},
            {"report": [{"vg": [{"vg_name": "vg_data", "vg_size": "20.00",
                                 "vg_free": "5.00", "pv_count": "1", "lv_count": "2"}]}]},
            {"report": [{"lv": [
                {"lv_name": "lv_home", "vg_name": "vg_data", "lv_size": "10.00",
                 "lv_attr": "-wi-ao----", "origin": ""},
                {"lv_name": "lv_home_snap", "vg_name": "vg_data", "lv_size": "2.00",
                 "lv_attr": "swi-a-s---", "origin": "lv_home"},
            ]}]},
        )
        self.assertEqual(pvs[0].vg_name, "vg_data")
        self.assertEqual(vgs[0].used_gb, 15.0)
        self.assertFalse(lvs[0].is_snapshot)
        self.assertTrue(lvs[1].is_snapshot)
        self.assertEqual(lvs[0].path, "/dev/vg_data/lv_home")

    def test_sample_snapshot_is_labelled_demo(self):
        snap = sample_snapshot()
        self.assertEqual(snap.source, "demo data")
        self.assertTrue(snap.disks[0].is_system)
        self.assertEqual([d.path for d in snap.pv_candidates()], ["/dev/sdc"])


if __name__ == "__main__":
    unittest.main()
