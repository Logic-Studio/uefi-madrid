"""Deterministic 1 MiB FAT12 superfloppy. Synthetic ARM64 handoff files only."""
from pathlib import Path
import struct
import tomllib

CONFIG = Path(__file__).resolve().parents[1] / "Resources/Configs/unixnu.toml"


def entry(name, cluster, size=0):
    return struct.pack("<11sB14xHI", name.ljust(11), 0x10 if not size else 0x21, cluster, size)


def long_name(alias):
    checksum = 0
    for byte in alias:
        checksum = (((checksum & 1) << 7) + (checksum >> 1) + byte) & 255
    text = "unixnu.toml\0\uffff".encode("utf-16le")
    return struct.pack("<B10sBBB12sH4s", 0x41, text[:10], 15, 0, checksum, text[10:22], 0, text[22:])


def build(files=()):
    data = CONFIG.read_bytes()
    cfg = tomllib.loads(data.decode())
    if len(data) > 512 or [e.get("action") for e in cfg["entry"]] != ["tools", "exit", None]:
        raise ValueError("review lab menu")
    buf = bytearray(1 << 20)
    struct.pack_into("<3s8sHBHBHHBHHHII", buf, 0, b"\xeb\x3c\x90", b"MADRID  ",
                     512, 1, 1, 2, 32, 2048, 0xf8, 6, 32, 2, 0, 0)
    struct.pack_into("<BBBI11s8s", buf, 36, 0x80, 0, 0x29, 0x8975, b"MADRID     ", b"FAT12   ")
    buf[510:512] = b"\x55\xaa"
    # FAT12 media and clusters 1..4 reserved / end of chain.
    for sector in (1, 7):
        buf[sector*512:sector*512+8] = bytes.fromhex("f8 ff ff ff ff ff ff 0f")
    alias = b"UNIXNU~1TOM"
    for sector, content in (
        (13, entry(b"EFI", 2)),
        (15, entry(b".", 2) + entry(b"..", 0) + entry(b"UNIXNU", 3)),
        (16, entry(b".", 3) + entry(b"..", 2) + long_name(alias) + entry(alias, 4, len(data))),
        (17, data),
    ):
        buf[sector*512:sector*512+len(content)] = content
    cluster = 5
    for index, (name, content) in enumerate(files, start=1):
        count = (len(content) + 511) // 512
        if not count or index >= 13 or cluster + count > 2034 or len(name) > 11:
            raise ValueError("invalid lab file")
        offset = 16 * 512 + 32 * (index + 3)
        buf[offset:offset+32] = entry(name, cluster, len(content))
        start = (13 + cluster) * 512
        buf[start:start+len(content)] = content
        for n in range(cluster, cluster + count):
            link = n + 1 if n + 1 < cluster + count else 0xfff
            shift = 4 * (n % 2)
            for sector in (1, 7):
                pos = sector * 512 + 3 * n // 2
                word, = struct.unpack_from("<H", buf, pos)
                struct.pack_into("<H", buf, pos, (word & ~(0xfff << shift)) | (link << shift))
        cluster += count
    return bytes(buf)
