"""Run negative controls and verify the entire volatile framebuffer in QEMU."""
import re
import struct
import tempfile
from pathlib import Path
import subprocess
import zlib

from board import CONFIG, ROOT

fd = ROOT / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd"
profile = CONFIG["validation"]
base = CONFIG["uefi_fd"]["base"]


def status_crc(rear):
    digits = {"8": "75757", "9": "75717", "7": "71111", "5": "74717",
              " ": "00000", "0": "75557", "4": "55711"}
    text, scale, stride, rows = ("04", 32, 640, 976) if rear else ("8975 04", 24, 1216, 2624)
    pixels = bytearray(stride * rows * 4)
    for i, char in enumerate(text):
        for y in range(5 * scale):
            mask = int(digits[char][y // scale])
            for x in range(3 * scale):
                if mask & (4 >> (x // scale)):
                    dx, dy = (i * 4 * scale + x, y)
                    px, py = (377 - dy, 376 + dx) if rear else (280 + dx, 1252 + dy)
                    offset = (py * stride + px) * 4
                    pixels[offset:offset+4] = b"\xff\xff\xff\0"
    return zlib.crc32(pixels)


def loader(argument, target=base):
    # AArch64 MOVZ X0, #slot, LSL #16 / MOVZ X16, #FD, LSL #16 / BR X16.
    # QEMU loads these three instructions in synthetic RAM beside its cookie.
    def mov(register, value):
        if not 0 <= value < 2**32 or value & 65535:
            raise ValueError("lab address")
        return 0xd2a00000 | ((value >> 16) << 5) | register

    return struct.pack("<3I", mov(0, argument), mov(16, target), 0xd61f0200)


def command(cookie=True, dtb=True, fixture=True, altered=None, argument=0x41300000, packed=False, v4=False):
    cmd = ["qemu-system-aarch64", "-machine", "virt,gic-version=3", "-cpu", profile["cpu"],
           "-m", f"{profile['ram_mib']}M", "-smp", str(profile["cpus"]), "-nodefaults", "-display", "none",
           "-nic", "none", "-serial", "stdio", "-monitor", "none", "-no-reboot"]
    if v4:
        if packed or altered or not fixture:
            raise ValueError("ambiguous v4 inputs")
    elif packed:
        source = ROOT / "Build/fixture.unxn"
        address, capacity = CONFIG["virt_regions"]["PackedInitrd"]
        size = source.stat().st_size
        if not 32 <= size <= capacity:
            raise ValueError("packed fixture size")
        mailbox = ROOT / "Build/mailbox.bin"
        mailbox.write_bytes(struct.pack("<8sQQ", b"UNXNRDK1", address, size))
        cmd += ["-device", f"loader,file={source},addr={address:#x},force-raw=on",
                "-device", f"loader,file={mailbox},addr={profile['mailbox']:#x},force-raw=on"]
    elif fixture:
        source = altered or ROOT / "Build/fixture.bin"
        cmd += ["-device", f"loader,file={source},addr=0x41500000,force-raw=on"]
    if dtb:
        cmd += ["-device", f"loader,file={ROOT}/Build/madrid.dtb,addr=0x41300000,force-raw=on"]
    if cookie:
        cmd += ["-device", "loader,addr=0x40ff0000,data=0x4d414452,data-len=4"]
    shim = ROOT / "Build/virt-entry.bin"
    target = 0x41800000 if v4 else base
    image = ROOT / "Build/v4.bin" if v4 else fd
    shim.write_bytes(loader(argument, target))
    cmd += ["-device", f"loader,file={image},addr={target:#x},force-raw=on",
            "-device", f"loader,file={shim},addr=0x40ff1000,cpu-num=0,force-raw=on"]
    return cmd


def run(cookie, dtb=True, fixture=True, altered=None, argument=0x41300000, *, wrong_cpu=False):
    cmd = command(cookie, dtb, fixture, altered, argument)
    if wrong_cpu:
        cmd[cmd.index("-cpu") + 1] = "cortex-a72"
    elif argument == 0x41300000 and cookie and dtb and fixture and not altered:
        from menu import session
        return session(cmd)
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=2)
    except subprocess.TimeoutExpired as exc:
        return exc.stdout or b""
    raise SystemExit(f"QEMU stopped early {result.returncode}: {result.stderr[:1024]!r}")


if __name__ == "__main__":
    if run(True, wrong_cpu=True):
        raise SystemExit("unexpected output on an unrelated CPU")
    print("A72 negative control silent with a valid lab cookie")
    if run(False):
        raise SystemExit("unexpected output without loader cookie")
    print("No-cookie control: serial silent for 2 seconds")
    wrong_x0 = run(True, argument=0xffff0000)
    if wrong_x0 != b"MADRID:SEC\nMADRID:E09 X0\n":
        raise SystemExit(f"unexpected loader x0 result {wrong_x0[:256]!r}")
    print("Wrong x0 control: SEC only")
    if run(True, False) != b"MADRID:SEC\nMADRID:E10 FDT\n":
        raise SystemExit("missing DTB must stop before DXE")
    print("Missing FDT control: SEC only")
    if run(True, fixture=False) != b"MADRID:SEC\nMADRID:E11 INITRD\n":
        raise SystemExit("missing fixture must stop before DXE")
    print("Missing test initrd: SEC only")
    with tempfile.TemporaryDirectory() as tmp:
        damaged = Path(tmp) / "damaged.bin"
        body = bytearray((ROOT / "Build/fixture.bin").read_bytes())
        body[-1] ^= 1
        damaged.write_bytes(body)
        if run(True, altered=damaged) != b"MADRID:SEC\nMADRID:E11 INITRD\n":
            raise SystemExit("altered initrd accepted")
    print("Corrupt test initrd: SEC only")
    colors = [bytes((b, g, r, 0)) for r, g, b in
              [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]]
    main = (b"".join(c * 302 for c in colors) + b"\xa5" * 32) * 2624
    rear = b"".join((c * 596 + b"\xa5" * 176) * 244 for c in colors)
    prefix = ("MADRID:SEC\nMADRID:DXE\nMADRID:SM8975 HOB OK\n"
                f"MADRID:GOP 1208x2624 stride=1216 CRC32={zlib.crc32(main):08X}\n"
                f"MADRID:GOP 596x976 stride=640 CRC32={zlib.crc32(rear):08X}\n"
                "MADRID:ISOLATED\n"
                f"MADRID:04 STATUS0 CRC32={status_crc(False):08X}\n"
                f"MADRID:04 STATUS1 CRC32={status_crc(True):08X}\n"
                "MADRID:05 UniXNURamDiskDxe 2048x512 READONLY OK\nMADRID:06 DiskIo FAT12 unixnu.toml OK\n").encode()
    from menu import session
    for transport, output in [("chosen", run(True)), ("UNXNFAT1", session(command(packed=True)))]:
        print("Checking", transport)
        print(output[:4096].decode("ascii", errors="replace"))
        # PrintLib.AsciiSPrint expands LF into CRLF, direct SerialPortWrite does not.
        output = output.replace(b"\r\n", b"\n")
        probe = re.search(rb"MADRID:01 SEC-DXE LOG OK\nMADRID:02 GIC=3/3 PSCI=([0-9A-F]{8})\n"
                          rb"MADRID:03 BRK ESR=F2000020\n", output)
        if not probe or not 2 <= int(probe[1], 16) < 0x20000:
            raise SystemExit("virt platform diagnostics failed")
        expected = prefix.replace(b"MADRID:SM8975 HOB OK\n", b"MADRID:SM8975 HOB OK\n" + probe[0])
        if not output.startswith(expected):
            raise SystemExit("platform or storage failed")
        menu = output[len(expected):]
        for marker in (rb"UNIXNU: config: loaded \EFI\UniXNU\unixnu.toml",
                       b"config: 3 entries", b"UNIXNU: ui: graphics 1208x2624", b"portrait layout", b"default 0 'madrid-tools'",
                       b"input yes", b"menu: key 1, booting 0", b"default 0 'back'",
                       b"menu: enter, booting 1",
                       b"MADRID:TOOL PRIMARY OK", b"menu: key 1, booting 0",
                       b"menu: key 2, booting 1", b"UNIXNU: action: exit"):
            _, found, menu = menu.partition(marker)
            if not found:
                raise SystemExit(f"missing menu marker {marker!r}")
        if not menu.endswith(b"MADRID:07 MENU RETURN OK\nMADRID:HALT\n"):
            raise SystemExit(f"expected {expected!r}, received {output[:1024]!r}")
