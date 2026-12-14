"""Run negative controls and verify the entire volatile framebuffer in QEMU."""
import subprocess
import zlib

from board import CONFIG, ROOT

fd = ROOT / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd"
profile = CONFIG["validation"]
base = CONFIG["uefi_fd"]["base"]


def run(cookie, dtb=True):
    cmd = ["qemu-system-aarch64", "-machine", "virt,gic-version=3", "-cpu", profile["cpu"],
           "-m", f"{profile['ram_mib']}M", "-smp", "1", "-nodefaults", "-display", "none",
           "-nic", "none", "-serial", "stdio", "-monitor", "none", "-no-reboot"]
    if dtb:
        cmd += ["-device", f"loader,file={ROOT}/Build/madrid.dtb,addr=0x41300000,force-raw=on"]
    if cookie:
        cmd += ["-device", "loader,addr=0x40ff0000,data=0x4d414452,data-len=4"]
    cmd += ["-device", f"loader,file={fd},addr={base:#x},cpu-num=0,force-raw=on"]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=8 if cookie and dtb else 2)
    except subprocess.TimeoutExpired as exc:
        return exc.stdout or b""
    raise SystemExit(f"QEMU stopped early {result.returncode}: {result.stderr[:1024]!r}")


if __name__ == "__main__":
    if run(False):
        raise SystemExit("unexpected output without loader cookie")
    print("No-cookie control: serial silent for 2 seconds")
    if run(True, False) != b"MADRID:SEC\n":
        raise SystemExit("missing DTB must stop before DXE")
    print("Missing FDT control: SEC only")
    bars = [0xff0000, 0x00ff00, 0x0000ff, 0xffffff]
    scanline = b"".join(color.to_bytes(4, "little") * (1208 // 4) for color in bars)
    crc = zlib.crc32(scanline * 2624)
    expected = (f"MADRID:SEC\nMADRID:DXE\nMADRID:SM8975 HOB OK\n"
                f"MADRID:GOP 1208x2624 CRC32={crc:08X}\nMADRID:HALT\n").encode()
    output = run(True)
    print(output[:4096].decode("ascii", errors="replace"))
    # PrintLib.AsciiSPrint expands LF into CRLF, direct SerialPortWrite does not.
    if output.replace(b"\r\n", b"\n") != expected:
        raise SystemExit(f"expected {expected!r}, received {output[:1024]!r}")
