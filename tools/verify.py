"""Check the actual FD including its LZMA nested FV. Require the complete lab AArch64 module set."""
import hashlib
import lzma
from struct import unpack_from
from uuid import UUID

from board import CONFIG, ROOT, require


def guid(data):
    return str(UUID(bytes_le=data[:16])).upper()


def records(data, pos, header, alignment):
    while pos < len(data):
        if data[pos:pos+header] == b"\xff" * header:
            require(data[pos:] == b"\xff" * (len(data) - pos), "data in unused FV space")
            return
        require(pos + header <= len(data), "truncated record")
        field = pos + (20 if header == 24 else 0)
        length = int.from_bytes(data[field:field+3], "little")
        require(header <= length <= len(data) - pos, "invalid record length")
        yield data[pos:pos+length]
        pos = (pos + length + alignment - 1) & -alignment


def volume(data, expected):
    require(data[40:44] == b"_FVH" and unpack_from("<Q", data, 32)[0] == len(data), "FV size")
    length, = unpack_from("<H", data, 48)
    require(length >= 56 and not length % 2 and
            sum(unpack_from(f"<{length // 2}H", data)) % 65536 == 0, "FV checksum")
    files = {}
    for entry in records(data, (length + 7) & -8, 24, 8):
        kind = entry[18]
        if kind == 0xf0:  # FFS padding, may contain FV extended header
            continue
        require((kind, guid(entry)) in expected and (kind, guid(entry)) not in files,
                f"unexpected FFS type {kind:#x} {guid(entry)}")
        files[kind, guid(entry)] = list(records(entry, 24, 4, 4))
    require(files.keys() == expected, "missing firmware module")
    return files


def section(items, kind):
    matches = [s for s in items if s[3] == kind]
    require(len(matches) == 1, f"expected one section type {kind:#x}")
    return matches[0]


def verify(data):
    require(len(data) == CONFIG["uefi_fd"]["size"], "FD size")
    branch, = unpack_from("<I", data)
    require(branch >> 26 == 5 and 0 < ((branch & 0x3ffffff) << 2) < len(data), "reset vector")
    sec = (3, "9AFFB503-E643-4141-8B90-17E8588B1D35")
    fv = (11, "379E03B3-64B4-4FD3-BAC7-14DA4AEDA0C9")
    outer = volume(data, {sec, fv})
    te = section(outer[sec], 0x12)[4:]
    require(te[:4] == b"VZ\x64\xaa", "SEC architecture")
    guided = section(outer[fv], 2)
    require(guid(guided[4:]) == "EE4E5898-3914-4259-9D6E-DC7BD79403CF", "LZMA GUID")
    start, = unpack_from("<H", guided, 20)
    expanded = lzma.decompress(guided[start:], format=lzma.FORMAT_ALONE)
    nested = section(records(expanded, 0, 4, 4), 0x17)[4:]
    verify_inner(nested)
    print(f"AArch64 SEC + DXE Core + CPU/GIC/Timer + UniXNURamDiskDxe + DiskIo + English + FAT + DarwinBoot + UniXNU + UniXNUDxe + MadridDxe, {len(data)} bytes, SHA256 {hashlib.sha256(data).hexdigest()}")
    return nested


def verify_inner(nested):
    order = (2, "FC510EE7-FFDC-11D4-BD41-0080C73C8881")
    storage = ["B8D9777E-D72A-451F-9BDB-BAFB52A68415",
               "953FF472-9B9E-4058-84CF-227DAF89DC82",
               "49EA041E-6752-42CA-B0B1-7344FE2546B7",
               "1B64AF87-8415-4B57-9B16-680D70913B9F", "CD3BAFB6-50FB-4FE8-8E4E-AB74D2C1A600",
               "6B38F7B4-AD98-40E9-9093-ACA2B5A253C4",
               "961578FE-B6B7-44C3-AF35-6BC705CD2B1F"]
    inner = volume(nested, {
        order, *((7, name) for name in storage),
        (7, "29B950CF-586D-49EA-9D71-F88645CCDAF6"),
        (9, "9B665204-A133-47A2-9396-9E2B370A4E25"),
        (5, "D6A2CB7F-6A18-4E2F-B43B-9920A733700A"),
        (7, "75CA63AD-FBAE-4A06-92A0-F937C671251D"),
        (7, "D7C2F20F-1718-4492-85AF-92AF92FBB243")})
    require(section(inner.pop(order), 0x19)[4:] == b"".join(UUID(x).bytes_le for x in storage),
            "APRIORI order")
    for items in inner.values():
        image = section(items, 0x10)[4:]
        pe, = unpack_from("<I", image, 60)
        require(image[:2] == b"MZ" and image[pe:pe+6] == b"PE\0\0\x64\xaa", "DXE architecture")


if __name__ == "__main__":
    fd = ROOT / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd"
    verify(fd.read_bytes())
