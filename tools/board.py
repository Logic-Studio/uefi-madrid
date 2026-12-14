"""Translate the reviewed Madrid DTB into a private SEC -> DXE handoff."""
import json
from pathlib import Path
import subprocess
import sys
import tomllib
import zlib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "Resources/Configs/madrid.toml").read_text())
HEADER = ROOT / "Platforms/Xiaomi/madridPkg/Library/PlatformPeiLib/MadridData.h"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_repo(path, revision):
    actual = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
    require(actual == revision, f"expected {revision} for {path}")
    subprocess.run(["git", "-C", path, "diff", "--quiet", "HEAD", "--", "dts", "tools", "evidence"], check=True)


def validate_banks(banks):
    require(len(banks) == 20, "System RAM count")
    previous = 0
    for start, end in banks:
        require(previous <= start < end <= 2**64 and not (start | end) & 4095,
                "unordered, overlapping or unaligned RAM")
        require(end <= 0x40000000 or start >= 0x50000000, "virt RAM collision")
        previous = end


def generate(board, soc):
    checked_repo(board, "42203074cf8c635c983570377d4f472b1817f655")
    checked_repo(soc, "5176230be635d8ea5c54af475d7ab642c3f2717e")
    sys.path.insert(0, str(board / "tools"))
    import runtime
    from inventory import cells, memory, nodes, strings

    require(CONFIG["validation"] == dict(machine="virt", cpu="cortex-a72", ram_mib=256,
                                          device_boot=False), "only the lab profile is defined")
    require(CONFIG["uefi_fd"] == dict(base=0x41000000, size=0x200000), "unexpected FD layout")
    dtb = ROOT / "Build/madrid.dtb"
    dtb.parent.mkdir(exist_ok=True)
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-i", soc / "dts", "-i", board / "dts",
                    "-o", dtb, board / "dts/madrid.dts"], check=True)
    blob = dtb.read_bytes()
    require(len(blob) <= 0x10000, "DTB exceeds lab slot")
    tree = nodes(blob)
    root = tree["/"]
    require(strings(root["compatible"]) == ["xiaomi,madrid", "qcom,sm8975"] and
            cells(root["qcom,board-id"]) == [0x10008, 0] and
            cells(root["xiaomi,miboard-id"]) == [1, 0], "wrong board")
    require(tree["/psci"]["method"] == b"smc\0", "PSCI")
    cpus = sorted((cells(p["reg"]), p["status"], p["enable-method"])
                  for p in tree.values() if p.get("device_type") == b"cpu\0")
    require(cpus == [([0, i << 8], b"disabled\0" if i else b"okay\0", b"psci\0")
                     for i in range(8)], "unexpected CPU topology")
    timer, = cells(tree["/timer"]["clock-frequency"])
    require(timer == 19200000 and cells(tree["/cpus"]["timebase-frequency"]) == [timer], "timer")
    gic_path = "/soc/interrupt-controller@17000000"
    gic = tree[gic_path]
    require(gic["compatible"] == b"arm,gic-v3\0" and cells(gic["#interrupt-cells"]) == [3]
            and cells(gic["reg"]) == [0, 0x17000000, 0, 0x10000, 0, 0x17080000, 0, 0x200000],
            "GIC layout")
    for path, props in tree.items():
        if path.startswith("/soc/") and path.count("/") == 2 and path != gic_path:
            require(props.get("status") == b"disabled\0", path)
    require("/soc/ufshc@1d84000" in tree and "/soc/iommu@2e00000" in tree, "missing UFS/SMMU")
    panels = [tree["/display-" + name] for name in ("primary", "secondary")]
    dims = [cells(p["xiaomi,panel-size"]) for p in panels]
    require(dims == [[1208, 2624], [596, 976]] and
            all(p["status"] == b"disabled\0" for p in panels), "panel mismatch")
    mem = memory(tree)
    evidence = json.loads((board / "evidence/memory-map.json").read_text())
    evidence["fixed"] = {k.split("@")[0] + "@" + v["start"][2:]: v
                         for k, v in evidence["fixed"].items()}
    require(not mem["other"] and evidence["other"] == ["fastrpc_far_region"], "untyped region")
    mem["other"] = evidence["other"]  # documented in the DTS, no encodable range
    require(evidence["usable_ram"] is None, "review new DRAM evidence")
    evidence["memory_reg_pairs"] = {}  # OTA placeholders are excluded from the board DTB
    require(mem == evidence and not mem["memory_reg_pairs"] and not mem["overlaps"],
            "Madrid reservation mismatch or unexpected DRAM")
    spans = sorted((int(v["start"], 16), int(v["end_exclusive"], 16))
                   for v in mem["fixed"].values())
    require((len(spans), len(mem["dynamic"]), len(mem["other"])) == (64, 12, 1), "reservation count")
    live = runtime.evidence("runtime")
    report = runtime.verify(live)
    require(len(report["inferred_only"]) == 12 and live["usable_ram"] is None, "allocation policy")
    banks = runtime.spans(live["system_ram"])
    validate_banks(banks)
    cpu = live["cpu"]
    require(cpu["midr"] == ["0x512f0031"] * 3 + ["0x511f0031"] * 3 + ["0x510f0031"] * 2
            and cpu["timer_dt_hz"] == timer, "Art v2 CPU")
    panels = live["displays"]
    strides = [panels[k]["stride_pixels"] for k in ("DSI-1", "DSI-2")]
    require(strides == [1216, 640], "unexpected AB24 pitch")
    rows = ["// Generated from UniXNU-madrid. Ranges are exclusions, never RAM grants.",
            f"#define MADRID_FDT_SIZE {len(blob)}",
            f"#define MADRID_FDT_CRC {zlib.crc32(blob):#x}U",
            "STATIC ART_BOARD_INFO mMadrid = {",
            f"  ART_BOARD_VERSION, {timer}, {cells(gic['reg'])[1]:#x}, {cells(gic['reg'])[5]:#x},",
            "  { " + ", ".join(hex(reg[1]) for reg, _, _ in cpus) + " },",
            f"  {dims[0][0]}, {dims[0][1]}, {dims[1][0]}, {dims[1][1]},",
            f"  {len(mem['dynamic']) + len(mem['other'])},", "  {"]
    rows += [f"    {{ {start:#x}ULL, {end:#x}ULL }}," for start, end in spans]
    rows += ["  },", "  {"]
    rows += [f"    {{ {start:#x}ULL, {end:#x}ULL }}," for start, end in banks]
    rows += ["  },", f"  {live['identity']['soc_id']}, {live['identity']['chipid']},",
             f"  {strides[0]}, {strides[1]},", "  {"]
    rows += ["    " + ", ".join(cpu["midr"])]
    HEADER.write_text("\n".join(rows + ["  }", "};", ""]), encoding="ascii")
    print("SM8975 / Madrid: CPU0 only, GICv3, 19.2 MHz, 64 fixed + 13 unresolved reservations")


if __name__ == "__main__":
    generate(*[Path(p).resolve() for p in sys.argv[1:]])
