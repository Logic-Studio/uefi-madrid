"""Offline checks. No device access."""
import unittest

from board import CONFIG, map_header, validate_banks


class MapTests(unittest.TestCase):
    def test_banks(self):
        banks = [(0x80000000 + n * 8192, 0x80001000 + n * 8192) for n in range(20)]
        validate_banks(banks)
        for wrong in (banks[:-1], banks[::-1], [banks[1]] + banks[1:],
                      [(1, 4096)] + banks[1:], [(0x41000000, 0x41001000)] + banks[1:]):
            with self.assertRaises(ValueError):
                validate_banks(wrong)

    def test_exclusions(self):
        regions = CONFIG["virt_regions"]
        map_header(regions, [(0x40fff000, 0x41000000)])
        for span in [(0x41000000, 0x41001000), (0x4ffff000, 0x50001000),
                     (0x71fff000, 0x72000000), (0x72000000, 0x72001000),
                     (0x7ffff000, 0x80000000)]:
            with self.assertRaisesRegex(ValueError, "phone region collision"):
                map_header(regions, [span])

    def test_gic_frames(self):
        profile = CONFIG["validation"]
        self.assertEqual((profile["cpus"], profile["cpu"], profile["device_boot"]), (8, "cortex-a710", False))
        self.assertEqual(CONFIG["virt_regions"]["Virt_GicR"], [0x080a0000, profile["cpus"] * 0x20000])

    def test_invalid_map(self):
        for pair in ([0x41000000, 4096], [0x41300001, 4096], [0x41300000, 0],
                     [0x50000000, 4096], [0xfffffffffffff000, 8192]):
            with self.assertRaises(ValueError):
                map_header(dict(CONFIG["virt_regions"], Madrid_Fdt=pair), [])


if __name__ == "__main__":
    unittest.main()
