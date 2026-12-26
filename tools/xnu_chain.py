"Observe one Madrid Mu -> UniXNU -> DarwinBoot -> XNU cold boot on QEMU."
import argparse
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time

from xnu_volume import command, fd, prepare, require, sha, verify


def revision(repo, ref):
    return subprocess.check_output(["git", "-C", repo, "rev-parse", ref], text=True).strip()


def stage(a, s):
    version = json.loads((a.bundle / "versions.json").read_bytes())
    require(version["unixnu"] == revision(a.upstream, "HEAD") and
            version["darwinboot"] == revision(a.upstream, "HEAD:drivers/DarwinBoot"),
            "firmware and source revision mismatch")
    for name in (fd.name, "madrid-xnu.dtb"):
        require(sha(a.bundle / name) == version["sha256"][name], "firmware digest mismatch")
    verify((a.bundle / fd.name).read_bytes())
    source = json.loads((a.run / "report.json").read_bytes())
    require(source.get("qemu_stage5") and source["cpus"] == 8, "expected a validated 8-core run")
    s.validate_runtime(source)
    require(source.get("timer_17") and source["prelink"]["page_size"] == 16384 and
            source["upstream"] == version["unixnu"], "expected the same tested UniXNU version")
    payload = Path("EFI/UniXNU/Payloads")
    files = ["kernel.macho", "kernel.macho.adt", "kernel.macho.trustcache"]
    dest = a.out / "stage"
    (dest / payload).mkdir(parents=True)
    for name in files:
        path = payload / name
        data = a.run / "esp" / path
        require(data.is_file() and sha(data) == source["esp"][path.as_posix()], "XNU payload mismatch")
        (dest / path).write_bytes(data.read_bytes())
        require(sha(dest / path) == source["esp"][path.as_posix()], "copied payload mismatch")
    s.check_qemu_vmm(s.unpack_adt((dest / payload / files[1]).read_bytes()))
    # Both EFI modules reside in the firmware volume. Do not load a second driver.
    conf = dest / "EFI/UniXNU/unixnu.toml"
    conf.write_text(f'''version = 1
[boot]
timeout = 2
default = "madrid"
[ui]
title = "UniXNU  /  Madrid"
console = "graphics"
layout = "portrait"
[kits]
autoload = false
[[entry]]
id = "madrid"
title = "Madrid - XNU 12377 (QEMU)"
type = "xnu"
path = "Payloads/kernel.macho"
args = "{s.BOOT_ARGS}"
''', encoding="ascii", newline="\n")
    volume, record = prepare(a.upstream, dest, a.out)
    info = dict(firmware=version, source_build=source["build"], source_upstream=source["upstream"],
                prelink_reports=source["prelink"]["stubbed"],
                volume=sha(volume), stage={p.relative_to(dest).as_posix(): sha(p)
                for p in dest.rglob("*") if p.is_file()}, events=[])
    return info, command(a.bundle, volume, record, a.out), dest / payload / files[0]


def handoff(args, x0, pstate, size, boot_args):
    require(len(args) == 0x480 and pstate & 15 in (4, 5), "EL1 boot args")
    rev, ver, va, pa, owned = struct.unpack_from("<HH4xQQQ", args)
    require((rev, ver, owned) == (2, 2, 512 << 20) and 0x42000000 <= pa <= 0x72000000 - owned
            and va <= x0 <= va + owned - len(args), "XNU window")
    frame, display, row, width, height, depth = struct.unpack_from("<6Q", args, 40)
    require((display, row, width, height, depth) == (1, 4864, 1208, 2624, 32)
            and 0x42000000 <= frame <= 0x72000000 - height * row
            and (frame + height * row <= pa or frame >= pa + owned), "Madrid RAM GOP")
    tree, length = struct.unpack_from("<QI", args, 96)
    require(0 < length == size and va <= tree <= va + owned - length and
            (tree + length <= x0 or tree >= x0 + len(args)) and
            args[108:].split(b"\0", 1)[0] == boot_args.encode(), "ADT and command")
    return dict(level=1, window=owned, physical_base=hex(pa), virtual_base=hex(va),
                adt_bytes=length, args_pa=hex(pa + x0 - va), framebuffer=hex(frame), row_bytes=row,
                width=width, height=height, depth=depth)


