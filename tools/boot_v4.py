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

mu, board, fd = map(lambda x: Path(x).resolve(), sys.argv[1:])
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
    size, ram, _, header = struct.unpack_from("<4I", data, 8)
    gzip = zlib.decompressobj(31)
    body = gzip.decompress(data[4096:4096+size])
    pos = report["shim_bytes"] + fd.stat().st_size
    packed = Path("Build/fixture.unxn").read_bytes()
    if (header != 1584 or ram or report["header_version"] != 4 or
            struct.unpack_from("<I", data, 1580)[0] != 4096 or any(data[-4096:]) or
            len(data) != 8192 + ((size + 4095) & -4096) or
            struct.unpack_from("<Q", body, 16)[0] != len(body) or
            body[pos:] != packed.ljust((len(packed)+4095) & -4096, b"\0")):
        raise ValueError("v4 envelope or embedded FAT mismatch")
    Path("Build/v4.bin").write_bytes(body)
    print("Madrid lab v4 verified", report)
