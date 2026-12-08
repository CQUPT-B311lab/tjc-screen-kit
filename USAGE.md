# 使用、接入与配置

## 环境

下载源码后，在 `kit.py` 所在的仓库根目录运行本手册中的命令。Python 3.8+ 可运行最小示例和结构检查。Linux 或 macOS 上可将 `python` 换成 `python3`，Windows 可用 `py -3`。`kit.py` 从仓库根目录启动子脚本，传给它的相对路径从根目录起算。带空格的路径请加引号。

```sh
python kit.py doctor
```

最小示例、`verify` 和无参数 `regress` 只需标准库。绘图、拼图预览和 RGB565 互检需要 Pillow，串口访问需要 pyserial。使用相同的 Python 解释器安装所需依赖。官方编辑器和可选的 GUI 自动化脚本在 Windows 上运行。

```sh
python -m pip install -r requirements.txt
```

## 生成最小工程

```sh
python kit.py demo
python kit.py verify out/minimal.HMI
```

`demo` 依次运行自产回归、生成空白页和四层结构检查。准备本地 32 px ASCII `.zi` 后，替换下面的路径再运行。带字库的版本含 `v_a`、`t_unit` 两个文本控件，以及释放时发送 `HOLD\n` 的 `b_hold` 按钮。两个版本均会覆盖 `out/minimal.HMI`。

```sh
python kit.py demo --font path/to/ascii.zi
```

## 接入自己的工程

1. 以 `examples/minimal.py` 为起点，修改 `WIDGETS` 中的坐标、文字、颜色和事件。`objname` 要与 MCU 指令使用的名字一致。`font` 对应工程内的字库索引，示例的 `0` 对应 `0.zi`。`sta=1` 是纯色按钮，`sta=2` 需要有效的图片索引 `pic`。[最小示例](examples/minimal.py) · [界面布局](docs/ui-layout.md)
2. 在自定义生成脚本里用 `pa_codec_v5.build_page()` 编码页面，用 `tjc_container.build_main_hmi()` 生成名字表，再用 `build_container()` 写出包含 `Program.s`、`main.HMI`、各页和资源的容器。页面默认是 480×272。适配其他分辨率时，在 `page_over` 一起设置 `w`、`h`、`endx`、`endy`，并调整控件及图片尺寸。之后在官方编辑器核对目标型号。[页面编码器](scripts/pa_codec_v5.py) · [容器接口](scripts/tjc_container.py) · [HMI 格式](docs/HMI_FORMAT.md)
3. 运行生成器后执行 `verify`。已有的 `.HMI` 可以直接运行 `verify` 或 `hmi_inspect.py`。这些检查覆盖当前脚本实现的格式。换型号、固件或编辑器版本后，在目标编辑器试开、编译并确认屏上呈现。

```sh
python kit.py build examples/minimal.py --font path/to/ascii.zi
python kit.py verify out/minimal.HMI
python scripts/hmi_inspect.py out/minimal.HMI --mcu
```

`build` 用当前 Python 解释器运行指定生成器，并传递后续参数。使用自己的生成器时，替换脚本路径和 `verify` 的输出文件路径。`hmi_inspect.py --mcu` 根据页面控件列出 MCU 指令参考。接线按面板规格供电并核对 UART 电平，屏与 MCU 共地，TX、RX 交叉连接。MCU 按工程的运行波特率发送指令，以 `FF FF FF` 结尾，并按工程的按钮事件处理回传。例如最小示例的 `b_hold` 释放事件回传 ASCII `HOLD` 加换行。[MCU 集成](docs/mcu-integration.md) · [串口协议](docs/PROTOCOL.md)

## 准备字库与生成多页工程

在官方编辑器生成含所需字符的字库，或从自己的工程取得其 `.zi` 成员。工具链将其原样装入容器。动态中文需要覆盖运行期文案。GB2312 子集 ZI v6 可用 `python scripts/fix_zi_font.py --check path/to/font.zi` 检查。`python scripts/fix_zi_font.py path/to/font.zi --name font0` 会写 `font.fixed.zi`，确认结果后再传给生成器。拿到其他变体时先看格式差异。[ZI 字库契约](docs/zi-font-contract.md)

本地绘图字体须支持中文，使用其许可允许用于目标项目的 TTF、OTF 或 TTC。在命令中替换示例字体路径。

```sh
python scripts/draw_assets.py --ui-font path/to/ui.ttf
python scripts/build_sorter.py --font path/to/ascii.zi
python kit.py verify out/sorter.HMI
python kit.py regress out/sorter.HMI
python scripts/i_to_png.py out/sorter.HMI out/sorter-png --montage

python scripts/build_vvm.py --font-dir path/to/zi-fonts --ui-font path/to/ui.ttf
python kit.py verify out/vvm/vvm.HMI
python kit.py regress out/vvm/vvm.HMI
```

