# uefi-madrid · v0.1.0

面向 Xiaomi 18 Pro Max（madrid，SM8975 Art / ArtP）的 [Mu-Silicium](https://github.com/Project-Silicium/Mu-Silicium/tree/08427148f2f344615b0106922aefdfaea6f1269c) 最小 AArch64 平台。延续 [UniXNU-madrid 的 iOS 27.0.1 配置](https://github.com/Logic-Studio/UniXNU-madrid/tree/6912eabdc59ddbc99ac22d772e14e31859518d6c)。本阶段的验收终点是 QEMU 中的 Madrid DXE 自检。

**仅限主机离线验证。禁止在手机上启动或刷入此 FD。** 物理内存、入口状态和原厂引导链尚未确认。仓库不生成 Android 启动镜像，不发布固件二进制。没有 BootShim、BDS、变量存储、分区驱动或重启流程。不得改动任何系统分区、槽位或 `persist`。

## 从设备树到 DXE

1. [board.py](tools/board.py) 核对 v0.0.2 两个提交，编译 Madrid DTS。检查板号、8 个 CPU 的 MPIDR、仅 CPU0 启用、PSCI SMC、19.2 MHz、三单元 GICv3、中断控制器以外的 SoC 直连节点禁用和双屏尺寸。逐项对照 [OTA 保留区证据](https://github.com/Logic-Studio/UniXNU-madrid/blob/6912eabdc59ddbc99ac22d772e14e31859518d6c/evidence/memory-map.json)，生成构建专用的 `MadridData.h`。64 个固定区间只作排除依据。12 个动态区和无地址的 fastrpc_far_region 仍未解析。原厂占位 memory 节点不作为 DRAM。
2. [ArtPkg](Silicon/Qualcomm/ArtPkg) 提供 GICD / GICR PCD、入口检查与板级 HOB 定义。Mu-Silicium SEC 使用 [Madrid 内存映射](Platforms/Xiaomi/madridPkg/Library/MemoryMapLib/MemoryMap.c) 建立虚拟机页表。平台库核对 FDT 的整份 CRC32 和两项 GIC PCD，发布 FV、板级数据和 FDT 地址。后者采用 [UniXNURamDiskDxe 读取的入口 HOB](https://github.com/UniXNU/UniXNU/blob/46e733132a52b16fb92f12802cfbe244814e6f2b/package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c) 的 GUID 和 UINT64 布局。地址由 QEMU loader 约定，未接收手机 x0。
3. SEC 解压内层固件卷并进入 Microsoft Mu DXE Core。[MadridDxe](Platforms/Xiaomi/madridPkg/Drivers/MadridDxe/Madrid.c) 复核两个 HOB、64 个区间顺序和 FDT 魔数。它从 Boot Services 分配内存，安装单模式 GOP，再通过协议查找、设置模式、查询和 Blt 完成红绿蓝白四色条填充与边缘读回。宿主独立核对 1208 × 2624、BGRX、每行 1208 像素的整帧 CRC32 `EEAAEA68`。背屏 596 × 976 保留描述并禁用。两块物理面板均未访问。

## 复现

以 [工作流](.github/workflows/firmware.yml) 的 Ubuntu 24.04 依赖步骤为准，使用 Python 3.12、Clang / LLD / LLVM 18、dtc、QEMU 和源码构建的 BaseTools。在此仓库根目录运行，以下命令假定相邻目录尚未创建。

```sh
git clone --no-checkout https://github.com/Project-Silicium/Mu-Silicium.git ../mu
git -C ../mu checkout --detach 08427148f2f344615b0106922aefdfaea6f1269c
git -C ../mu submodule update --init Mu_Basecore
git clone --no-checkout https://github.com/Logic-Studio/UniXNU-madrid.git ../madrid
git -C ../madrid fetch origin 6912eabdc59ddbc99ac22d772e14e31859518d6c
git -C ../madrid checkout --detach 6912eabdc59ddbc99ac22d772e14e31859518d6c
git clone --no-checkout https://github.com/Logic-Studio/UniXNU-sm8975-common.git ../soc
git -C ../soc fetch origin 5176230be635d8ea5c54af475d7ab642c3f2717e
git -C ../soc checkout --detach 5176230be635d8ea5c54af475d7ab642c3f2717e

bash tools/build.sh ../mu ../madrid ../soc
python3 tools/test_fd.py
python3 tools/emulate.py
```

[DSC](Platforms/Xiaomi/madridPkg/madrid.dsc) 和 [FDF](Platforms/Xiaomi/madridPkg/madrid.fdf) 生成 `Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd`。构建脚本调用 [verify.py](tools/verify.py) 检查 2 MiB 大小、AArch64 分支、内外 FV 头和校验和、LZMA 解压、FFS 类型及 GUID，以及 SEC 的 TE 与两个 DXE 的 PE 机器类型。SHA-256 随每次构建记录在日志中。

## 模拟边界

| QEMU virt 范围（左闭右开） | 用途 |
| --- | --- |
| 0x09000000 – 0x09001000 | PL011，仅串口输出 |
| 0x40ff0000 – 0x40ff0004 | 入口检查字 |
| 0x41000000 – 0x41200000 | RAM 中的 FD |
| 0x41200000 – 0x41240000 | SEC 栈 |
| 0x41300000 – 0x41310000 | Madrid DTB 槽 |
| 0x42000000 – 0x50000000 | DXE 堆及临时帧缓冲 |

[模拟器测试](tools/emulate.py) 使用单核 Cortex-A72、EL1、256 MiB RAM，不接磁盘或网络。无检查字时应无串口输出，缺失 FDT 时仅应出现 SEC，有效输入须按顺序输出 SEC、DXE、SM8975 HOB OK、GOP 校验值和 HALT。宿主限时终止等待中的 QEMU。入口检查用于防止误用，不能保证手机启动安全。

该配置没有编程 SM8975 的 GIC、定时器、SMMU、UFS、UART 或 DSI。仍需只读证据确认 Art / ArtP 修订、实际 DRAM 和动态保留区、引导参数、可继承的帧缓冲地址及行跨度、正常系统恢复路径。完整 [UniXNU 固件集成](https://unixnu.com/porting/uefi-firmware) 还需 RAM-disk、DiskIo、FAT、菜单和 DarwinBoot 交接。本阶段不包含这些模块，不修改 Madrid 的 `example = true` 保护，也不表示 iOS 或 XNU 可启动。
