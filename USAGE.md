# 使用手册

## 环境

在仓库根目录运行下列命令。Python 3.8+ 可运行最小示例和结构检查。Linux 或 macOS 上可将 `python` 换成 `python3`。Windows 可用 `py -3` 或通过 `py -3.12` 选定已安装的解释器。

```sh
python kit.py doctor
python -m pip install -r requirements.txt
```

只运行 `doctor`、默认 `demo`、`build`、`verify` 和无参数 `regress` 时可跳过依赖安装，具体生成脚本可能需要 Pillow。Pillow 用于绘图、图片转换和 RGB565 互检。pyserial 用于访问串口。官方编辑器和可选的 Windows GUI 自动化脚本需要 Windows。

## 生成最小工程

```sh
python kit.py demo
python kit.py demo --font path/to/ascii.zi
python kit.py verify out/minimal.HMI
```

第一条运行自产回归并生成 `out/minimal.HMI` 空白页。第二条用本地的 32 px ASCII `.zi` 生成同名工程，含两个文本控件和一个释放时发送 `HOLD\n` 的按钮。替换示例路径后再运行第二条。两个版本均会覆盖 `out/minimal.HMI`。离线检查通过后，在官方编辑器核对实际型号并编译。

在 `examples/minimal.py` 修改 `WIDGETS` 可更改坐标、文字和颜色。`objname` 要与 MCU 指令使用的名字一致。`font` 是工程已经包含的字库索引，`sta=1` 用于纯色按钮，`sta=2` 时需要提供图片索引。用 `python kit.py build examples/minimal.py --font path/to/ascii.zi` 可只生成工程。`kit.py` 在仓库根目录执行子命令，传给子命令的相对路径从根目录起算。布局和协议见 [界面布局](docs/ui-layout.md) 和 [协议](docs/PROTOCOL.md)。

## 准备字库与生成多页工程

在官方编辑器生成含所需字符的字库，或从自己的工程取得其 `.zi` 成员。工具链将其原样装入容器。动态中文需要覆盖运行期文案。GB2312 子集 ZI v6 可用 `python scripts/fix_zi_font.py --check path/to/font.zi` 检查。`python scripts/fix_zi_font.py path/to/font.zi --name font0` 会写 `font.fixed.zi`，确认结果后再传给生成器。拿到其他变体时先看格式差异。[ZI 字库契约](docs/zi-font-contract.md)

本地绘图字体须支持中文，使用其许可允许用于目标项目的 TTF、OTF 或 TTC。在命令中替换示例字体路径。

```sh
python scripts/draw_assets.py --ui-font path/to/ui.ttf
python scripts/build_sorter.py --font path/to/ascii.zi
python kit.py verify out/sorter.HMI
python kit.py regress out/sorter.HMI

python scripts/build_vvm.py --font-dir path/to/zi-fonts --ui-font path/to/ui.ttf
python kit.py verify out/vvm/vvm.HMI
python kit.py regress out/vvm/vvm.HMI
```

分拣示例生成 480×272 双页界面和 13 张图。矢量电压表示例读取 `--font-dir` 下的 `font0.zi` 至 `font3.zi`，对应 16、24、32、48 px。它在 `out/vvm/` 生成三页界面、预览图和 MCU 头文件。

## 检查与定位格式差异

- `python kit.py regress` 检查自产工程的 SHA-256、成员内容、页面结构、名字表、CRC 和按钮事件。基准来源是随附脚本中的自产样例。
- `python kit.py verify out/minimal.HMI` 检查目录 CRC 和副本、成员偏移、页面结构和 CRC、名字表和清单 CRC，以及图片尺寸。
- `python kit.py regress out/sorter.HMI` 额外用 Pillow 对照 `.is` 原图和 `.i` 屏显像素。缺少 `.is` 时检查 `.i` 的长度。
- `python scripts/hmi_inspect.py --help` 查看检查成员和页面的用法。`python scripts/i_to_png.py --help` 查看 `.i` 转 PNG 的用法。

这些检查覆盖当前脚本实现的格式。型号、固件或编辑器变更后，在目标编辑器试开、编译，再检查屏上呈现。[HMI 格式说明](docs/HMI_FORMAT.md)

## 编译、刷写与联调

1. 在官方 Windows 编辑器打开 `.HMI`，核对型号和分辨率，点击编译。保持编辑器打开以保留临时输出。
2. 获取本次编译生成的 `.tft`。若编辑器将它写入临时目录，可执行 `python scripts/find_editor_tft.py --name minimal --newer-than 120 --copy-to out`。用 `--root` 可指定其他工作目录。确认命令返回的文件名后再刷写。
3. 关闭占用串口的软件。用 `python -m serial.tools.list_ports` 查找串口。Windows 可用 `COM3`，Linux 可用 `/dev/ttyUSB0`，请以实际设备为准。先用 `probe` 检查能否联机。

```sh
python scripts/screen.py --port COM3 --baud 115200 probe
python scripts/screen.py --port COM3 --baud 115200 upload out/minimal.tft --verify
python scripts/screen.py --port COM3 --baud 115200 probe --get b_hold.txt
python scripts/screen.py --port COM3 --baud 115200 monitor --seconds 30
```

此处 `115200` 是最小示例的运行波特率。上传前按设备当前波特率配置。刷写中断后重启整文件传输，屏停止应答时可按刷写指南恢复。按钮和文本的查询需要带 `--font` 的最小示例。无硬件时，`python scripts/tjc_sim.py --scenario full` 可打印分拣示例使用的串口命令。

进一步调试可查 [编辑器工作流](docs/editor-workflow.md)、[刷写与验证](docs/flash-and-verify.md)、[运行期排查](docs/runtime-debug.md)、[MCU 集成](docs/mcu-integration.md) 和 [常见问题](docs/PITFALLS.md)。