def transcript(data, state, boot_args):
    pos = 0
    for marker in (b"MADRID:SEC", b"MADRID:DXE", b"MADRID:SM8975 HOB OK",
                   b"MADRID:GOP 1208x2624 stride=1216", b"MADRID:GOP 596x976 stride=640",
                   b"MADRID:ISOLATED", b"MADRID:05 UniXNURamDiskDxe 458752x512 READONLY OK",
                   b"MADRID:06 DiskIo FAT32 unixnu.toml OK", b"UNIXNU: config: 1 entries, 0 drivers,",
                   b"UNIXNU: ui: graphics 1208x2624", b"UNIXNU: menu: shown 1 entries",
                   b"UNIXNU: menu: timeout, booting default 0", b"UNIXNU: boot: entry 'madrid'",
                   b"UNIXNU: xnu: handing off 0 staged kext(s) to loader",
                   b"DARWINBOOT: ARM64 va=", b"DARWINBOOT: video base=",
                   b"DARWINBOOT: command line: " + boot_args.encode("ascii"),
                   b"DARWINBOOT: inputs validated; exiting boot services"):
        index = data.find(marker, pos)
        require(index >= 0, f"missing or unordered {marker}")
        pos = index + len(marker)
    require(not re.search(rb"MADRID:E[0-9]{2}|MADRID:HALT", data) and data.count(b"MADRID:SEC\n") == 1,
            "restarted or failed firmware")
    placement = re.findall(rb"DARWINBOOT: ARM64 va=(0x\w+) pa=(0x\w+) args=(0x\w+) entry=(0x\w+) owned=(0x\w+)", data)
    video = re.findall(rb"DARWINBOOT: video base=(0x\w+) display=1 row=4864 width=1208 height=2624 depth=32", data)
    require(len(placement) == len(video) == 1, "ambiguous handoff")
    va, pa, args, entry, owned = (int(field, 16) for field in placement[0])
    require((hex(va), hex(pa), hex(args), owned, hex(int(video[0], 16))) ==
            (state["virtual_base"], state["physical_base"], state["args_pa"],
             state["window"], state["framebuffer"]) and pa <= entry < pa + owned,
            "serial and arm_init disagree")
    return hex(entry)


def memory_reader(request):
    def read(addr, count):
        require(0xfffffff000000000 <= addr <= (1 << 64) - count and 0 < count <= 2048, "guest read bounds")
        data = request(f"m{addr:x},{count:x}")
        require(len(data) == count * 2 and not data.startswith("E"), "incomplete memory read")
        return bytes.fromhex(data)
    return read


def platform_counters(read, names, s):
    memory = {f"{names[key]:x}:{size:x}": read(names[key], size).hex() for key, size in s.COUNTERS.items()}
    return s.counters({"memory": memory}, names)


def resume(request, info, image, s, before_root):
    """A pre-root observer returns at the real root lookup or a fatal stop.

    The normal chain still owns all its stops and reads the PC independently.
    In particular we must not continue past IOFindBSDRoot a second time.
    """
    if before_root is None:
        return request("c")
    require("handoff" in info and "providers" in info, "pre-root observer before registration")
    status = before_root(request, info, image, s)
    require(isinstance(status, str) and status.startswith("T05"), "pre-root observer lost the VM stop")
    return status


def observe(request, info, image, s, *, before_root=None):
    names = s.symbols(image)
    watched = {names[key]: key for key in ("arm_init", *s.PROVIDERS, "trust_cache_runtime_init",
               "IOFindBSDRoot", "panic", "unixnu_fileset_unmapped")}
    for address in watched:
        require(request(f"Z1,{address:x},4") == "OK", "failed QEMU execution breakpoint")

    read = memory_reader(request)
    records = []
    early = None
    for _ in range(len(watched)):
        status = resume(request, info, image, s, early)
        require(status[:1] in ("T", "S"), "unexpected guest stop")
        regs = bytes.fromhex(request("g"))
        values = struct.unpack_from("<33Q", regs)
        pc = values[32]
        require(pc in watched, "unexpected execution address")
        reason = watched.pop(pc)
        if early is not None:
            require(reason in ("IOFindBSDRoot", "panic", "unixnu_fileset_unmapped"), "unexpected pre-root return")
            early = None
        info["events"].append(dict(name=reason, pc=hex(pc)))
        if reason in ("panic", "unixnu_fileset_unmapped"):
            info["stop"] = dict(pc=hex(pc), lr=hex(values[30]), x0=hex(values[0]))
            raise ValueError("guest stop at " + reason)
        records.append(dict(pc=hex(pc), x0=hex(values[0])))
        if reason == "arm_init":
            info["handoff"] = handoff(read(values[0], 0x480), values[0],
                                      struct.unpack_from("<I", regs, 264)[0],
                                      image.with_suffix(".macho.adt").stat().st_size, s.BOOT_ARGS)
        if reason == "trust_cache_runtime_init":
            report = dict(trace_events=records, memory={f"{names[key]:x}:8": read(names[key], 8).hex()
                          for key in s.PROVIDERS.values()})
            info["providers"] = s.registrations(report, names)
            early = before_root
        if reason == "IOFindBSDRoot":
            require("handoff" in info and "providers" in info, "missing earlier stops")
            magic, size, used, _, ptr = struct.unpack("<IIIIQ", read(names["msgbuf"], 24))
            require(magic == 0x63061 and 0 < used < size and used <= 32768, "invalid console")
            log = b"".join(read(ptr + i, min(2048, used - i)) for i in range(0, used, 2048))
            info["console"] = s.kernel_log(log.decode("utf8", "replace"))
            state = platform_counters(read, names, s)
            info["platform"] = {k: v for k, v in state.items() if k.startswith("armdt_")}
            require(state["armdt_platform_configured"] == state["armdt_platform_nvram_proxy"] == 1 and
                    state["armdt_platform_cpu_count"] == 8 and state["armdt_platform_bus_count"] and
                    state["armdt_platform_defaults_count"] and state["armdt_platform_device_count"],
                    "incomplete ArmDT platform")
            require(request(f"z1,{pc:x},4") == "OK", "cannot resume after root lookup")
            return log
        require(request(f"z1,{pc:x},4") == "OK", "cannot remove observer")
    raise ValueError("no root lookup")


