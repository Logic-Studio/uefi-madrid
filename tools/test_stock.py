"""Regression checks independent of the private stock images."""
import json
import unittest
from stock import SUMMARY, elf, validate

MEM = {"fixed": {"splash_region": {"start": "0xf8c60000", "end_exclusive": "0xfb760000"}}}
LIVE = {"handoff": {"initrd": ["0xd183a000", "0xd77ff338"]}}


class StockTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(SUMMARY.read_text())

    def test_layout(self):
        self.assertEqual(len(validate(self.data, MEM, LIVE)), 29)

    def test_two_different_heaps(self):
        self.assertNotEqual(self.data["variants"]["5"]["DXE_Heap"],
                            self.data["variants"]["9"]["DXE_Heap"])
        self.data["variants"]["9"]["DXE_Heap"] = self.data["stock_only"]["UEFI_FD"]
        with self.assertRaisesRegex(ValueError, "overlay overlap"):
            validate(self.data, MEM, LIVE)

    def test_entry(self):
        self.data["builds"]["36"]["uefi"]["entry"] = "0x41000000"
        with self.assertRaisesRegex(ValueError, "uefi"):
            validate(self.data, MEM, LIVE)

    def test_bad_splash(self):
        self.data["stock_only"]["Display_Reserved"][0] = "0xf8c94000"
        with self.assertRaisesRegex(ValueError, "display"):
            validate(self.data, MEM, LIVE)

    def test_bad_initrd(self):
        with self.assertRaisesRegex(ValueError, "initrd"):
            validate(self.data, MEM, {"handoff": {"initrd": ["0xd183a000", "0xd7800001"]}})

    def test_bad_elf(self):
        with self.assertRaisesRegex(ValueError, "ELF"):
            elf(bytes(64))


if __name__ == "__main__":
    unittest.main()
