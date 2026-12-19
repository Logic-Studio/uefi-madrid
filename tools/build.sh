#!/usr/bin/env bash
set -euo pipefail
mu=$(realpath "$1")
board=$(realpath "$2")
soc=$(realpath "$3")
unixnu=$(realpath "${4:?expected UniXNU checkout as argument 4}")
git -C "$unixnu" log -1 --format="UniXNU %H"
git -C "$unixnu" diff --quiet HEAD -- package/UniXNUPkg
fdt="$mu/Mu_Basecore/MdePkg/Library/BaseFdtLib/libfdt"
test "$(git -C "$fdt" rev-parse HEAD)" = cfff805481bdea27f900c32698171286542b8d3c
git -C "$fdt" diff --quiet HEAD -- libfdt
cd "$(dirname "$0")/.."
export PATH="/usr/lib/llvm-18/bin:$PATH"
python3 -B tools/board.py "$board" "$soc" "$unixnu"
core="$mu/Mu_Basecore"
test "$(git -C "$mu" rev-parse HEAD)" = 08427148f2f344615b0106922aefdfaea6f1269c
test "$(git -C "$core" rev-parse HEAD)" = b4c49a7fbd6172980d61960cb5a8eea5832b1fae
export WORKSPACE="$PWD" CONF_PATH="$PWD/Conf" PYTHON_COMMAND=python3
export CLANG_BIN=/usr/lib/llvm-18/bin/
mkdir -p Conf
export PACKAGES_PATH="$PWD/Platforms/Xiaomi:$PWD/Silicon/Qualcomm:$mu/Silicon/Silicium:$core:$unixnu/package:$unixnu/drivers/DarwinBoot"
export EDK_TOOLS_PATH="$core/BaseTools"
export PATH="$EDK_TOOLS_PATH/BinWrappers/PosixLike:$EDK_TOOLS_PATH/Source/C/bin:$CLANG_BIN:$PATH"
export SOURCE_DATE_EPOCH=1797120000
for item in build_rule tools_def target; do
  cp "$EDK_TOOLS_PATH/Conf/$item.template" "Conf/$item.txt"
done
make -C "$EDK_TOOLS_PATH/Source/C" -j4 GenFw GenFv GenFfs GenSec LzmaCompress GenCrc32 TianoCompress VfrCompile > Conf/host.log
PYTHONPATH="$unixnu/scripts" python3 -B - <<'PY'
from pathlib import Path
import struct
import tempfile
from unixnu import ramdisk
raw, packed, decoded = (Path("Build") / x for x in ("fixture.bin", "fixture.unxn", "decoded.bin"))
ramdisk.encode(raw, packed)
ramdisk.decode(packed, decoded)
if decoded.read_bytes() != raw.read_bytes() or packed.stat().st_size > 0x100000:
    raise SystemExit("invalid upstream FAT transport")
print("UNXNFAT1 round trip:", packed.stat().st_size, "bytes")
with tempfile.TemporaryDirectory() as tmp:
    damaged = Path(tmp) / "bad.unxn"
    for offset, value in ((16, 0), (20, 0xffffffff), (24, 0), (28, 0xffffffff)):
        data = bytearray(packed.read_bytes())
        struct.pack_into("<I", data, offset, value)
        damaged.write_bytes(data)
        try:
            ramdisk.decode(damaged, decoded)
        except ValueError:
            if decoded.read_bytes() != raw.read_bytes():
                raise SystemExit("invalid payload replaced the prior decode")
            continue
        raise SystemExit(f"accepted damaged UNXNFAT1 field at {offset}")
print("Rejected 4 invalid UNXNFAT1 chunk layouts")
PY
build -p Platforms/Xiaomi/madridPkg/madrid.dsc -a AARCH64 -b RELEASE -t CLANGPDB -n 4 \
  -D FD_BASE=0x41000000 -D FD_SIZE=0x200000 -D FD_BLOCKS=512 > Conf/build.log 2>&1 || {
    grep -i -C 3 -E 'error:|: error |not found|exception:|failed to' Conf/build.log | head -100 || true
    tail -20 Conf/build.log
    exit 1
  }
fd=Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd
test "$(stat -c %s "$fd")" = 2097152
python3 tools/verify.py
PYTHONPATH="$unixnu/scripts" python3 -B tools/boot_v4.py "$mu" "$board" "$fd"
tail -12 Conf/build.log
