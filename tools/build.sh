#!/usr/bin/env bash
set -euo pipefail
mu=$(realpath "$1")
board=$(realpath "$2")
soc=$(realpath "$3")
unixnu=$(realpath "${4:?expected UniXNU checkout as argument 4}")
test "$(git -C "$unixnu" rev-parse HEAD)" = 0f59c6709de4cab67de1e0dc5e69942ebda2d3d5
git -C "$unixnu" diff --quiet HEAD -- package/UniXNUPkg
fdt="$mu/Mu_Basecore/MdePkg/Library/BaseFdtLib/libfdt"
test "$(git -C "$fdt" rev-parse HEAD)" = cfff805481bdea27f900c32698171286542b8d3c
git -C "$fdt" diff --quiet HEAD -- libfdt
cd "$(dirname "$0")/.."
python3 -B tools/board.py "$board" "$soc"
core="$mu/Mu_Basecore"
test "$(git -C "$mu" rev-parse HEAD)" = 08427148f2f344615b0106922aefdfaea6f1269c
test "$(git -C "$core" rev-parse HEAD)" = b4c49a7fbd6172980d61960cb5a8eea5832b1fae
export WORKSPACE="$PWD" CONF_PATH="$PWD/Conf" PYTHON_COMMAND=python3
export CLANG_BIN=/usr/lib/llvm-18/bin/
# Madrid virt has no embedded-payload mailbox. Stage only committed sources.
mkdir -p Conf
stage=$(mktemp -d "$PWD/Conf/v2.XXXXXXXX")
git -C "$unixnu" archive HEAD package/UniXNUPkg | tar -x -C "$stage"
driver="$stage/package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c"
test "$(grep -Fc 'CONST UINT64 *Mailbox = (CONST UINT64 *)(UINTN)0xA70FF000ULL;' "$driver")" = 1
sed -i 's/CONST UINT64 \*Mailbox = (CONST UINT64 \*)(UINTN)0xA70FF000ULL;/CONST UINT64 Mailbox[3] = { 0, 0, 0 };/' "$driver"
grep -Fq 'CONST UINT64 Mailbox[3] = { 0, 0, 0 };' "$driver"
if grep -qi 'a70ff000' "$driver"; then exit 1; fi
export PACKAGES_PATH="$PWD/Platforms/Xiaomi:$PWD/Silicon/Qualcomm:$mu/Silicon/Silicium:$core:$stage/package"
export EDK_TOOLS_PATH="$core/BaseTools"
export PATH="$EDK_TOOLS_PATH/BinWrappers/PosixLike:$EDK_TOOLS_PATH/Source/C/bin:$CLANG_BIN:$PATH"
export SOURCE_DATE_EPOCH=1797120000
for item in build_rule tools_def target; do
  cp "$EDK_TOOLS_PATH/Conf/$item.template" "Conf/$item.txt"
done
make -C "$EDK_TOOLS_PATH/Source/C" -j4 GenFw GenFv GenFfs GenSec LzmaCompress GenCrc32 TianoCompress VfrCompile > Conf/host.log
build -p Platforms/Xiaomi/madridPkg/madrid.dsc -a AARCH64 -b RELEASE -t CLANGPDB -n 4 \
  -D FD_BASE=0x41000000 -D FD_SIZE=0x200000 -D FD_BLOCKS=512 > Conf/build.log 2>&1 || {
    grep -i -C 3 -E 'error:|: error |not found|exception:|failed to' Conf/build.log | head -100 || true
    tail -20 Conf/build.log
    exit 1
  }
fd=Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd
test "$(stat -c %s "$fd")" = 2097152
python3 tools/verify.py
tail -12 Conf/build.log