分拣示例生成 480×272 双页界面和 13 张图。矢量电压表示例读取 `--font-dir` 下的 `font0.zi` 至 `font3.zi`，对应 16、24、32、48 px。它在 `out/vvm/` 生成三页界面、预览图和 MCU 头文件 `ui_proto.h`。

## 检查与定位格式差异

- `python kit.py regress` 检查自产工程的 SHA-256、成员内容、页面结构、名字表、CRC 和按钮事件。基准来源是随附脚本中的自产样例。
- `python kit.py verify out/minimal.HMI` 检查目录 CRC 和副本、成员偏移、页面结构和 CRC、名字表和清单 CRC，以及图片尺寸。
- `python kit.py regress out/sorter.HMI` 额外用 Pillow 对照 `.is` 原图和 `.i` 屏显像素。缺少 `.is` 时检查 `.i` 的长度。转换 PNG 可以用 `i_to_png.py`，其中 `--montage` 用于生成拼图预览。

## 配置项目与串口

| 配置 | 默认值与修改位置 |
| --- | --- |
| 工程上电设置 | 生成器写入 `Program.s`。最小示例和矢量电压表用 `baud=115200`，分拣示例用 `baud=9600`。三者均设置 `bkcmd=0`、`dim=100`、`page 0`。改动波特率后，同步 MCU 和串口调试命令。 |
| `screen.py --port` | 可显式指定 `COM3`、`/dev/ttyUSB0` 等。省略时仅在系统恰好发现一个串口时自动选择，零个或多个都会报错。 |
| `screen.py --baud` | 默认 `115200`，填屏当前的运行波特率。刷写前屏可能仍运行旧工程，未知时可用 `detect-baud`。 |
| `screen.py --timeout-ms` | 默认 `3000`，用于联机、运行命令的读回或上传 ACK 等待。 |
| `upload --download-baud` | 默认 `250000`，这是握手后的文件传输速率。 |
| `tjc_sim.py --baud` | 默认 `9600`，与分拣示例一致。省略 `--port` 时打印模拟命令。 |

传给 `screen.py` 的全局参数放在子命令前，子命令参数放在子命令后。用 `python scripts/screen.py --help` 查看全局参数，用 `python scripts/screen.py upload --help` 查看刷写参数。

## 编译、刷写与联调

1. 在官方 Windows 编辑器打开 `.HMI`，核对型号和分辨率，点击编译。保持编辑器打开以保留临时输出。
2. 获取本次编译生成的 `.tft`。编辑器的默认工作目录是 `%APPDATA%\USART HMI\work`，可执行 `python scripts/find_editor_tft.py --name minimal --newer-than 120 --copy-to out`，在最近 120 秒内修改且名称含 `minimal` 的文件中复制最新的一份。用 `--root` 可指定其他工作目录。确认脚本返回的文件名后再刷写。[编辑器工作流](docs/editor-workflow.md)
3. 关闭占用串口的软件。用 `python -m serial.tools.list_ports` 查找串口。在以下命令中替换端口、当前波特率及实际编译的文件名。先用 `probe` 检查 `comok` 返回的型号。

```sh
python scripts/screen.py --port COM3 --baud 115200 probe
python scripts/screen.py --port COM3 --baud 115200 upload out/minimal.tft --verify --expect-page 0
python scripts/screen.py --port COM3 --baud 115200 probe --get v_a.txt
python scripts/screen.py --port COM3 --baud 115200 monitor --seconds 30
```

上例以刷写前后均为 `115200` 为例。`upload --verify` 用上传前指定的 `--baud` 查询连接、页号和亮度，并打印验证结果。查看实际输出确认三项返回值，页号不符会显示 `page_mismatch`。新工程改变了运行波特率时，刷写后用新波特率重新运行 `probe`。`probe` 默认查询 `b_hold.txt` 和 `t_state.txt`，`--get` 会追加查询项。带字库的最小示例可读取 `v_a.txt`，并在运行 `monitor` 时按下并释放按钮以观察 `HOLD`。刷写中断后从头传输，屏停止应答时按刷写指南恢复。[刷写与验证](docs/flash-and-verify.md) · [运行期排查](docs/runtime-debug.md)

无硬件时可打印分拣示例的命令，核对 MCU 发送的内容和顺序。其他格式、字库和屏端问题见 [常见问题](docs/PITFALLS.md)。

```sh
python scripts/tjc_sim.py --scenario full
```
