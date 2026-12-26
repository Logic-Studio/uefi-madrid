"""Offline only. Parse hash-pinned stock containers, never execute their code."""
import hashlib
import json
import lzma
from pathlib import Path
import struct
import sys

from board import ROOT, checked_repo, require
from verify import records, guid, section

SUMMARY = ROOT / "Resources/Configs/stock.json"


def elf(blob):
    require(blob[:4] == b"\x7fELF" and blob[4] in (1, 2) and blob[5] == 1, "ELF")
    wide = blob[4] == 2
    entry, table = struct.unpack_from("<QQ" if wide else "<II", blob, 24)
    step, count = struct.unpack_from("<HH", blob, 54 if wide else 42)
    require(step == (56 if wide else 32) and table + count * step <= len(blob), "phdr")
    loads = []
    for i in range(count):
        pos = table + i * step
        if wide:
            kind, _, off, _, pa, size, mem, _ = struct.unpack_from("<II6Q", blob, pos)
        else:
            kind, off, _, pa, size, mem, _, _ = struct.unpack_from("<8I", blob, pos)
        if kind == 1:
            require(size <= mem and off + size <= len(blob) and pa + mem <= 2**64, "segment")
            loads.append((pa, pa + mem, off, size))
    require(any(a <= entry < b for a, b, _, _ in loads), "entry outside load")
    return entry, loads


def files(fv):
    size, = struct.unpack_from("<Q", fv, 32)
    header, = struct.unpack_from("<H", fv, 48)
    require(fv[40:44] == b"_FVH" and header == 72 and header <= size <= len(fv), "FV")
    require(sum(struct.unpack_from("<36H", fv)) % 65536 == 0, "FV checksum")
    return (f for f in records(fv[:size], header, 24, 8) if f[18] != 240)


def architecture(blob, part):
    _, loads = elf(blob)
    _, _, off, size = loads[0]
    contents = list(files(blob[off:off+size]))
    if part == "uefi":
        sec = next(f for f in contents if f[18] == 3)
        require(section(records(sec, 24, 4, 4), 18)[4:8] == b"VZ\x64\xaa", "SEC")
        return "SEC AArch64 TE"
    guided = section(records(next(f for f in contents if f[18] == 11), 24, 4, 4), 2)
    require(guid(guided[4:]) == "EE4E5898-3914-4259-9D6E-DC7BD79403CF", "guided FV")
    start, = struct.unpack_from("<H", guided, 20)
    raw = lzma.decompress(guided[start:], format=lzma.FORMAT_ALONE)
    fv = section(records(raw, 0, 4, 4), 23)[4:]
    app = next(f for f in files(fv) if f[18] == 9)
    items = list(records(app, 24, 4, 4))
    require(section(items, 21)[4:].decode("utf-16le") == "LinuxLoader\0", "ABL UI")
    pe = section(items, 16)[4:]
    addr, = struct.unpack_from("<I", pe, 60)
    require(pe[:2] == b"MZ" and pe[addr:addr+6] == b"PE\0\0\x64\xaa" and
            struct.unpack_from("<H", pe, addr+92)[0] == 10, "EFI application")
    return "LinuxLoader AArch64 EFI application"


def collect(root, firmware):
    from inventory import nodes
    from trees import embedded
    result = {"builds": {}}
    for version in ("31", "36"):
        builds = result["builds"][version] = {}
        for name in ("xbl", "xbl_config", "uefi", "android_esp", "uefi_dtb"):
            data = (root / version / (name + ".img")).read_bytes()
            ref = firmware[version]["partitions"][name]
            require(len(data) == ref["bytes"] and hashlib.sha256(data).hexdigest() ==
                    ref["sha256"], "unreviewed " + name)
            entry, segments = elf(data)
            item = builds[name] = dict(entry=hex(entry), loads=[
                [hex(a), hex(b)] for a, b, _, _ in segments])
            if name in ("uefi", "android_esp"):
                item["payload"] = architecture(data, name)
        trees = [nodes(dt) for dt in embedded(data)]
        require(len(trees) == 12, "review overlays")
        variants = {}
        for index, tree in enumerate(trees[1:], 1):
            for path, node in tree.items():
                if "/memorymap/" in path and "mem-label" in node:
                    label = node["mem-label"].rstrip(b"\0").decode()
                    a, size = struct.unpack(">QQ", node["reg"])
                    pair = [hex(a), hex(a + size)]
                    group = variants.setdefault(str(index), {})
                    require(group.setdefault(label, pair) == pair, "conflicting fragments")
        require(result.setdefault("variants", variants) == variants, "overlays differ")
        for index in variants:
            tree = trees[int(index)]
            chip, revision = struct.unpack(">II", tree["/board-id"]["chip-info"])
            info = dict(compatible=tree["/"]["compatible"].split(b"\0")[0].decode(),
                        chip_info=[hex(chip), hex(revision)])
            require(result.setdefault("variant_info", {}).setdefault(index, info) == info,
                    "different overlay identity")
        base = trees[0]
        require(base["/soc/pil/pil_images/ABL_CFG"]["FwName"] == b"ABL\0", "ABL")
        regions = {}
        for path, node in base.items():
            if path.startswith("/soc/memorymap/"):
                label = node["mem-label"].rstrip(b"\0").decode()
                a, size = struct.unpack(">QQ", node["reg"])
                require(label not in regions and size and a + size <= 2**64, "memorymap")
                regions[label] = [hex(a), hex(a + size)]
        require(result.setdefault("stock_only", regions) == regions, "stock maps differ")
    return result


