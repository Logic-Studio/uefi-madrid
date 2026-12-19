"""Offline regression tests for the Madrid handoff evidence."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from bringup import SAMPLE, named_regions, review, uart


class Bringup(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads(SAMPLE.read_text())
        self.live = runtime.evidence("runtime")
        self.mem = runtime.evidence("memory-map")

    def test_two_boots(self):
        for delta, pair in ((324, self.sample["initrd"]), (0, self.live["handoff"]["initrd"])):
            report = review(dict(self.sample, initrd=pair), self.live, self.mem)
            self.assertEqual(report["end_delta_bytes"], delta)
            self.assertIn(["0xd183a000", "0xd7800000"], report["exclusions"])
            self.assertIn(["0xf8c60000", "0xfb760000"], report["exclusions"])
            self.assertIn(["0xa9c000", "0xaa0000"], report["exclusions"])
            self.assertEqual(len(report["unresolved"]), 13)
            self.assertFalse(report["firmware_grants"])
            self.assertFalse(report["device_boot"])

    def test_reject_drift(self):
        for field, value in (("soc_id", 708), ("chip_family", "0xad"),
                             ("android_console", "ttyMSM0"), ("fdt_bytes", 0),
                             ("initrd", ["0xd183a000", "0xd7800001"]),
                             ("initrd", ["0xd183a000", "0xd183a000"]),
                             ("named_observations", {"unknown": []})):
            sample = deepcopy(self.sample)
            sample[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                review(sample, self.live, self.mem)

    def test_uart(self):
        with self.assertRaises(ValueError):
            uart({"/chosen": {"stdout-path": b"serial0:115200n8\0"}})

    def test_filter(self):
        lines = ("ignore all unrelated data\n"
                 "OF: reserved mem: 0x10000000..0x10bfffff map reusable adsp_heap_region\n"
                 "OF: reserved mem: 0x20000000..0x2000ffff other_name\n")
        self.assertEqual(named_regions(lines, self.mem["dynamic"]),
                         {"adsp_heap_region": ["0x10000000", "0x10c00000"]})
        for invalid in (lines.replace("10bfffff", "10c00000"),
                        lines + lines.replace("10000000", "20000000").replace("10bfffff", "20bfffff")):
            with self.assertRaises(ValueError):
                named_regions(invalid, self.mem["dynamic"])


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv.pop(1)).resolve() / "tools"))
    import runtime
    unittest.main()
