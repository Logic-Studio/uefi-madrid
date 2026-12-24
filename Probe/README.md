# Madrid 主屏交接诊断应用（仅离线）

此 PE32+ AArch64 EFI 应用依赖已有的 UEFI Boot Services 和提供 GOP 的 ConsoleOutHandle。它不包含 SEC、DXE Core 或 Android 引导入口，不能代替平台 FD。尚未证实 Madrid 原厂环境允许加载该应用，或控制台句柄提供 GOP。禁止在手机上启动或刷写。

通过 HandleProtocol 查询当前控制台的 GOP，仅接受 RGBX 或 BGRX、1208 × 2624、每行至少 1208 像素、容量足够且可直接寻址的模式。尺寸匹配不能确认机型。通过 GetMemoryMap 将一次快照读入静态 128 KiB 缓冲区，不足则返回错误。检查 GOP 范围完全落入原厂 Display_Reserved 且由单个非运行时保留或 MMIO 描述符覆盖。拒绝重叠描述符。成功时在自身映像内的 MadridObservation 写入行距、像素格式、帧缓冲基址及长度、最大常规区间页数和描述符数量，最后写入 MD38 有效标记并返回。失败时有效标记为零。宿主仅在模拟映像卸载前读取这一记录。不设置模式，不读写帧缓冲，不请求存储或变量服务，不退出 Boot Services。应用不调用文本输出或串口，也不包含 v0.3.7 的块设备写保护实验、菜单或看门狗调用。模拟测试无法确认原厂加载及返回行为。

在仓库根目录按 CI 环境安装 unicorn 2.1.4 和 pefile 2024.8.26，使用工作流锁定的 Mu_Basecore 头文件执行以下主机命令。

```sh
python3 Probe/build.py ../mu/Mu_Basecore clang-18 ld.lld-18
python3 Probe/test_probe.py
```

测试将 Build/OfflineProbe/MadridProbe.offline.efi 重定位到模拟地址，在 Unicorn 中执行机器码。所有服务、内存区间和显示参数均来自测试夹具。模拟帧缓冲没有映射，用于发现直接访问。校验调用方恢复执行、栈指针、X19–X29 和只读服务表。测试结果不能用来选择手机上的可分配地址。