def validate(report, memory, live):
    ranges = {name: tuple(int(x, 16) for x in pair)
              for name, pair in report["stock_only"].items()}
    spans = sorted(ranges.values())
    require(len(spans) == 29 and all(0 < a < b <= 2**64 and not (a | b) % 4096
                                    for a, b in spans), "stock bounds")
    require(all(b <= c for (_, b), (c, _) in zip(spans, spans[1:])), "overlap")
    require(set(report["variants"]) == {"5", "9"}, "variants")
    for group in report["variants"].values():
        extra = [(int(a, 16), int(b, 16)) for a, b in group.values()]
        require({"DXE_Heap", "DXE_Heap2"} <= group.keys() and
                all(0 < a < b <= 2**64 and not (a | b) % 4096 for a, b in extra), "heap")
        layout = sorted(spans + extra)
        require(all(b <= c for (_, b), (c, _) in zip(layout, layout[1:])), "overlay overlap")
    for version in ("31", "36"):
        for name, label in (("uefi", "UEFI_FD"), ("uefi_dtb", "UEFI_DTB")):
            item = report["builds"][version][name]
            a, b = ranges[label]
            (lo, hi), = item["loads"]
            require(a == int(item["entry"], 16) == int(lo, 16) < int(hi, 16) <= b, name)
    splash = memory["fixed"]["splash_region"]
    require(ranges["Display_Reserved"] == (int(splash["start"], 16),
                                           int(splash["end_exclusive"], 16)), "display")
    lo, hi = map(lambda value: int(value, 16), live["handoff"]["initrd"])
    a, b = ranges["Kernel"]
    require(a <= lo < hi and (hi + 4095) & ~4095 == b == ranges["XBL_Ramdump"][0],
            "initrd vs Kernel")
    return ranges


def compare_sample(report, live):
    # Compare only. No claim that the OEM loader used a particular overlay.
    sample = json.loads((ROOT / "Probe/sample.json").read_text())
    require(sample["soc_id"] == live["identity"]["soc_id"] == 707 and
            sample["build"] == live["identity"]["build"], "sample identity")
    family = int(sample["chip_family"], 16)
    matches = [key for key, info in report["variant_info"].items()
               if int(info["chip_info"][0], 16) >> 16 == family]
    require(matches == ["5"] and family == 0xaa, "family comparison")
    banks = [(int(a, 16), int(b, 16)) for a, b in live["system_ram"]]
    for name in ("HLOS1", "DXE_Heap", "DXE_Heap2"):
        start, end = [int(v, 16) for v in report["variants"]["5"][name]]
        require(any(a <= start < end <= b for a, b in banks), "bank coverage")
    a, b = [int(x, 16) for x in report["stock_only"]["UEFI_Log"]]
    lo, hi = [int(x, 16) for x in sample["log_no_map"]]
    require(lo == a and hi - lo == 65536 and b - a == 262144, "log sizes")
    require(all(live["displays"]["DSI-1"][k] == v for k, v in sample["primary"].items()),
            "primary mismatch")
    print("Family 0xaa consistent with overlay 5. Selection unknown. Both layouts excluded.")


def exclusions(memory, live):
    report = json.loads(SUMMARY.read_text())
    blocked = set(validate(report, memory, live).values())
    for variant in report["variants"].values():
        blocked.update((int(a, 16), int(b, 16)) for a, b in variant.values())
    for build in report["builds"].values():
        for item in build.values():
            for a, b in item["loads"]:
                lo, hi = int(a, 16), int(b, 16)
                require(0 < lo < hi <= 2**64, "stock segment")
                blocked.add((lo & ~4095, (hi + 4095) & ~4095))
    return sorted(blocked)


if __name__ == "__main__":
    board = Path(sys.argv[1]).resolve()
    checked_repo(board, "898756e8993efc07354a733cda0950b8d8d06366")
    sys.path.insert(0, str(board / "tools"))

    def evidence(name):
        return json.loads((board / "evidence" / (name + ".json")).read_text())

    summary = json.loads(SUMMARY.read_text()) if SUMMARY.exists() else None
    if len(sys.argv) == 3:
        actual = collect(Path(sys.argv[2]), evidence("firmware"))
        validate(actual, evidence("memory-map"), evidence("runtime"))
        if summary is None:
            SUMMARY.write_text(json.dumps(actual, indent=2) + "\n", newline="\n")
            sys.exit()
        require(summary == actual, "stock summary mismatch")
    validate(summary, evidence("memory-map"), evidence("runtime"))
    compare_sample(summary, evidence("runtime"))
    print("29 stock regions checked. No allocation or device boot authorized.")
