"""Execute the compiled AArch64 PE against synthetic UEFI services."""
from struct import pack, unpack
from uuid import UUID

import json
from pathlib import Path
import pefile
import unicorn.arm64_const as arm
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_X0 as X0, UC_ARM64_REG_X1 as X1,
                                UC_ARM64_REG_X2 as X2, UC_ARM64_REG_X3 as X3,
                                UC_ARM64_REG_X4 as X4, UC_ARM64_REG_LR as LR,
                                UC_ARM64_REG_SP as SP, UC_ARM64_REG_PC as PC)

pe = pefile.PE("Build/OfflineProbe/MadridProbe.offline.efi")
assert pe.FILE_HEADER.Machine == 0xAA64 and pe.OPTIONAL_HEADER.Subsystem == 10
assert not hasattr(pe, "DIRECTORY_ENTRY_IMPORT")
report, = [sym.address for sym in pe.DIRECTORY_ENTRY_EXPORT.symbols
           if sym.name == b"MadridObservation"]
image = pe.get_memory_mapped_image(ImageBase=0x300000)
stock = json.loads(Path("Resources/Configs/stock.json").read_text())
low, high = [int(x, 16) for x in stock["stock_only"]["Display_Reserved"]]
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
    put(st + 12, 0 if case == "short_st" else 120)
    put(bs + 12, 0 if case == "short_bs" else 376)
    put(st + 56, 123)
    put(st + 64, 0 if case == "headless" else out)
    put(st + 96, bs)
    write(bs, b"BOOTSERV")
    put(bs + 152, handle)
    put(bs + 56, memory)
    put(out + 8, output)
    put(gop + 24, mode)
    pitch = 1248 if case == "padded" else 1216
    fmt = dict(blt=3, mask=2, bgr=1).get(case, 0)
    length = pitch * 2624 * 4
    fb = dict(outside=low-4, overrun=high-length+4, misaligned=low+1,
              edge=high-length).get(case, low+4096)
    write(mode, pack("<IIQQQQ", 1, int(case == "mode"), info, 36, fb, 1 if case == "short" else length))
    write(info, pack("<9I", 0, 596 if case == "other" else 1208, 2624,
                     fmt, 0, 0, 0, 0, pitch))
    write(handle, b"\xc0\x03\x5f\xd6" * 3)  # ret
    calls = []

    def service(uc, addr, size, data):
        calls.append(addr)
        status = 0
        if addr == handle:
            assert reg(X0) == 123
            assert read(reg(X1), 16) == UUID("9042a9de-23dc-4a38-96fb-7aded080516a").bytes_le
            put(reg(X2), gop)
            if case == "missing":
                status = ERROR | 14
        elif addr == memory:
            assert unpack("<Q", read(reg(X0), 8))[0] == 131072
            put(reg(X0), 96 if case == "absent" else 144)
            put(reg(X2), 1)
            put(reg(X3), 0 if case == "bad" else 48)
            write(reg(X4), pack("<I", 1))
            for i, attr in enumerate((1 << 63, 0)):
                write(reg(X1) + 48 * i, pack("<I4xQQQQ", 7, 0x10000000 * (i+1),
                                             0, 8192 >> i, attr))
            descriptor = pack("<I4xQQQQ", 7 if case == "free" else 0, low, 0,
                              1 if case == "partial" else (high-low)//4096,
                              1 << 63 if case == "runtime" else 0)
            write(reg(X1) + 96, descriptor)
            if case == "duplicate":
                write(reg(X1), descriptor)
            if case == "overflow":
                put(reg(X1) + 24, 1 << 62)
            if case == "alias":
                put(reg(X1) + 48 + 8, 0x10001000)
            if case == "zero":
                put(reg(X1) + 24, 0)
            if case == "large":
                put(reg(X0), 131120)
            if case == "unaligned":
                put(reg(X1) + 8, 1)
            if case == "no_ram":
                put(reg(X1) + 48, 0)
            if case == "full":
                status = ERROR | 5
        else:
            raise AssertionError("unexpected console call")
        uc.reg_write(X0, status)

    cpu.hook_add(UC_HOOK_CODE, service, begin=handle, end=output)
    # Protect the synthetic system table, GOP and service vectors against writes.
    write(done, pack("<I", 0xd2800aa8))  # mov x8, #0x55
    cpu.mem_protect(st, 0x7000, 5)
    before = read(st, 0x7000)
    cpu.reg_write(SP, 0x51fff0)
    # The caller resumes with a sentinel instruction, on success and all errors.
    saved = {getattr(arm, f"UC_ARM64_REG_X{i}"): 0xabc000 + i for i in range(19, 30)}
    for register, value in saved.items():
        cpu.reg_write(register, value)
    cpu.reg_write(X0, 0 if case == "no_image" else 0x1234)
    cpu.reg_write(LR, done)
    cpu.reg_write(X1, st if case != "null" else 0)
    cpu.emu_start(base + pe.OPTIONAL_HEADER.AddressOfEntryPoint, done + 4, count=50000)
    assert reg(PC) == done + 4 and reg(arm.UC_ARM64_REG_X8) == 0x55
    assert all(reg(k) == v for k, v in saved.items())
    assert reg(X0) == expected, (case, hex(reg(X0)))
    assert reg(SP) == 0x51fff0 and read(st, 0x7000) == before
    values = unpack("<7Q", read(base + report, 56))
    if not expected:
        assert calls == [handle, memory]
        assert values == (int.from_bytes(b"MD38", "little"), pitch, fmt, fb, length, 4096, 3)
    else:
        assert values[0] == 0
    print(case, "OK")


for name, code in dict(ok=0, null=3, missing=14, other=3, short=3, blt=3,
                       bad=33, full=5, headless=0, outside=3, overrun=3, edge=0,
                       misaligned=3, mask=3, bgr=0, padded=0, absent=3, free=3,
                       partial=3, runtime=3, duplicate=33, overflow=33,
                       alias=33, zero=33, large=33, unaligned=33, no_ram=14,
                       no_image=3, short_st=3, short_bs=3, mode=6).items():
    run(name, ERROR | code if code else 0)
