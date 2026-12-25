"""Negative checks against the FD just built, without changing any files."""
from board import ROOT
from verify import verify, verify_inner
from uuid import UUID


def rejected(data, expected, check=verify):
    try:
        check(data)
    except ValueError as exc:
        if not str(exc).startswith(expected):
            raise
        return
    raise SystemExit(f"accepted invalid FD: {expected}")


if __name__ == "__main__":
    fd = (ROOT / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd").read_bytes()
    inner = verify(fd)
    registrar = UUID("29B950CF-586D-49EA-9D71-F88645CCDAF6").bytes_le
    rejected(inner.replace(registrar, bytes(16), 1), "unexpected FFS type", verify_inner)
    ram = UUID("75CA63AD-FBAE-4A06-92A0-F937C671251D").bytes_le
    madrid = UUID("D7C2F20F-1718-4492-85AF-92AF92FBB243").bytes_le
    rejected(inner.replace(ram, bytes(16), 1), "unexpected FFS type", verify_inner)
    rejected(inner.replace(ram, madrid, 1), "unexpected FFS type", verify_inner)
    print("Rejected foreign and duplicate DXE driver identities")
    rejected(fd[:-1], "FD size")
    rejected(bytes(4) + fd[4:], "reset vector")
    damaged = bytearray(fd)
    damaged[50] ^= 1
    rejected(bytes(damaged), "FV checksum")
    sec = UUID("9AFFB503-E643-4141-8B90-17E8588B1D35").bytes_le
    rejected(fd.replace(sec, bytes(16), 1), "unexpected FFS type")
    print("Rejected truncated FD, invalid entry branch, corrupt FV checksum and foreign SEC GUID")
