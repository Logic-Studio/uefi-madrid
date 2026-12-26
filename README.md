# uefi-madrid · Mu-Silicium 虚拟平台

面向 Xiaomi 18 Pro Max（madrid，SM8975 Art / ArtP）的 [Mu-Silicium](https://github.com/Project-Silicium/Mu-Silicium/tree/08427148f2f344615b0106922aefdfaea6f1269c) AArch64 平台。板级数据取自 [Madrid 重建基线](https://github.com/Logic-Studio/UniXNU-madrid/tree/898756e8993efc07354a733cda0950b8d8d06366)。复核本仓库历史虚拟平台 aae7d6c 后，更新了 CPU 身份、GICR 范围、固件卷、设备配置路径和验证流程。

[上游必备模块](https://unixnu.com/porting/uefi-firmware)同时列入 DSC 和 FDF。UniXNUDxe 依赖 UEFI 变量服务，只验证其固件卷身份。实验环境没有非易失变量，MadridDxe 在 DXE 内存中用 LoadImage 和 StartImage 启动 UniXNU，未验证 BootOrder 注册或持久化。

在 [实测构建](https://github.com/Logic-Studio/uefi-madrid/actions/runs/51752807981) 中，上游为 4a9aab78c1f42c1819ad8e994da7743e4ad1e14a，DarwinBoot 为 28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d。两种 RAM 盘路径均通过菜单导航与截图复核。两次独立交接都观察到 EL1、入口 0x42000000、参数 0x42004000 和 ADT 0x42008000。这些值只对应合成接收程序。下节使用同版 UniXNU 构建的原生内核，在一次 Mu 冷启动中核对交接。

**仅限主机离线验证。禁止在手机上启动或刷入此 FD。** 物理内存、入口状态和原厂引导链尚未确认。只在临时目录生成无签名的 Android v4 测试镜像。BootShim 专用于 QEMU，未提供真机 BDS、变量存储、分区驱动或重启流程。不得改动任何系统分区、槽位或 `persist`。

[v0.2.2–v0.2.5 交接记录](Probe/Handoff.md)列出了原厂内存图、主屏 GOP 继承条件和未验证项。独立 EFI 应用与平台 FD 分开编译。

## Mu 到 XNU 的一次冷启动

[本地实测](evidence/xnu-chain.json)采用 [Mu 构建 51933590790](https://github.com/Logic-Studio/uefi-madrid/actions/runs/51933590790) 和 [内核构建 51931528649](https://github.com/Logic-Studio/UniXNU-madrid/actions/runs/51931528649)，两端均为 UniXNU `ccd2dc1`，DarwinBoot 为 `28bf7ae`。固件卷包含 UniXNU 菜单和 DarwinBoot。FAT32 只装配置、D93AP 诊断内核集合、ADT 和信任缓存。菜单通过定时器选择 Madrid，无需重复加载 EFI 驱动。

在同一个 QEMU 进程中，串口经过 SEC、DXE、板级 HOB、两路 GOP、只读 DiskIo、图形菜单和 ExitBootServices。随后用上游 GDB 数据包读取 `arm_init` 的 EL1 参数。512 MiB 窗口基址为 `0x43004000`，主屏 1208 × 2624，每行 4864 字节。实测图形地址和启动参数与串口记录一致。继续核对两种 Image4、AMFI 的登记指针以及信任缓存初始化，再到 `IOFindBSDRoot` 读取内核日志。第 17 次时钟入口时 8 核在线、PPI 27、调度 tick 为 64。尚有四处 Image4 接口缺少提供方。此轮不接系统盘，未验证根卷、用户态或手机。

[构建脚本](tools/xnu_volume.py)调用上游 `write_volume`，按 224 MiB 固定映射生成 FAT32，并用 mtools 逐文件回读。该容量可容纳内核集合及双卷读取策略。SEC 只接受预编译 FDT 和固定范围，长度或 CRC32 不符时输出 E12。CRC32 用于发现传输损坏。盘尾由 BlockIo、DiskIo 分别读回比较，FAT12 仍额外要求最后一扇区全零。CI 检查合成接收程序与损坏对照，原厂输入和真实内核运行留在本地。

复现时准备 Python 3.12、QEMU AArch64、mtools、同版上游（含 XnuPrelink 和 DarwinBoot）、本仓库 Actions 归档 `madrid-qemu-fd` 和 [设备仓库](https://github.com/Logic-Studio/UniXNU-madrid)使用 `stage5.py --extended` 通过的目录。选择全新输出目录，保留原有 ESP。固件、载荷与当前源码的上游提交必须相同。

```sh
python3 tools/test_xnu_chain.py -v
python3 tools/xnu_chain.py --bundle ../madrid-qemu-fd --upstream ../UniXNU \
  --madrid ../UniXNU-madrid --run ../stage5-run --out ../mu-chain
```

本地 `chain.json` 记录构建来源、文件摘要、停点和在线计数。检查 `root_lookup_verified` 和 `timer_hits`，不要将根设备查找等同于认证成功。

### 在根设备查找前观测存储

主机工具 `xnu_chain.run` 可选的 `before_root` 只在核对提供方注册、撤销该断点后调用一次。调用方通过调试器观察存储启动，返回时保持来宾停在真实的 IOFindBSDRoot、panic 或未绑定入口。工具重新读取 PC，保留原有的致命停止、串口、寄存器、控制台和平台检查。此处不会再发一次继续命令。不提供回调时保持原有流程。

[两种接盘顺序](evidence/pre-root.json)使用同一 [16 KiB 内核构建](https://github.com/Logic-Studio/UniXNU-madrid/actions/runs/51971178845) 和 [Mu 固件](https://github.com/Logic-Studio/uefi-madrid/actions/runs/51935112311)。模拟器到达 IOFindBSDRoot 时已进入第一个块驱动，两次均在该位置停住一次。随后 D93OS 挂载，原厂认证返回 EAUTH 80，命令退出 1。没有运行 launchd 或真机。固件载荷无需变化。

## DarwinBoot 交接

1. 构建使用 UniXNU 选定的 [DarwinBoot](https://github.com/UniXNU/DarwinBoot) 原始 INF、C 和汇编，通过 APRIORI 从固件卷加载，注册 UniXNU loader v2。菜单第三项通过原生 xnu 类型请求加载 KERNEL、KERNEL.ADT 和 INITRD。
2. [payload.py](tools/payload.py) 用 Madrid 板级树、手机 profile 和模拟 RAM 生成 ADT。KERNEL 是自制的 arm64e Mach-O MH_EXECUTE 入口测试程序。它不包含 Apple 内核，不能验证 PAC、iOS 27 驱动或 XNU ABI 兼容性。
3. [boot_v4.py](tools/boot_v4.py) 调用上游 bootimg.build 与 Mu mkbootimg，检查内嵌压缩卷、空 ramdisk 字段、4 KiB 空签名槽、追加 DTB 和 8 个损坏样本。另对 UNXNFAT1 的块大小、块数、偏移和长度分别注入错误，要求拒绝且保留先前的有效解压结果。主机模拟 Android 加载器的解包步骤，QEMU 执行解包所得的 [BootShim](tools/BootShim.S)，由它复制 FD 并设置邮箱。另一组实验通过 /chosen 直接提供 FAT12。
4. [entry.S](tools/entry.S) 在 DarwinEnter 跳转后记录 x0、PC、CurrentEL 和 SCTLR，向虚拟 PL011 输出 ENTRY41 后等待。宿主通过 [handoff.py](tools/handoff.py) 检查寄存器、boot_args、GOP、ADT、最终 EFI 内存图对应的输入记录和窗口外空闲范围、RAM Disk 内容及边界。测试只接受当前上游 BootArgs.h 的布局。

## 框架回归

CI 先用设备库验证 16 KiB 和 4 KiB CPU 配置、补丁来源、五组 DTB 与模拟 ADT，再运行独立探针及 QEMU 菜单。两种页大小仅用于 XNU 配置验证，未改变 QEMU 固件页表。仍禁止设备启动。

## 历史真机观测与独立探针

[硬件交接记录](Probe/Handoff.md)涵盖历史 Android 只读采样和剩余阻塞项。[独立 ARM64 探针](Probe/README.md)只在宿主模拟服务中取样。两个目标分开构建，不将原厂地址写入 QEMU 的内存映射。

## 从设备树到 DXE

1. [board.py](tools/board.py) 核对 Madrid 运行时证据与 SM8975 公共设备树的固定提交，编译 Madrid DTS。检查板号、8 个 CPU 的 MPIDR、仅 CPU0 启用、PSCI SMC、19.2 MHz、三单元 GICv3、中断控制器以外的 SoC 直连节点禁用和双屏尺寸。逐项对照 [OTA 保留区证据](https://github.com/Logic-Studio/UniXNU-madrid/blob/898756e8993efc07354a733cda0950b8d8d06366/evidence/memory-map.json)，生成构建专用的 `MadridData.h`。64 个固定区间只作排除依据。12 个动态区和无地址的 fastrpc_far_region 仍未解析。原厂占位 memory 节点不作为 DRAM。
2. [ArtPkg](Silicon/Qualcomm/ArtPkg) 提供 GICD / GICR 模拟 PCD、入口检查与板级 HOB 定义。Mu-Silicium SEC 使用 [Madrid 内存映射](Platforms/Xiaomi/madridPkg/Library/MemoryMapLib/MemoryMap.c) 建立虚拟机页表。平台库核对 FDT 的整份 CRC32 和两项 GIC PCD，发布 FV、板级数据和 FDT 地址。后者采用 [UniXNURamDiskDxe 读取的入口 HOB](https://github.com/UniXNU/UniXNU/blob/0f59c6709de4cab67de1e0dc5e69942ebda2d3d5/package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c) 的 GUID 和 UINT64 布局。QEMU 入口通过 x0 传入模拟 DTB，SEC 暂存于日志页末尾。仅接受指定模拟槽，其他地址报告 E09。手机入口寄存器仍未知。
3. SEC 解压内层固件卷并进入 Microsoft Mu DXE Core。[MadridDxe](Platforms/Xiaomi/madridPkg/Drivers/MadridDxe/Madrid.c) 复核两个 HOB、64 个区间顺序和 FDT 魔数。它从 Boot Services 分配两个独立帧缓冲，分别注册 GOP 句柄。通过各自的句柄查询协议并绘制四色条，逐条读回边缘像素。背屏测试图案顺时针旋转 90°，GOP 本身保持原生坐标。两块物理面板均未访问。

## Art v2 与双屏验证

[运行时记录](https://github.com/Logic-Studio/UniXNU-madrid/blob/898756e8993efc07354a733cda0950b8d8d06366/docs/runtime.md)来自一台 OS4.0.36.0 样机。平台私有 HOB v2 包含 SoC ID 707、GPU 0x44051401、八核 MIDR、20 段 Android System RAM 及双屏行距。构建时用上游证据工具离线核对 12 个动态区间假设。MemoryMapLib 只编译由 virt 配置生成的映射，并检查页对齐、长度、重叠和越界。模拟区间与 Android 内存、固定保留区、内核保留区或动态候选地址冲突时拒绝构建。动态区地址不会写入固件。

| RAM GOP | 原生尺寸 | 每行像素 | 每行填充 | 图案 |
| --- | --- | --- | --- | --- |
| 主屏 | 1208 × 2624 | 1216 | 32 字节 | 竖条 |
| 背屏 | 596 × 976 | 640 | 176 字节 | 横条 |

按 DarwinBoot 的要求使用 BGR 字节顺序，GOP 第四字节保留为零。宿主独立生成预期图案，按行加入 0xA5 填充并核对整帧 CRC32。绘制背屏后复核主屏校验值。实测行距来自 Android 合成缓冲，尚未确认启动扫描缓冲。

## 启动诊断与交接验证

本轮延续 v0.2.x 的平台诊断。真机首启仍待验证。模拟器启动顺序如下。

1. SEC 和 DXE 向同一 1024 字节内存环写入串口记录。阶段 01 对照交接前缀，并在独立缓冲中测试回绕。日志只存在于本次虚拟机内存。
2. [VirtProbe.S](Platforms/Xiaomi/madridPkg/Drivers/MadridDxe/VirtProbe.S) 检查虚拟计数器频率非零且计数递增，查询 QEMU 的 PSCI_VERSION（HVC）。DXE 只读两个 PIDR2 确认模拟 GICv3。Madrid 运行树描述的是 SMC。这里模拟机使用 Mu ARM GIC 与定时器驱动，未启动次核或编程手机计时器。
3. 阶段 03 暂存 EL1 向量基址和中断掩码，执行一次受控 BRK。仅恢复本测试指令产生的断点，核对 ESR 为 F2000020，其他异常停在等待循环。此测试不提供通用崩溃转储。
4. 阶段 04 在四色条测试之后显示主屏 “8975 04” 和背屏 “04”。宿主独立校验两个旋转方向的字形和整帧内容。

5. [RamDisk.c](Platforms/Xiaomi/madridPkg/Drivers/MadridDxe/RamDisk.c) 检查唯一的 Block I/O 句柄和 UniXNU 设备路径 GUID。核对 FAT12 标识与扇区签名，再检查错误媒体 ID、非整扇区长度、跨末端访问、越界 LBA 和写保护。仅对已识别的模拟 RAM 盘请求写入并要求返回 EFI_WRITE_PROTECTED，最后重读末扇区。成功日志为 `MADRID:05 UniXNURamDiskDxe 2048x512 READONLY OK`。协议未发布时 MadridDxe 不会被调度，宿主检查失败。

6. 通过 APRIORI 调度 ArmCpuDxe、ArmGicV3Dxe、TimerDxe、DarwinBoot、EnglishDxe、DiskIoDxe 和 EnhancedFatDxe。连接 RAM 盘后，在同一设备句柄上检查 Disk I/O、跨扇区读取和 Simple File System。打开根目录及菜单配置。检查实际协议是否已安装，兼容已经连接的控制器。
7. [Menu.c](Platforms/Xiaomi/madridPkg/Drivers/MadridDxe/Menu.c) 按 GUID 提取固件卷内的上游 UniXNU 应用，通过 LoadImage 和 StartImage 启动。主屏 RAM GOP 负责显示。虚拟 PL011 提供按键和日志，串口协议仅实现本测试所需的 Write。退出后检查背屏 CRC 未变，返回 MadridDxe 后停机。

## 菜单操作与验收

[配置](Resources/Configs/unixnu.toml)包含 Tools、Return to firmware 和 DarwinBoot lab。选择 Tools 后可进入 Madrid diagnostics，检查主屏几何并显示本次测试卷信息。按任意受支持的键返回。Return to firmware 返回模拟调用方。界面上的 0.1.0 是上游应用版本。

在下方构建完成后，从仓库根目录运行 `python3 tools/menu.py`。每次等待输入时，用图片查看器打开或刷新 `Build/menu/current.png`。在终端输入 j 或 k 并回车选择，直接回车确认，也可键入 1、2 或 3 并回车选择对应项。串口输入仅供 QEMU，尚未接入手机按键或触控。

自动测试按顺序输入 1、j、回车、x、1、2。宿主从 QEMU 临时共享 RAM 中读取受限于 DXE 堆的主屏帧，移除每行填充，保存六张 PNG，校验四种画面及两次返回后的整帧 CRC。流水线上传菜单截图与模拟启动的串口记录，保留七天。

## 上游驱动与测试介质

构建直接使用 [UniXNU main 的 RAM Disk 驱动](https://github.com/UniXNU/UniXNU/tree/main/package/UniXNUPkg/Driver/UniXNURamDiskDxe)，日志记录实际提交。保留上游邮箱优先和 /chosen 回退逻辑。QEMU 提供独立邮箱页，DXE 堆不扩大。测试先用上游 ramdisk.py 和 TianoCompress 往返校验 FAT12，再分别加载原始卷和 UNXNFAT1 压缩卷。压缩测试不给 /chosen 地址填充数据，避免误走回退路径。两个场景均检查菜单操作、画面和退出结果。BaseFdtLib 使用 Mu_Basecore 固定的 libfdt。驱动从 SEC 交接取得 FDT，在邮箱无效时解析 /chosen 并发布只读块设备。MadridDxe 的调度依赖 gEfiBlockIoProtocolGuid。诊断应用 Probe 与此路径无关。

旧接收程序使用的临时 DTS 包含 64 位 chosen initrd 边界，指向由 [fat.py](tools/fat.py) 创建的 1 MiB FAT12 卷，含双 FAT、长文件名、配置和交接测试文件。SEC 根据编译时的完整 FDT 和数据 CRC32 检查一致性。E10 表示 FDT 或 GIC PCD 不匹配，E11 表示数据缺失或损坏，两者均在 DXE 前返回。CRC 仅用于测试。无真机交接。

## 复现

以 [工作流](.github/workflows/firmware.yml) 的 Ubuntu 24.04 依赖步骤为准，使用 Python 3.12、Clang / LLD / LLVM 18、dtc、QEMU 和源码构建的 BaseTools。在此仓库根目录运行，以下命令假定相邻目录尚未创建。

```sh
git clone --no-checkout https://github.com/Project-Silicium/Mu-Silicium.git ../mu
git -C ../mu checkout --detach 08427148f2f344615b0106922aefdfaea6f1269c
git -C ../mu submodule update --init Mu_Basecore
git -C ../mu/Mu_Basecore submodule update --init MdePkg/Library/BaseFdtLib/libfdt
git clone --no-checkout https://github.com/UniXNU/UniXNU.git ../unixnu
git -C ../unixnu checkout main
git -C ../unixnu submodule update --init --depth 1 -- drivers/DarwinBoot
git clone --no-checkout https://github.com/Logic-Studio/UniXNU-madrid.git ../madrid
git -C ../madrid fetch origin 898756e8993efc07354a733cda0950b8d8d06366
git -C ../madrid checkout --detach 898756e8993efc07354a733cda0950b8d8d06366
git clone --no-checkout https://github.com/Logic-Studio/UniXNU-sm8975-common.git ../soc
git -C ../soc fetch origin 5176230be635d8ea5c54af475d7ab642c3f2717e
git -C ../soc checkout --detach 5176230be635d8ea5c54af475d7ab642c3f2717e

python3 tools/test_map.py -v
python3 tools/test_fat.py -v
bash tools/build.sh ../mu ../madrid ../soc ../unixnu
python3 tools/test_fd.py
python3 tools/emulate.py
python3 tools/handoff.py
```

[DSC](Platforms/Xiaomi/madridPkg/madrid.dsc) 和 [FDF](Platforms/Xiaomi/madridPkg/madrid.fdf) 生成 `Build/Madrid/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd`。构建脚本调用 [verify.py](tools/verify.py) 检查 2 MiB 大小、AArch64 分支、内外 FV 头和校验和、LZMA 解压、FFS 类型及 GUID，APRIORI 顺序及十三个 AArch64 模块的架构。SHA-256 随每次构建记录在日志中。

## 模拟边界

| QEMU virt 范围（左闭右开） | 用途 |
| --- | --- |
| 0x08000000 – 0x08010000 | 模拟 GICD |
| 0x080a0000 – 0x081a0000 | 模拟 GICR |
| 0x09000000 – 0x09001000 | PL011，仅串口输出 |
| 0x40ff0000 – 0x40ff0004 | 入口检查字 |
| 0x40ff1000 – 0x40ff100c | 模拟加载器指令 |
| 0x41000000 – 0x41200000 | RAM 中的 FD |
| 0x41200000 – 0x41240000 | SEC 栈 |
| 0x41300000 – 0x41310000 | Madrid DTB 槽 |
| 0x41400000 – 0x41401000 | SEC 和 DXE 共享日志页 |
| 0x41500000 – 0x41600000 | 测试 initrd |
| 0x41600000 – 0x41700000 | 压缩测试卷槽 |
| 0x41700000 – 0x41700020 | 入口寄存器回读 |
| 0x41800000 – 0x41c00000 | v4 解压暂存区 |
| 0x42000000 – 0x72000000 | DXE 堆及临时帧缓冲 |
| 0x72000000 – 0x80000000 | QEMU 只读 FAT32 载荷，224 MiB |
| 0xa70ff000 – 0xa7100000 | QEMU 专用上游邮箱，不能据此分配真机内存 |

[模拟器测试](tools/emulate.py) 使用八个 Cortex-A710 虚拟 CPU（固件仅在启动核执行）、EL1、2 GiB 虚拟 RAM，不接磁盘或网络。无检查字时应无串口输出，缺失 FDT、缺失或损坏测试数据时应报告相应错误码。正常输入须完成七个阶段并输出 HALT。宿主限时终止等待中的 QEMU。入口检查用于防止误用，不能保证手机启动安全。

该配置没有编程 SM8975 的 GIC、定时器、SMMU、UFS、UART 或 DSI。仍需只读证据确认固件可分配内存和具名动态保留区、引导参数、可继承的帧缓冲地址及行跨度、正常系统恢复路径。本阶段只验证模拟载荷交接，未运行手机 BootShim、iOS 或 XNU。