def timer(request, info, image, s):
    """SMP becomes active after IOFindBSDRoot. Keep panic and unmapped stops armed."""
    names = s.symbols(image)
    addr = names["rtclock_intr"]
    for hit in range(1, 18):
        require(request(f"Z1,{addr:x},4") == "OK", "cannot observe timer")
        require(request("c").startswith(("T", "S")), "guest terminated")
        regs = struct.unpack_from("<33Q", bytes.fromhex(request("g")))
        if regs[32] != addr:
            info["stop"] = dict(pc=hex(regs[32]), lr=hex(regs[30]), x0=hex(regs[0]))
            raise ValueError("unexpected stop before 17th timer")
        info["timer_hits"] = hit
        require(request(f"z1,{addr:x},4") == "OK", "cannot remove timer stop")
        if hit < 17:
            require(request("s").startswith(("T", "S")), "cannot step timer")
    state = platform_counters(memory_reader(request), names, s)
    info["timer"] = state
    s.validate_platform(state, 8)
    require(state["armcpu_timer_interrupts"] >= 17 and state["armcpu_irq_id"] == 27 and
            state["sched_tick"] > 1 and all(state["armcpu_core_sgi"]), "no timer or self-IPI")


def run(a, s, info, cmd, image, after_root, *, before_root=None):
    from gdb_packets import Packets
    info["qemu"] = subprocess.check_output([cmd[0], "--version"], text=True).splitlines()[0]
    info["root_lookup_verified"] = False
    uart = a.out / "uart.log"
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    cmd = [*cmd, "-gdb", f"tcp:127.0.0.1:{port}", "-S"]
    try:
        with uart.open("wb") as output, (a.out / "qemu.log").open("wb") as errors:
            vm = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=output, stderr=errors)
            try:
                deadline = time.monotonic() + 10
                while vm.poll() is None and time.monotonic() < deadline:
                    try:
                        connection = socket.create_connection(("127.0.0.1", port), timeout=90)
                        break
                    except ConnectionRefusedError:
                        time.sleep(0.05)
                else:
                    raise RuntimeError("QEMU debugger unavailable")
                with connection:
                    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    request = Packets(connection).request
                    log = observe(request, info, image, s, before_root=before_root)
                    (a.out / "console.log").write_bytes(log)
                    after_root(request, info, image, s)
            finally:
                if vm.poll() is None:
                    vm.kill()
                vm.wait()
        data = uart.read_bytes()
        info["entry_pa"] = transcript(data, info["handoff"], s.BOOT_ARGS)
        require(info["volume"] == sha(a.out / "xnu.fat"), "changed RAM disk source")
        info.update(root_lookup_verified=True, uart=sha(uart), kernel_log=sha(a.out / "console.log"))
        print("Mu / UniXNU / DarwinBoot / XNU reached IOFindBSDRoot", flush=True)
    finally:
        (a.out / "chain.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle", "upstream", "madrid", "run", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    sys.path.extend(str(path.resolve()) for path in (args.madrid / "tools", args.upstream / "scripts",
                    args.upstream / "scripts/qemu-entry", args.upstream / "kits/XnuPrelink"))
    import stage5
    run(args, stage5, *stage(args, stage5), timer)
