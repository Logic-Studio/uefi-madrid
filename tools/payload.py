"""Build a tiny MH_EXECUTE receiver and a Madrid ADT for the virtual guest."""
from pathlib import Path
import struct
import subprocess
import sys
import tomllib

VA = 0xfffffe0008000000
SEED = b"MADRID41" + bytes(16384 - 8)


def macho(code):
    if not 0 < len(code) <= 16384:
        raise ValueError("receiver size")
    header = struct.pack("<8I", 0xfeedfacf, 0x100000c, 2, 2, 2, 360, 0, 0)
    segment = struct.pack("<II16s4Q4I", 0x19, 72, b"__TEXT", VA, 16384,
                          4096, len(code), 5, 5, 0, 0)
    thread = struct.pack("<4I256xQ8x", 5, 288, 6, 68, VA)
    return (header + segment + thread).ljust(4096, b"\0") + code


def files(board, soc, upstream, out):
    sys.path.insert(0, str(upstream / "scripts"))
    from unixnu.devicetree import generate
    from unixnu.profiles import merge
    cfg = tomllib.loads((board / "board.toml").read_text(encoding="utf8"))
    profile = board / "os-profiles" / cfg["board"]["os_profile"] / "profile.toml"
    config = merge(tomllib.loads(profile.read_text(encoding="utf8")), cfg)
    config["payload"]["adt"].update(owned_memory_size=0x10000000, loader_inputs=True,
                                    owned_memory_outside_ranges=16)
    source = out / "guest.dts"
    source.write_text('/include/ "madrid.dts"\n/ { memory@42000000 { device_type = "memory"; '
                      'reg = <0 0x42000000 0 0x10000000>; }; };\n')
    dtb = out / "guest.dtb"
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-i", board / "dts",
                    "-i", soc / "dts", "-o", dtb, source], check=True)
    tree = generate(dtb, config, unique_chip_id="1", data=True)
    (out / "guest.adt").write_bytes(tree)
    obj = out / "entry.o"
    binary = out / "entry.bin"
    subprocess.run(["clang", "--target=aarch64-none-elf", "-c", Path(__file__).with_name("entry.S"),
                    "-o", obj], check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", obj, binary], check=True)
    return [(b"KERNEL", macho(binary.read_bytes())), (b"KERNEL  ADT", tree), (b"INITRD", SEED)]
