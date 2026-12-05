# -*- coding: utf-8 -*-
"""最小工程：默认生成空白页。提供 ASCII .zi 时加入文本和按钮。

    python examples/minimal.py        # -> out/minimal.HMI
    python examples/minimal.py --font path/to/ascii.zi

改这个文件就是做自己的屏：控件就是一个 dict，坐标/字号/颜色直接写。
按钮用 `sta=1 style=4` 的纯色模式（这是 BTN_DEFAULTS 的默认值），
所以不需要生成按钮图片，也就没有 RGB565/黑边那一串问题。

对象名（objname）要和 MCU 侧一致 —— 建议生成后把这里的名字同步进一个头文件，
参考 scripts/build_vvm.py 的 write_mcu_header()。
"""

import argparse
import os
from pathlib import Path
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pa_codec_v5 as P  # noqa: E402
from tjc_container import (  # noqa: E402
    TAG_PA, TAG_TEXT, TAG_ZI,
    build_container, build_main_hmi, selfcheck_container,
)

W, H = 480, 272
TYPE_TXT, TYPE_BTN = 0x74, 0x62

# 文本和按钮引用嵌入工程的 0.zi。
FONT = 0


def printh(cmd):
    """按钮事件：向 MCU 发 ASCII 命令 + '\\n'（TJC 的 printh 十六进制字节流）。"""
    return "printh " + " ".join("%02X" % b for b in (cmd + "\n").encode("ascii"))


WIDGETS = [
    # 主数值：文本控件（MCU 侧写 v_a.txt="1234.5"）
    dict(type=TYPE_TXT, objname=b"v_a", x=40, y=60, w=230, h=56,
         font=FONT, pco=0x07FF, bco=0x0000, txt=b"1234.5", txt_maxl=12,
         xcen=0, ycen=1),
    # 单位
    dict(type=TYPE_TXT, objname=b"t_unit", x=286, y=74, w=90, h=32,
         font=FONT, pco=0xC618, bco=0x0000, txt=b"mV", txt_maxl=6),
    # 纯色按钮：不要图片，sta=1 style=4 由 BTN_DEFAULTS 提供
    dict(type=TYPE_BTN, objname=b"b_hold", x=40, y=170, w=180, h=60,
         font=FONT, txt=b"HOLD", txt_maxl=8,
         bco=0xC618, bco2=0x0400, pco=0x0000, pco2=0xFFFF,
         codesup=printh("HOLD")),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--font", type=Path, help="本地 32 px ASCII .zi 字库")
    args = parser.parse_args()
    zi = None
    if args.font is not None:
        try:
            zi = args.font.read_bytes()
        except OSError as exc:
            parser.error(str(exc))
        if not zi:
            parser.error("字库文件为空")
    page = P.build_page(WIDGETS if zi else [], page_no=0)

    # main.HMI 名字表只登记 .zi / .pa（实测所有真实工程皆如此）
    names = [(b"zi", b"0.zi")] if zi else []
    mhmi = build_main_hmi(names + [(b"pa", b"0.pa")])

    # 上电初始化：波特率、关错误回执、亮度、首页
    prog = ("baud=115200\r\n"
            "bkcmd=0\r\n"
            "dim=100\r\n"
            "page 0\r\n").encode("gbk")

    entries = [
        (b"Program.s", prog, TAG_TEXT),
        (b"main.HMI", mhmi, TAG_TEXT),
    ]
    if zi:
        entries.append((b"0.zi", zi, TAG_ZI))
    entries.append((b"0.pa", page, len(page) & 0xFFFFFF00))

    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
    out = os.path.join(ROOT, "out", "minimal.HMI")
    with open(out, "wb") as fh:
        fh.write(build_container(entries))

    print("已生成 %s  (%.1f KB, %d 个成员)"
          % (out, os.path.getsize(out) / 1024.0, len(entries)))
    ok = selfcheck_container(out, verbose=False)
    print("容器自检: %s" % ("通过" if ok else "失败"))
    if not ok:
        return 1
    print("\n下一步：")
    print("  1) python kit.py verify out/minimal.HMI     # 四层自检")
    if zi:
        print("  2) 用官方上位机打开 out/minimal.HMI → 编译 → 下载")
    else:
        print("  2) 用 --font 加入自备字库，生成带文本和按钮的版本")
    return 0


if __name__ == "__main__":
    sys.exit(main())
