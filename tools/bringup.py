"""Review archived Madrid observations offline. No device access."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

from board import CONFIG, ROOT, checked_repo, require
from stock import SUMMARY, exclusions

SAMPLE = ROOT / "Probe/hardware.json"
PIN = "4de0da5e23023f7fdcd9895ba5ba914cedbe6047"


def uart(tree):
    path = tree["/chosen"]["stdout-path"].rstrip(b"\0").decode("ascii")
    require(path == "/soc/geniqup@ac0000/serial@a9c000:115200n8", "stdout path changed")
    port = tree[path.split(":")[0]]
    require(port["compatible"] == b"qcom,geni-debug-uart\0" and port["status"] == b"okay\0",
            "GENI node changed")
    start, length = struct.unpack(">QQ", port["reg"])
    require((start, length) == (0xa9c000, 0x4000), "UART range")
    return dict(stdout_path=path, reg=[hex(start), hex(start+length)])


def named_regions(text, specs):
    # Only retain an explicitly named OF interval with matching size and alignment.
    found = {}
    for lo, hi, name in re.findall(
            r"OF: reserved mem:\s+(0x[\da-fA-F]+)\.\.(0x[\da-fA-F]+).*?\b([a-z0-9_,]+)\s*$",
            text, re.M):
        if name not in specs:
            continue
        a, b = int(lo, 16), int(hi, 16) + 1
        item = specs[name]
        require(0 < a < b <= 2**64 and b-a == int(item["size"][0], 16) and
                a % int(item.get("alignment", ["0x1000"])[0], 16) == 0, "region geometry")
        pair = [hex(a), hex(b)]
        require(found.setdefault(name, pair) == pair, "contradictory region records")
    return found


def review(sample, live, memory):
    import runtime
    require(CONFIG["validation"]["device_boot"] is False, "simulation setting")
    require(sample["build"] == live["identity"]["build"] and
            sample["soc_id"] == live["identity"]["soc_id"] == 707 and
            sample["chip_family"] == "0xaa", "unexpected target")
    require(sample["android_console"] == "ttynull" and sample["uart"] == {
        "stdout_path": "/soc/geniqup@ac0000/serial@a9c000:115200n8",
        "reg": ["0xa9c000", "0xaa0000"]}, "console changed")
    require(sample["fdt_bytes"] == live["handoff"]["fdt_bytes"], "FDT length changed")
    reserved = runtime.spans(live["reserved"])
    a, b = [int(v, 16) for v in sample["initrd"]]
    end = (b+4095) & ~4095
    require(a % 4096 == 0 and a < b and (a, end) in reserved and
            end == int(json.loads(SUMMARY.read_text())["stock_only"]["Kernel"][1], 16),
            "initrd outside observed reservation")
    # These intervals are exclusions only. No complement is interpreted as free RAM.
    denied = set(exclusions(memory, live) + reserved)
    denied.update((int(v["start"], 16), int(v["end_exclusive"], 16))
                  for v in memory["fixed"].values())
    denied.add((0xa9c000, 0xaa0000))
    require(sample["named_observations"] == {}, "review new named regions before adoption")
    return dict(device_boot=False, initrd_page_end=hex(end),
                end_delta_bytes=b-int(live["handoff"]["initrd"][1], 16),
                exclusions=[[hex(x), hex(y)] for x, y in sorted(denied)],
                unresolved=sorted(memory["dynamic"]) + memory["other"],
                firmware_grants=[], uart_output_verified=False,
                missing=["entry registers and EL", "EFI memory ownership", "startup scanout",
                         "OEM return and next boot"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--ota", type=Path)
    args = parser.parse_args()
    checked_repo(args.board, PIN)
    sys.path.insert(0, str(args.board.resolve() / "tools"))
    import runtime
    from inventory import nodes
    live, memory = runtime.evidence("runtime"), runtime.evidence("memory-map")
    runtime.verify(live)
    sample = json.loads(SAMPLE.read_text())
    report = review(sample, live, memory)
    if args.ota:
        for version in ("31", "36"):
            for i in range(4):
                dtb = args.ota / version / f"merged-{i}.dtb"
                require(uart(nodes(dtb.read_bytes())) == sample["uart"], "OTA UART mismatch")
        print("8 merged OTA UART descriptions match")
    path = ROOT / "Build/bringup.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="ascii")
    print("Madrid offline: device boot blocked,", len(report["exclusions"]),
          "exclusions, no physical allocations")
