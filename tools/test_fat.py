"""Check disk layout and decode the directory independently of the generator."""
import struct
import tomllib
import unittest

import fat


class MenuDisk(unittest.TestCase):
    def setUp(self):
        self.image = fat.build()

    def test_geometry(self):
        disk = self.image
        self.assertEqual(len(disk), 1048576)
        self.assertEqual(disk[510:513], bytes.fromhex("55 aa f8"))
        self.assertEqual(struct.unpack_from("<HBHBHHBH", disk, 11),
                         (512, 1, 1, 2, 32, 2048, 0xf8, 6))
        table = disk[512:3584]
        self.assertEqual(table, disk[3584:6656])
        bits = int.from_bytes(table[:9], "little")
        self.assertEqual([(bits >> (12*n)) & 4095 for n in range(6)],
                         [4088, 4095, 4095, 4095, 4095, 0])

    def test_config(self):
        disk = self.image

        def lookup(offset, name):
            self.assertEqual(disk[offset:offset+11].rstrip(), name)
            cluster, length = struct.unpack_from("<HI", disk, offset+26)
            return (13+cluster)*512, length

        efi, _ = lookup(13*512, b"EFI")
        folder, _ = lookup(efi+64, b"UNIXNU")
        long = disk[folder+64:folder+96]
        self.assertEqual((long[0], long[11], long[13]), (65, 15, 231))
        self.assertEqual((long[1:11]+long[14:26]+long[28:32]).decode("utf-16le"),
                         "unixnu.toml\0\uffff")
        file, size = lookup(folder+96, b"UNIXNU~1TOM")
        raw = disk[file:file+size]
        self.assertEqual(raw, fat.CONFIG.read_bytes())
        config = tomllib.loads(raw.decode())
        self.assertEqual(config["boot"], {"timeout": -1, "default": "madrid-tools"})
        self.assertEqual([(e["id"], e["type"], e.get("action")) for e in config["entry"]],
                         [("madrid-tools", "action", "tools"), ("exit", "action", "exit"),
                          ("darwin", "xnu", None)])


if __name__ == "__main__":
    unittest.main()
