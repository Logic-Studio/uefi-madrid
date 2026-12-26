"""Package a read-only FAT32 payload for the Madrid QEMU FD only."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

from board import CONFIG, ROOT, require
from emulate import fd, loader
from verify import verify


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(upstream, stage, output):
    """Keep mtools, the FAT layout and directory traversal in the upstream builder."""
    sys.path.insert(0, str(upstream.resolve() / "scripts"))
    from unixnu.payload import write_volume

    require(stage.is_dir() and output.is_dir(), "stage and output directories required")
    require(not any(p.is_symlink() for p in stage.rglob("*")), "no links in the payload")
    volume = output / "xnu.fat"
    require(not volume.exists(), "use a new output directory")
    _, size = CONFIG["virt_regions"]["XnuInitrd"]
    write_volume(stage.resolve(), volume.resolve(), "MADRID", size >> 20)
    with volume.open("rb") as stream:
        boot = stream.read(512)
        require(boot[82:90] == b"FAT32   " and boot[510:] == b"\x55\xaa"
                and boot[11:13] == b"\0\x02" and int.from_bytes(boot[32:36], "little") == size // 512
                and volume.stat().st_size == size, "FAT32 geometry")
        stream.seek(0)
        crc = 0
        while chunk := stream.read(1024 * 1024):
            crc = zlib.crc32(chunk, crc)
    # mtools can allocate clusters near either end. Check actual contents,
    # independent of filename case or the contents of unallocated sectors.
    def contents(folder):
        return sorted((f.relative_to(folder).as_posix().casefold(), sha(f))
                      for f in folder.rglob("*") if f.is_file())

    with tempfile.TemporaryDirectory(dir=output) as tmp:
        # A drive letter in mcopy's destination is a DOS drive selector on Windows.
        subprocess.run(["mcopy", "-s", "-i", volume.resolve(), "::/EFI", "."], cwd=tmp, check=True)
        require(contents(stage) == contents(Path(tmp)), "FAT32 readback mismatch")
    record = output / "transport.bin"
    record.write_bytes(struct.pack("<4sII", b"MXNU", size, crc))
    return volume, record


def command(bundle, volume, record, output):
    """Use QEMU generic loaders with no storage controller or persistent variables."""
    profile = CONFIG["validation"]
    require(not profile["device_boot"] and profile["machine"] == "virt", "simulation only")
    regions = CONFIG["virt_regions"]
    boot = output / "entry.bin"
    boot.write_bytes(loader(regions["Madrid_Fdt"][0]))
    args = ["qemu-system-aarch64", "-machine", "virt,virtualization=off,secure=off,gic-version=3",
            "-accel", "tcg", "-cpu", profile["cpu"], "-m", f"{profile['ram_mib']}M",
            "-smp", str(profile["cpus"]), "-nodefaults", "-display", "none", "-nic", "none",
            "-serial", "stdio", "-monitor", "none", "-no-reboot",
            "-device", "loader,addr=0x40ff0000,data=0x4d414452,data-len=4"]
    for file, region in [(bundle / "madrid-xnu.dtb", "Madrid_Fdt"),
                          (bundle / fd.name, "UEFI_FD"), (volume, "XnuInitrd"),
                          (record, "TestInitrd")]:
        address, size = regions[region]
        require(file.is_file() and 0 < file.stat().st_size <= size, region)
        require("," not in str(file.resolve()), "comma in loader path")
        args += ["-device", f"loader,file={file.resolve()},addr={address:#x},force-raw=on"]
    args += ["-device", f"loader,file={boot.resolve()},addr=0x40ff1000,cpu-num=0,force-raw=on"]
    return args


def smoke(upstream):
    """Exercise the same 128 MiB volume with the public synthetic receiver in CI."""
    from menu import session
    directory = ROOT / "Build"
    bundle = directory / "qemu-mu"
    bundle.mkdir(exist_ok=False)
    verify(fd.read_bytes())
    files = [fd, directory / "madrid-xnu.dtb"]
    for file in files:
        shutil.copyfile(file, bundle / file.name)
    revisions = {label: subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"],
                  text=True).strip() for label, path in [("uefi", ROOT), ("unixnu", upstream),
                                                          ("darwinboot", upstream / "drivers/DarwinBoot")]}
    revisions["sha256"] = {file.name: sha(file) for file in files}
    (bundle / "versions.json").write_text(json.dumps(revisions, indent=2) + "\n")
    dest = directory / "fat32"
    stage = dest / "stage"
    stage.mkdir(parents=True)
    subprocess.run(["mcopy", "-s", "-i", directory / "fixture.bin", "::/EFI", stage], check=True)
    volume, record = prepare(upstream, stage, dest)
    args = command(bundle, volume, record, dest)
    output = session(args, darwin=True)
    require(b"MADRID:06 DiskIo FAT32 unixnu.toml OK" in output, "FAT32 not observed")
    changed = bytearray(record.read_bytes())
    changed[-1] ^= 1
    record.write_bytes(changed)
    try:
        bad = subprocess.run(args, capture_output=True, timeout=10)
    except subprocess.TimeoutExpired as exc:
        require(exc.stdout == b"MADRID:SEC\nMADRID:E12 XNU VOLUME\n", "bad CRC control")
    else:
        raise ValueError(f"guest stopped unexpectedly: {bad.stderr[:256]!r}")
    print("128 MiB FAT32 handoff passed, wrong transport CRC rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--smoke", required=True, action="store_true")
    smoke(parser.parse_args().upstream)
