"""Build a standalone, offline-only application using Mu headers."""
import hashlib
from pathlib import Path
import subprocess
import sys

core, clang, linker = sys.argv[1:]
include = Path(core) / "MdePkg/Include"
source = Path(__file__).with_name("MadridProbe.c")
out = Path("Build/OfflineProbe")
out.mkdir(parents=True, exist_ok=True)
obj = out / "MadridProbe.obj"
efi = out / "MadridProbe.offline.efi"
subprocess.run([clang, "--target=aarch64-pc-windows-msvc", "-ffreestanding",
                "-fshort-wchar", "-fno-stack-protector", "-mgeneral-regs-only",
                "-O2", "-Wall", "-Werror", "-I", include, "-I", include / "AArch64",
                "-c", source, "-o", obj], check=True)
subprocess.run([linker, "-flavor", "link", "/machine:arm64", "/entry:EfiMain",
                "/subsystem:efi_application", "/nodefaultlib", "/timestamp:0",
                "/base:0x100000", f"/out:{efi}", obj], check=True)
print(efi, efi.stat().st_size, hashlib.sha256(efi.read_bytes()).hexdigest())
