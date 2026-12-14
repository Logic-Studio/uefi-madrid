"""Negative checks against the FD just built, without changing any files."""
from board import ROOT
from verify import verify
from uuid import UUID


def rejected(data, expected):
    try:
        verify(data)
    except ValueError as exc:
        if not str(exc).startswith(expected):
            raise
        return
    raise SystemExit(f"accepted invalid FD: {expected}")


if __name__ == "__main__":
    fd = (ROOT / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd").read_bytes()
    rejected(fd[:-1], "FD size")
    rejected(bytes(4) + fd[4:], "reset vector")
    damaged = bytearray(fd)
    damaged[50] ^= 1
    rejected(bytes(damaged), "FV checksum")
    sec = UUID("9AFFB503-E643-4141-8B90-17E8588B1D35").bytes_le
    rejected(fd.replace(sec, bytes(16), 1), "unexpected FFS type")
    print("Rejected truncated FD, invalid entry branch, corrupt FV checksum and foreign SEC GUID")
