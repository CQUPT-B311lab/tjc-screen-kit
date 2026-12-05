# tjc-screen-kit

用 Python 生成淘晶驰（TJC / USART HMI）串口屏 `.HMI` 工程，检查容器、页面和资源，再用官方编辑器编译 `.tft`。附串口刷写、调试和 MCU 联调工具。

## 快速开始

在仓库根目录用 Python 3.8 或更新版本运行：

```sh
python kit.py doctor
python kit.py demo
```

`demo` 无需硬件、编辑器或第三方 Python 包。它运行自产工程回归，生成 `out/minimal.HMI` 空白页，并执行四层结构检查。提供本地 ASCII `.zi` 可生成带文本和按钮的示例：

```sh
python kit.py demo --font path/to/ascii.zi
```

绘图需要 Pillow，串口操作需要 pyserial。完整的字体准备、生成、编译、刷写及调试步骤见 [USAGE.md](USAGE.md)。智能体入口见 [SKILL.md](SKILL.md)。

## 来源与许可

本项目基于 [ALL-Up/tjc-hmi-toolchain](https://github.com/ALL-Up/tjc-hmi-toolchain) 改编，保留上游 MIT 许可和 `Copyright (c) 2026 ALL-Up` 声明。改编版提供统一命令入口、配套 Skill 和使用自产工程的回归。官方编辑器和示例所用字体由使用方自行获取。详见 [LICENSE](LICENSE)。
