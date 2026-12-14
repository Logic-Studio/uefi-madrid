"""Execute the compiled AArch64 PE against synthetic UEFI services."""
from struct import pack, unpack
from uuid import UUID

import pefile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_X0 as X0, UC_ARM64_REG_X1 as X1,
                                UC_ARM64_REG_X2 as X2, UC_ARM64_REG_X3 as X3,
                                UC_ARM64_REG_X4 as X4, UC_ARM64_REG_LR as LR,
                                UC_ARM64_REG_SP as SP, UC_ARM64_REG_PC as PC)

pe = pefile.PE("Build/OfflineProbe/MadridProbe.offline.efi")
assert pe.FILE_HEADER.Machine == 0xAA64 and pe.OPTIONAL_HEADER.Subsystem == 10
assert not hasattr(pe, "DIRECTORY_ENTRY_IMPORT")
image = pe.get_memory_mapped_image(ImageBase=0x300000)
ERROR = 1 << 63


def run(case, expected):
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    base = 0x300000
    cpu.mem_map(base, pe.OPTIONAL_HEADER.SizeOfImage)
    cpu.mem_write(base, image)
    cpu.mem_map(0x500000, 0x20000)
    st, bs, out, gop, mode, info = range(0x500000, 0x506000, 4096)
    handle, memory, output, done = range(0x506000, 0x506010, 4)
    write, read, reg = cpu.mem_write, cpu.mem_read, cpu.reg_read

    def put(address, value):
        write(address, pack("<Q", value))

    write(st, b"IBI SYST")
    put(st + 56, 123)
    put(st + 64, out)
    put(st + 96, bs)
    write(bs, b"BOOTSERV")
    put(bs + 152, handle)
    put(bs + 56, memory)
    put(out + 8, output)
    put(gop + 24, mode)
    write(mode, pack("<IIQQQQ", 1, 0, info, 36, 0x90000000,
                     1 if case == "short" else 1216 * 2624 * 4))
    write(info, pack("<9I", 0, 596 if case == "other" else 1208, 2624,
                     3 if case == "blt" else 0, 0, 0, 0, 0, 1216))
    write(handle, b"\xc0\x03\x5f\xd6" * 3)  # ret
    lines = []

    def service(uc, addr, size, data):
        status = 0
        if addr == handle:
            assert reg(X0) == 123
            assert read(reg(X1), 16) == UUID("9042a9de-23dc-4a38-96fb-7aded080516a").bytes_le
            put(reg(X2), gop)
            if case == "missing":
                status = ERROR | 14
        elif addr == memory:
            assert unpack("<Q", read(reg(X0), 8))[0] == 131072
            put(reg(X0), 96)
            put(reg(X2), 1)
            put(reg(X3), 0 if case == "bad" else 48)
            write(reg(X4), pack("<I", 1))
            for i, attr in enumerate((1 << 63, 0)):
                write(reg(X1) + 48 * i, pack("<I4xQQQQ", 7, 0x10000000 * (i+1),
                                             0, 8192 >> i, attr))
            if case == "full":
                status = ERROR | 5
        elif addr == output:
            assert reg(X0) == out
            lines.append(read(reg(X1), 160).decode("utf-16le").split("\0")[0])
            if case == "console":
                status = ERROR | 7
        uc.reg_write(X0, status)

    cpu.hook_add(UC_HOOK_CODE, service, begin=handle, end=output)
    cpu.reg_write(SP, 0x51fff0)
    cpu.reg_write(LR, done)
    cpu.reg_write(X1, st if case != "null" else 0)
    cpu.emu_start(base + pe.OPTIONAL_HEADER.AddressOfEntryPoint, done, count=50000)
    assert reg(PC) == done and reg(X0) == expected, (case, hex(reg(X0)))
    if not expected:
        assert [int(line.split("=")[1], 16) for line in lines] == [
            1216, 0, 0x90000000, 1216 * 2624 * 4, 4096]
    else:
        assert len(lines) == int(case == "console")
    print(case, "OK")


for name, code in dict(ok=0, null=3, missing=14, other=3, short=3, blt=3,
                       bad=33, full=5, console=7).items():
    run(name, ERROR | code if code else 0)
