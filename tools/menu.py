"""Interact with the real UniXNU menu in a diskless QEMU guest on Linux."""
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import tempfile
import time
import zlib

from board import ROOT, require


def snapshot(ram, address, path):
    width, height, stride = 1208, 2624, 1216
    length = height * stride * 4
    require(0x42000000 <= address <= 0x70000000 - length, "outside GOP heap")
    with ram.open("rb") as stream:
        stream.seek(address - 0x40000000)
        raw = stream.read(length)
    require(len(raw) == length, "short frame")
    rows = bytearray()
    for y in range(height):
        start = y * stride * 4
        row = raw[start:start+width*4]
        rgb = bytearray(width*3)
        for channel in range(3):
            rgb[channel::3] = row[2-channel::4]
        rows.append(0)
        rows.extend(rgb)

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                     chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return zlib.crc32(rows)


def session(cmd, manual=False, darwin=False):
    keys = iter(b"3" if darwin else b"1j\rx12")
    frames = []
    directory = ROOT / "Build/menu"
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        ram = Path(temp) / "ram"
        cmd = cmd.copy()
        cmd[cmd.index("-machine")+1] += ",memory-backend=lab"
        cmd.extend(["-object", f"memory-backend-file,id=lab,size={cmd[cmd.index('-m')+1]},mem-path={ram},share=on"])
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as vm:
            output = bytearray()
            try:
                deadline = time.monotonic() + 20
                while not output.endswith(b"MADRID:HALT\n"):
                    require(select.select([vm.stdout], [], [], max(0, deadline-time.monotonic()))[0],
                            "timeout waiting for menu")
                    data = os.read(vm.stdout.fileno(), 4096)
                    require(data and len(output) < 65536, "unexpected guest exit or log flood")
                    output.extend(data)
                    if output.endswith(b"MADRID:ENTRY41\n"):
                        from handoff import validate
                        require(darwin or manual, "unexpected DarwinBoot entry")
                        require(b"xnu: handing off 0 staged kext(s) to loader" in output, "loader not called")
                        validate(ram)
                        return bytes(output)
                    if manual:
                        print(data.decode("ascii", "replace"), end="", flush=True)
                    require(not re.search(rb"MADRID:E[0-9]{2}", output), "guest reported failure")
                    if not output.endswith(b"MADRID:KEY\n"):
                        continue
                    match = re.search(rb"MADRID:FRAME ([A-Fa-f0-9]+)", output)
                    require(match, "no main GOP")
                    dest = directory / ("current.png" if manual else f"{len(frames):02}.png")
                    frames.append(snapshot(ram, int(match[1], 16), dest))
                    if manual:
                        key = input(f"{dest} [1/2/3, j/k, Enter] ") or "\r"
                        require(key in ("1", "2", "3", "j", "k", "\r"), "unknown key")
                        vm.stdin.write(key.encode())
                        deadline = time.monotonic() + 20
                    else:
                        vm.stdin.write(bytes([next(keys)]))
                require(not darwin, "DarwinBoot returned to menu")
                if not manual:
                    require(len(frames) == 6 and len(set(frames[:4])) == 4 and
                            frames[1] == frames[4] and frames[0] == frames[5], "menu redraw")
                    print("GOP frame CRC32:", [f"{v:08x}" for v in frames])
                    require(frames[:4] == [0x512bf8fe, 0xa1e24177, 0xba254025, 0x6b6253f7],
                            "review primary menu rendering")
                return bytes(output)
            except BaseException:
                print(output[-3000:].decode("ascii", "replace"))
                raise
            finally:
                # Preserve each independent serial trace, including early failures.
                suffix = "darwin" if darwin else "menu"
                trace = directory / f"{suffix}-{len(list(directory.glob(suffix + '-*.log'))):02}.log"
                trace.write_bytes(output)
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    from emulate import command
    session(command(), manual=True)
