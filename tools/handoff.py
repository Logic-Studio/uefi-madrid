"""Inspect the actual guest after DarwinEnter, without calling EFI services."""
import struct
from board import ROOT, require
from payload import SEED, VA


def validate(ram):
    def read(pa, size):
        require(0x40000000 <= pa <= 0x72000000 - size, "guest address")
        with ram.open("rb") as stream:
            stream.seek(pa - 0x40000000)
            data = stream.read(size)
        require(len(data) == size, "short guest read")
        return data

    x0, pc, el, control = struct.unpack("<4Q", read(0x41700000, 32))
    print(f"DarwinEnter PC={pc:#x} x0={x0:#x} EL={el >> 2} SCTLR={control:#x}")
    require(el == 4 and not control & 0x1005, "EL1 or MMU/cache state")
    args = read(x0, 0x480)
    revision, version, va, pa, size, top = struct.unpack_from("<HH4x4Q", args)
    require((revision, version, va, pa, size) == (2, 2, VA, pc, 0x10000000), "window ABI")
    require(pa == 0x42000000 and x0 == pa + 16384, "synthetic bank or kernel alignment")
    require(struct.unpack_from("<Q", args, 0x478)[0] == size, "actual memory")
    video, display, row, width, height, depth = struct.unpack_from("<6Q", args, 40)
    require((display, row, width, height, depth) == (1, 4864, 1208, 2624, 32), "GOP ABI")
    require(pa + size <= video <= 0x72000000 - row * height, "video overlaps owned RAM")
    require(args[108:].split(b"\0", 1)[0] == b"madrid-lab outside-bs=0 payload-disk-outside=0 outside-splash-tail=0", "command line")
    tree_va, length = struct.unpack_from("<QI", args, 96)
    address = tree_va - va + pa
    source = (ROOT / "Build/guest.adt").read_bytes()
    require(address == x0 + 16384 and length == len(source), "ADT translation")
    tree = bytearray(read(address, length))
    for key, count in [(b"RAMDisk", 16), (b"darwinboot-loader-inputs", 64),
                       (b"darwinboot-memory-outside", 256)]:
        tag = struct.pack("<32sI", key, count)
        require(source.count(tag) == 1, "ADT property count")
        start = source.index(tag) + len(tag)
        if count == 16:
            disk, nbytes = struct.unpack_from("<QQ", tree, start)
            require(disk == ((address + length + 16383) & -16384) and nbytes == len(SEED)
                    and top == disk + nbytes <= pa + size, "initrd placement")
            require(read(disk, nbytes) == SEED, "initrd data")
        elif count == 256:
            ranges = sorted((a, a+n) for a, n in struct.iter_unpack("<QQ", tree[start:start+count])
                            if a or n)
            require(ranges, "no outside memory in final EFI map")
            prev = 0x42000000
            for a, b in ranges:
                require(prev <= a < b <= 0x72000000 and (a | b) % 4096 == 0, "outside bounds")
                require(a >= pa + size and (b <= video or a >= video + row*height),
                        "outside memory overlaps window or GOP")
                prev = b
            print("EFI to ADT free ranges:", [(hex(a), hex(b)) for a, b in ranges])
        else:
            buf, length_in, kind, state, _ = struct.unpack_from("<QQIIQ", tree, start + 32)
            print(f"EFI initrd source={buf:#x} type={kind} state={state:#x}")
            require(length_in == len(SEED) and state & 3 == 3 and kind == 4 and
                    buf >= pa + size and buf + length_in <= 0x72000000,
                    "final EFI map did not identify initrd")
        tree[start:start+count] = bytes(count)
    require(tree == source and b"iPhone17,1" in tree and b"xiaomi,madrid" in tree, "ADT drift")
    print(f"ENTRY41 PASS: ADT={address:#x} initrd={disk:#x} top={top:#x}")


if __name__ == "__main__":
    from emulate import command
    from menu import session
    for mode in (False, True):
        print("DarwinBoot transport:", "v4 embedded" if mode else "chosen")
        session(command(v4=mode), darwin=True)
