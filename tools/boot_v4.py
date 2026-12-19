"""Package the lab FD in a disposable v4 image using the upstream assembler."""
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import zlib
from unixnu import bootimg

mu, board, fd = (Path(x).resolve() for x in sys.argv[1:])
cfg = tomllib.loads((board / "board.toml").read_text())
cfg["firmware"] = {"config": "madrid"}
with tempfile.TemporaryDirectory() as tmp:
    stage = Path(tmp)
    for rel in ("Resources/Scripts/mkbootimg.py", "BootShim/BootShim.S", "Resources/Configs/madrid.toml"):
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = Path("tools/BootShim.S") if rel.endswith(".S") else mu / rel
        shutil.copyfile(Path(rel) if rel.endswith("toml") else src, dest)
    ctx = SimpleNamespace(board=cfg, work=stage)
    out = bootimg.build(ctx, stage, fd, Path("Build/madrid.dtb"), Path("Build/fixture.bin"))
    report = json.loads(out.with_suffix(".json").read_text())
    data = out.read_bytes()
    packed = Path("Build/fixture.unxn").read_bytes()
    tree = Path("Build/madrid.dtb").read_bytes()
    pos = report["shim_bytes"] + fd.stat().st_size

    def unpack(image):
        if len(image) < 8192 or image[:8] != b"ANDROID!":
            raise ValueError("invalid Android header")
        size, ram, _, header = struct.unpack_from("<4I", image, 8)
        if (header != 1584 or ram or struct.unpack_from("<I", image, 40)[0] != 4 or
                struct.unpack_from("<I", image, 1580)[0] != 4096 or any(image[-4096:]) or
                len(image) != 8192 + ((size + 4095) & -4096)):
            raise ValueError("v4 size, signature slot or ramdisk mismatch")
        gzip = zlib.decompressobj(31)
        body = gzip.decompress(image[4096:4096+size], 0x400000)
        if (len(body) > 0x400000 or not gzip.eof or gzip.unused_data != tree or len(body) < pos or
                body[report["shim_bytes"]:pos] != fd.read_bytes() or
                struct.unpack_from("<Q", body, 16)[0] != len(body) or
                body[pos:] != packed.ljust((len(packed)+4095) & -4096, b"\0")):
            raise ValueError("v4 shim, firmware, embedded FAT or DTB mismatch")
        return body

    body = unpack(data)
    for offset in (0, 8, 12, 20, 40, 1580, 4096, len(data)-1):
        bad = bytearray(data)
        bad[offset] ^= 1
        try:
            unpack(bad)
        except (ValueError, zlib.error):
            continue
        raise ValueError(f"accepted damaged v4 field at {offset}")
    print("Rejected 8 malformed Android v4 envelopes")
    Path("Build/v4.bin").write_bytes(body)
    print("Madrid lab v4 verified", report)
