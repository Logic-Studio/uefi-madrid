"""Run only under QEMU virt with no disks, network adapters or persistent firmware."""
from pathlib import Path
import subprocess

fd = Path(__file__).resolve().parents[1] / "Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd"
cmd = ["qemu-system-aarch64", "-machine", "virt,gic-version=3", "-cpu", "cortex-a72",
       "-m", "256M", "-smp", "1", "-nodefaults", "-display", "none", "-nic", "none",
       "-serial", "stdio", "-monitor", "none", "-no-reboot",
       "-device", "loader,addr=0x40ff0000,data=0x4d414452,data-len=4",
       "-device", f"loader,file={fd},addr=0x41000000,cpu-num=0,force-raw=on"]
try:
    log = subprocess.run(cmd, capture_output=True, timeout=6, check=True).stdout
except subprocess.TimeoutExpired as exc:
    log = exc.stdout or b""
print(log[:4096])
if b"MADRID:DXE" not in log:
    raise SystemExit("DXE marker missing")
