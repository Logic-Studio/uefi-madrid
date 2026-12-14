# Madrid v0.2.x 引导交接记录

仅供主机验证。没有真机启动镜像。不得将下列地址作为自制固件的加载、写入或分配目标。

## v0.2.2 原厂交接

[解析器](../tools/stock.py)先对照 UniXNU-madrid 的 firmware.json 校验两版 OTA 的 10 个镜像长度和 SHA-256，再读 ELF 程序头、FV、TE、PE 和嵌入设备树。原厂代码从未执行。[摘要](../Resources/Configs/stock.json)只保留结构和地址。两版均观察到以下关系。

- XBL 容器入口为 0x1491dfa8。UEFI 容器入口 0xc6800000 和 uefi_dtb 容器入口 0xc7700000 分别落在同名保留区起点。UEFI 固件卷内 SEC 是 AArch64 TE。
- 基础 UEFI 设备树含 ABL_CFG。android_esp 的压缩固件卷内有名为 LinuxLoader 的 AArch64 EFI 应用。容器入口与内部程序的 ABI 需分别判断。静态记录不能证明运行时调用顺序、能否加载外部 EFI 或返回后原厂引导是否继续。
- OS4.0.36.0 实测 initrd 的 0xd77ff338 上界按 4096 字节向上对齐到 0xd7800000，恰好是 Kernel 末端与 XBL_Ramdump 起点。不能据此确定 FDT 的物理地址。

## v0.2.3 区间与入口

以下均为原厂区间，右端不包含在内。每版 12 棵 UEFI 设备树中，基础树提供 29 个内存区间。编号 5 与 9 的叠加树各自校验，未确定启动选择。

| 原厂用途 | 起点 | 末端 |
| --- | --- | --- |
| UEFI_FD | 0xc6800000 | 0xc7500000 |
| SEC_Heap | 0xc7614000 | 0xc76c4000 |
| UEFI_Stack | 0xc76c4000 | 0xc76f4000 |
| UEFI_DTB | 0xc7700000 | 0xc7800000 |
| Kernel | 0xc7800000 | 0xd7800000 |
| 叠加 5 DXE_Heap | 0xae580000 | 0xbd400000 |
| 叠加 9 DXE_Heap | 0xac5f0000 | 0xb8600000 |
| Display_Reserved | 0xf8c60000 | 0xfb760000 |

构建排除基础树、两套叠加区间及 ELF 加载段。QEMU 入口将模拟 FDT 指针放入 x0，SEC 在核对 CPU、EL 和检查字后保存该参数。平台库在读取前检查地址，再验证 CRC 并向 DXE 发布 HOB。错误指针必须停在 E09。真机仍需原始入口状态、EFI 内存表、动态保留区实际边界及可分配内存证据。

## v0.2.4 主屏

Display_Reserved 与 Android splash_region 的物理范围完全一致。SDE IOVA、Android 合成缓冲和启动扫描地址不能互换。独立诊断应用沿用控制台 GOP 模式，检查行距、格式、容量、地址及 EFI 描述符。使用模拟地址测试边界，不设置模式、不读取或写入屏幕像素。连接中的主屏不能据此认定已点亮。背屏触控跳过。

## v0.2.5 返回路径

[测试](test_probe.py)执行重定位后的应用并检查成功和失败返回时调用方的下一条指令、寄存器和系统表。UEFI 应用入口接收 ImageHandle 和 SystemTable，独立于模拟 FD 的 x0 约定。测试不涉及原厂 LinuxLoader 执行。QEMU FD 的终点仍为 HALT。尚无证据证明自制 FD 能在 Madrid 上安全首启、恢复 Android 并保留下次开机能力。保持 device_boot=false。

## 复核

按仓库工作流固定版本准备相邻的 UniXNU-madrid 检出目录 madrid。在仓库根目录执行以下主机检查。

```sh
python3 tools/stock.py ../madrid
python3 tools/test_stock.py -v
python3 tools/test_map.py -v
```

若本地已有解包的两版 OTA，将包含 31 和 36 子目录的根目录作为 stock.py 的第二个参数，即可重新解析并比对摘要。CI 仅运行摘要检查、[EFI 模拟](README.md)和 QEMU 固件回归。

## 2026-12-14 Madrid 真机只读实验

[白名单采样](sample.json)来自已正常启动的 OS4.0.36.0。读取 /sys/devices/soc0 下的 chip_family、soc_id、platform_version，分别为 0xaa、707、65536。两版镜像中有内存布局的两棵叠加树分别是 5（Hawi，chip-info 首单元 0x00aa0000）和 9（Maili，0x00ad0000）。首单元高 16 位与样机家族值相同的候选是 5。其 HLOS1、DXE_Heap 和 DXE_Heap2 各自被实测 System RAM 完整覆盖。没有读取到原厂选择记录，仍排除两个布局。Android DTB 索引不能代替 UEFI 选择。

主屏 DSI-1 先后观察到 DPMS Off 和 On。亮屏前后连接状态均为 enabled。亮屏期间，SurfaceFlinger 的主屏 LegacyFramebufferSurface 为 1208 × 2624、AB24、行距 1216 像素、三缓冲，20 段 System RAM 和显示 IOMMU 描述与固定的运行时证据相符。没有获取开机扫描地址。未采集屏幕内容。

运行时 FDT 的 uefi_log_region@81ce4000 为 64 KiB 且带 no-map，而原厂 UEFI_Log 从同址开始、长度 256 KiB。仅比较两份描述，没有访问该物理内存或读取日志内容。/sys/firmware 未提供 EFI 表，/chosen 中未见 EFI 交接参数。实验只在 Android 下进行，未加载 EFI 或改变启动状态。
