"""Host-side controls for live ARM64 handoff observations."""
import struct
from types import SimpleNamespace
import unittest

from xnu_chain import handoff, memory_reader, observe, resume, timer, transcript


class HandoffTests(unittest.TestCase):
    VA = 0xfffffff007004000
    PA = 0x43004000
    X0 = VA + 0x10000

    def setUp(self):
        self.raw = bytearray(0x480)
        struct.pack_into("<HH4xQQQ", self.raw, 0, 2, 2, self.VA, self.PA, 512 << 20)
        struct.pack_into("<6Q", self.raw, 40, 0x70b53000, 1, 4864, 1208, 2624, 32)
        struct.pack_into("<QI", self.raw, 96, self.VA + 0x14000, 1234)
        self.raw[108:111] = b"-v\0"

    def state(self):
        return handoff(self.raw, self.X0, 5, 1234, "-v")

    def test_window(self):
        self.assertEqual(self.state()["args_pa"], "0x43014000")
        for index, value in ((8, 0), (16, 0x54000000), (24, 1024), (40, self.PA),
                             (40, 0x71FFF000), (48, 0), (56, 4832), (64, 800),
                             (72, 600), (80, 24), (96, self.X0), (96, self.VA - 1)):
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                bad = self.raw.copy()
                struct.pack_into("<Q", bad, index, value)
                handoff(bad, self.X0, 5, 1234, "-v")

    def test_registers(self):
        for values in ((self.X0, 9, 1234, "-v"), (self.X0, 5, 1233, "-v"),
                       (self.VA - 1, 5, 1234, "-v"), (self.X0, 5, 1234, "-s")):
            with self.assertRaises(ValueError):
                handoff(self.raw, *values)

    def test_transcript(self):
        data = b"""MADRID:SEC
MADRID:DXE
MADRID:SM8975 HOB OK
MADRID:GOP 1208x2624 stride=1216
MADRID:GOP 596x976 stride=640
MADRID:ISOLATED
MADRID:05 UniXNURamDiskDxe 458752x512 READONLY OK
MADRID:06 DiskIo FAT32 unixnu.toml OK
UNIXNU: config: 1 entries, 0 drivers,
UNIXNU: ui: graphics 1208x2624
UNIXNU: menu: shown 1 entries
UNIXNU: menu: timeout, booting default 0
UNIXNU: boot: entry 'madrid'
UNIXNU: xnu: handing off 0 staged kext(s) to loader
DARWINBOOT: ARM64 va=0xFFFFFFF007004000 pa=0x43004000 args=0x43014000 entry=0x46d71490 owned=0x20000000
DARWINBOOT: video base=0x70b53000 display=1 row=4864 width=1208 height=2624 depth=32
DARWINBOOT: command line: -v
DARWINBOOT: inputs validated; exiting boot services
"""
        self.assertEqual(transcript(data, self.state(), "-v"), "0x46d71490")
        for bad in (data + data, data + b"MADRID:E07 MENU", data.replace(b"menu: shown", b"menu: failed"),
                    data.replace(b"43014000", b"43024000"), data.replace(b"70b53000", b"70b63000"),
                    data.replace(b"46d71490", b"72000000"), data.replace(b"0 drivers", b"1 drivers")):
            with self.assertRaises(ValueError):
                transcript(bad, self.state(), "-v")

    def test_pre_root_already_stopped(self):
        events = []
        ready = dict(handoff={}, providers=[])
        def request(command):
            events.append(command)
            return "T05thread:01"
        def listener(send, info, image, s):
            self.assertIs(send, request)
            self.assertIs(info, ready)
            events.append("observer")
            return "T05thread:02"
        self.assertEqual(resume(request, {}, None, None, None), "T05thread:01")
        self.assertEqual(resume(request, ready, None, None, listener), "T05thread:02")
        self.assertEqual(events, ["c", "observer"])
        for info in ({}, {"handoff": {}}, {"providers": []}):
            with self.assertRaises(ValueError):
                resume(request, info, None, None, listener)
        for status in ("S05", "E01", None, "T09"):
            with self.assertRaises(ValueError):
                resume(request, ready, None, None, lambda *args: status)

    def test_pre_root_keeps_fatal_stops(self):
        names = {k: self.VA + 4 * i for i, k in enumerate(
            ("trust_cache_runtime_init", "IOFindBSDRoot", "panic", "unixnu_fileset_unmapped", "arm_init"))}
        s = SimpleNamespace(symbols=lambda _: names, PROVIDERS={}, registrations=lambda *_: [])
        for last in ("panic", "unixnu_fileset_unmapped", "arm_init"):
            events = []
            pcs = iter((names["trust_cache_runtime_init"], names[last]))
            def request(cmd):
                if cmd.startswith(("Z1,", "z1,")):
                    return "OK"
                if cmd == "g":
                    return struct.pack("<33Q", *([0] * 32 + [next(pcs)])).hex()
                events.append(cmd)
                return "T05"
            def listener(*args):
                events.append("observer")
                return "T05"
            info = dict(events=[], handoff={})
            error = "unexpected pre-root return" if last == "arm_init" else "guest stop at " + last
            with self.assertRaisesRegex(ValueError, error):
                observe(request, info, None, s, before_root=listener)
            self.assertEqual(events, ["c", "observer"])
            if last != "arm_init":
                self.assertEqual(info["stop"]["pc"], hex(names[last]))

    def test_interrupted_timer(self):
        sent = []
        def request(packet):
            sent.append(packet)
            if packet[0] in "Zz":
                return "OK"
            if packet == "g":
                return struct.pack("<33Q", *([0] * 32 + [self.VA + 4])).hex()
            return "T05"
        info = {}
        s = SimpleNamespace(symbols=lambda path: {"rtclock_intr": self.VA})
        with self.assertRaisesRegex(ValueError, "unexpected stop"):
            timer(request, info, None, s)
        self.assertEqual(info["stop"]["pc"], hex(self.VA + 4))
        self.assertNotIn("timer_hits", info)
        self.assertEqual(sent[-2:], ["c", "g"])

    def test_read(self):
        calls = []
        def request(command):
            calls.append(command)
            return "2211"
        read = memory_reader(request)
        self.assertEqual(read(self.VA, 2), b"\x22\x11")
        for address, length in ((0, 1), (self.VA, 0), (self.VA, 2049), ((1 << 64) - 1, 2)):
            with self.assertRaises(ValueError):
                read(address, length)
        self.assertEqual(len(calls), 1)
        with self.assertRaises(ValueError):
            read(self.VA, 1)


if __name__ == "__main__":
    unittest.main()
