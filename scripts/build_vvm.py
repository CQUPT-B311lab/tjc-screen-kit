# -*- coding: utf-8 -*-
"""
build_vvm.py —— 用 tjc-hmi-toolchain 以代码生成 C 题《矢量电压表》的陶晶驰串口屏工程。

为什么这样生成
    · .pa 页面   : pa_codec_v5（已对用户真实工程逐字节往返验证）
    · 容器 CFS v2: build_sorter.build_container（目录 CRC / 双副本 / 偏移 / EOF 已验证）
    · 中文       : 全部烘焙进背景 PNG 与按钮图，动态数值走纯 ASCII 文本控件
                   （避开字库覆盖问题：用户字库里的汉字是占位乱码，不能拿来显示中文）
    · 字库       : 从 --font-dir 读取 font0..3.zi（16/24/32/48 px，含 ASCII 数字字母）
    · 控件类型   : 只用 图片/文本/按钮 三种（均已逐字节验证），不用波形图/进度条

用法
    python scripts/build_vvm.py --font-dir local-fonts --ui-font path/to/ui.ttf
产出
    out/vvm/vvm.HMI              上位机打开 → 编译 → 下载
    out/vvm/assets/*.png         背景与按钮素材
    out/vvm/preview_page*.png    合成预览（不用上位机就能看效果）

⚠ 唯一无法在本机验证的环节：上位机是否接受「生成器写入的容器 tag」。
   请在上位机打开确认；能打开并编译即全链路打通。
"""
import argparse
import os
from pathlib import Path
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from PIL import Image, ImageDraw, ImageFont                      # noqa: E402
import pa_codec_v5 as P                                          # noqa: E402
from build_sorter import (build_container, build_i_member,       # noqa: E402
                          build_png_member, build_main_hmi,
                          selfcheck_container,
                          TAG_TEXT, TAG_I, TAG_IS, TAG_IB, TAG_ZI)

OUT = os.path.join(ROOT, "out", "vvm")
ASSETS = os.path.join(OUT, "assets")

W, H = 480, 272

# ------------------------------------------------------------------ 配色
BG = (16, 20, 28)
HEADER = (20, 26, 38)
PANEL = (26, 33, 48)
TEXT = (232, 237, 245)
DIM = (138, 148, 166)
CYAN = (34, 211, 238)
ORANGE = (245, 158, 11)
RED = (239, 68, 68)
GREEN = (52, 199, 89)


def c565(c):
    r, g, b = c
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def from565(v):
    return (((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31)


C_HEADER, C_PANEL = c565(HEADER), c565(PANEL)
C_TEXT, C_DIM, C_CYAN = c565(TEXT), c565(DIM), c565(CYAN)
C_ORANGE = c565(ORANGE)

TYPE_TXT, TYPE_PIC, TYPE_BTN = 0x74, 0x70, 0x62
FONT_PX = {0: 16, 1: 24, 2: 32, 3: 48}          # .zi 字号索引 → 像素高（仅预览用）


# ------------------------------------------------------------------ 绘图工具
def font_cn(size):
    return ImageFont.truetype(UI_FONT, size, index=0)


def vgrad(size, c_top, c_bot):
    w, h = size
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)],
               fill=tuple(int(a + (b - a) * t) for a, b in zip(c_top, c_bot)))
    return img


def label(d, xy, s, size, color):
    d.text(xy, s, font=font_cn(size), fill=color, anchor="lt")


def header_bar(img, title):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 31], fill=HEADER)
    d.line([(0, 31), (W, 31)], fill=CYAN, width=2)
    label(d, (12, 5), title, 19, TEXT)


# ------------------------------------------------------------------ 素材登记
IMAGES = []            # 顺序 = 成员编号（0.i / 1.i …），控件用 pic=N 引用


def reg(img, name):
    p = os.path.join(ASSETS, name)
    img.save(p)
    IMAGES.append(p)
    return len(IMAGES) - 1


KINDS = {
    "normal": ((46, 56, 78), (28, 36, 54), (86, 100, 126), (236, 241, 248)),
    "primary": ((34, 158, 180), (18, 108, 128), (120, 230, 246), (255, 255, 255)),
    "warn": ((206, 136, 22), (152, 96, 8), (252, 194, 86), (255, 255, 255)),
    "danger": ((196, 64, 64), (146, 40, 40), (250, 148, 148), (255, 255, 255)),
}


def make_button(bg, rect, text, kind="normal"):
    """从背景切片出按钮区再叠圆角渐变 + 中文标签（整幅不透明，RGB565 无黑边）。"""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    img = bg.crop((x0, y0, x1, y1)).convert("RGB")
    d = ImageDraw.Draw(img)
    c_top, c_bot, border, fg = KINDS[kind]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=min(8, h // 2), fill=255)
    img.paste(vgrad((w, h), c_top, c_bot), (0, 0), mask)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=min(8, h // 2), outline=border, width=2)
    d.text((w // 2, h // 2), text, font=font_cn(max(12, min(19, h - 18))), fill=fg, anchor="mm")
    return img


def make_tag(w, h, dot, text):
    """状态胶囊：背景取面板色，MCU 切 pic 即换状态。"""
    img = Image.new("RGB", (w, h), PANEL)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=(32, 41, 59),
                        outline=dot, width=1)
    d.ellipse([8, h // 2 - 5, 18, h // 2 + 5], fill=dot)
    d.text((26, h // 2), text, font=font_cn(min(15, h - 7)), fill=TEXT, anchor="lm")
    return img


def make_mark(w, h):
    """选中指示条：MCU 用 mark.x= 移动它即可标出当前选项（只用到已验证的 pic + x）。"""
    img = Image.new("RGB", (w, h), PANEL)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=CYAN)
    return img


# ------------------------------------------------------------------ 背景
def bg_main():
    img = Image.new("RGB", (W, H), BG)
    header_bar(img, "矢量电压表")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 37, 248, 183], radius=7, fill=PANEL)
    d.rounded_rectangle([252, 37, 472, 183], radius=7, fill=PANEL)
    d.rounded_rectangle([8, 190, 472, 266], radius=7, fill=HEADER)
    label(d, (20, 42), "A 峰值", 14, DIM)
    label(d, (200, 96), "mV", 16, DIM)
    label(d, (20, 142), "Vpp", 13, DIM)
    label(d, (20, 164), "Vrms", 13, DIM)
    label(d, (264, 44), "频率", 14, DIM)
    label(d, (398, 70), "kHz", 16, DIM)
    label(d, (264, 124), "相位差", 14, DIM)
    label(d, (356, 150), "°", 20, DIM)
    label(d, (20, 196), "电平", 13, DIM)
    return img


def bg_cal():
    img = Image.new("RGB", (W, H), BG)
    header_bar(img, "标定")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 37, 472, 186], radius=7, fill=PANEL)
    d.rounded_rectangle([8, 190, 472, 266], radius=7, fill=HEADER)
    label(d, (20, 80), "增益", 14, DIM)
    label(d, (20, 116), "偏移", 14, DIM)
    label(d, (16, 193), "通道 → 增益/偏移 → 零点/满度 → 保存", 11, DIM)
    return img


def bg_set():
    img = Image.new("RGB", (W, H), BG)
    header_bar(img, "设置")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 37, 472, 186], radius=7, fill=PANEL)
    d.rounded_rectangle([8, 190, 472, 266], radius=7, fill=HEADER)
    label(d, (20, 43), "显示量", 14, DIM)
    label(d, (20, 110), "平均次数", 14, DIM)
    label(d, (20, 148), "刷新率 Hz", 14, DIM)
    label(d, (16, 193), "修改后按「保存」写入 MCU", 11, DIM)
    return img


# ------------------------------------------------------------------ 控件工厂
def printh(cmd):
    """按钮事件：向 MCU 发 ASCII 命令 + '\\n'（TJC printh 十六进制字节流）。"""
    return "printh " + " ".join("%02X" % b for b in (cmd + "\n").encode("ascii"))


def pic(objname, idx, x, y, w, h):
    return dict(type=TYPE_PIC, objname=objname.encode(), pic=idx, x=x, y=y, w=w, h=h)


def text(objname, x, y, w, h, font, pco, bco, s):
    return dict(type=TYPE_TXT, objname=objname.encode(), x=x, y=y, w=w, h=h,
                font=font, pco=pco, bco=bco, txt=s.encode("gbk"),
                txt_maxl=max(10, len(s) + 2), xcen=0, ycen=1, sta=1)


def btn(objname, x, y, w, h, label, kind="normal", down=None, up=None):
    """pic 先占位，稍后由同一份 rect 生成按钮图并回填，避免坐标漂移。"""
    return dict(type=TYPE_BTN, objname=objname.encode(), sta=2, pic=0, pic2=0,
                sendkey=0, x=x, y=y, w=w, h=h,
                codesdown=down, codesup=up, _label=label, _kind=kind)


# ------------------------------------------------------------------ 页面布局
P0 = [
    pic("p_bg", 0, 0, 0, W, H),
    pic("st", 0, 298, 4, 74, 23),
    text("t_time", 382, 6, 88, 18, 0, C_DIM, C_HEADER, "--:--:--"),
    text("x0", 20, 60, 160, 56, 3, C_CYAN, C_PANEL, "1087.4"),
    text("t5", 58, 140, 120, 20, 0, C_TEXT, C_PANEL, "2.1748"),
    text("t6", 58, 162, 120, 20, 0, C_TEXT, C_PANEL, "0.7690"),
    text("x1", 264, 62, 130, 36, 2, C_TEXT, C_PANEL, "1500.0"),
    text("x2", 264, 142, 130, 36, 2, C_TEXT, C_PANEL, "90.0"),
    text("t_lvl", 60, 194, 90, 20, 0, C_ORANGE, C_HEADER, "54%"),
    btn("b_cal", 14, 212, 148, 46, "校 准", down="page 1"),
    btn("b_set", 166, 212, 148, 46, "设 置", down="page 2"),
    btn("b_hold", 318, 212, 148, 46, "保 持", kind="warn", up=printh("HOLD")),
]

P1 = [
    pic("p_bg", 1, 0, 0, W, H),
    pic("mark", 0, 14, 75, 110, 4),
    btn("b_ch0", 14, 41, 110, 32, "通道 A", up=printh("CH0")),
    btn("b_ch1", 130, 41, 110, 32, "通道 B", up=printh("CH1")),
    text("t_gain", 74, 78, 130, 26, 1, C_CYAN, C_PANEL, "1.0000"),
    btn("b_gm", 214, 78, 42, 30, "－", up=printh("G-")),
    btn("b_gp", 262, 78, 42, 30, "＋", up=printh("G+")),
    text("t_off", 74, 114, 130, 26, 1, C_CYAN, C_PANEL, "0.0"),
    btn("b_om", 214, 114, 42, 30, "－", up=printh("O-")),
    btn("b_op", 262, 114, 42, 30, "＋", up=printh("O+")),
    btn("b_zero", 14, 148, 130, 36, "零点标定", up=printh("ZERO")),
    btn("b_span", 154, 148, 130, 36, "满度标定", up=printh("SPAN")),
    btn("b_def1", 14, 212, 140, 46, "恢复默认", kind="danger", up=printh("DEF")),
    btn("b_save", 164, 212, 140, 46, "保 存", kind="primary", up=printh("SAVE")),
    btn("b_back1", 314, 212, 146, 46, "返 回", down="page 0"),
]

P2 = [
    pic("p_bg", 2, 0, 0, W, H),
    pic("mark", 0, 14, 98, 120, 4),
    btn("b_pk", 14, 62, 120, 34, "峰 值", up=printh("PK")),
    btn("b_rms", 140, 62, 120, 34, "有效值", up=printh("RMS")),
    btn("b_pp", 266, 62, 120, 34, "峰峰值", up=printh("PP")),
    text("t_avg", 130, 106, 80, 34, 2, C_CYAN, C_PANEL, "16"),
    btn("b_am", 220, 106, 42, 34, "－", up=printh("A-")),
    btn("b_ap", 268, 106, 42, 34, "＋", up=printh("A+")),
    text("t_rate", 130, 144, 80, 34, 2, C_CYAN, C_PANEL, "10"),
    btn("b_rm", 220, 144, 42, 34, "－", up=printh("R-")),
    btn("b_rp", 268, 144, 42, 34, "＋", up=printh("R+")),
    btn("b_def2", 14, 212, 140, 46, "恢复默认", kind="danger", up=printh("DEF")),
    btn("b_save2", 164, 212, 140, 46, "保 存", kind="primary", up=printh("SAVE")),
    btn("b_back2", 314, 212, 146, 46, "返 回", down="page 0"),
]

LAYOUTS = [P0, P1, P2]


# ------------------------------------------------------------------ 主流程
def main():
    global UI_FONT
    parser = argparse.ArgumentParser(description="生成矢量电压表界面示例")
    parser.add_argument("--font-dir", type=Path, required=True, help="含 font0.zi 至 font3.zi 的目录")
    parser.add_argument("--ui-font", required=True, help="支持中文的本地 TTF、OTF 或 TTC 文件")
    args = parser.parse_args()
    UI_FONT = args.ui_font
    try:
        zis = [(args.font_dir / ("font%d.zi" % i)).read_bytes() for i in range(4)]
        font_cn(16)
    except OSError as exc:
        parser.error(str(exc))
    if not all(zis):
        parser.error("字库文件为空")
    os.makedirs(ASSETS, exist_ok=True)
    print("=" * 78)
    print("生成《矢量电压表》串口屏工程（3 页 / 480×272 / 中文烘焙进图）")
    print("=" * 78)

    # ---- 1. 背景与状态胶囊 ----
    bgs = [bg_main(), bg_cal(), bg_set()]
    reg(bgs[0], "bg_main.png")
    reg(bgs[1], "bg_cal.png")
    reg(bgs[2], "bg_set.png")
    for p in LAYOUTS:
        p[0]["pic"] = LAYOUTS.index(p)

    tags = [reg(make_tag(74, 23, GREEN, "运行"), "tag_run.png"),
            reg(make_tag(74, 23, ORANGE, "保持"), "tag_hold.png"),
            reg(make_tag(74, 23, CYAN, "标定"), "tag_cal.png"),
            reg(make_tag(74, 23, ORANGE, "信号弱"), "tag_weak.png"),
            reg(make_tag(74, 23, RED, "过载"), "tag_ovl.png")]
    P0[1]["pic"] = tags[0]          # 初始状态：运行
    mark_idx = reg(make_mark(120, 4), "mark.png")
    P1[1]["pic"] = mark_idx
    P2[1]["pic"] = mark_idx

    # ---- 2. 按钮图（坐标直接取自控件，二者不可能不一致）----
    for pno, layout in enumerate(LAYOUTS):
        for w in layout:
            if w["type"] != TYPE_BTN:
                continue
            rect = (w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"])
            idx = reg(make_button(bgs[pno], rect, w["_label"], w["_kind"]),
                      "p%d_%s.png" % (pno, w["objname"].decode()))
            w["pic"] = w["pic2"] = idx
    print("[素材] %d 张 → %s" % (len(IMAGES), ASSETS))

    # ---- 3. 页面 ----
    pages = [P.build_page(w, page_no=n) for n, w in enumerate(LAYOUTS)]
    for n, pa in enumerate(pages):
        hdr = P.parse_header(pa)
        ok = P.page_checksum(pa) == struct.unpack_from("<I", pa, 0)[0]
        print("[%d.pa] %6d B  控件=%2d  校验=%s" % (n, len(pa), hdr["nobj"], "OK" if ok else "FAIL"))

    # ---- 4. main.HMI（名字表只登记 .zi / .pa；实测 6 个真实工程皆如此）----
    names = [(b"zi", b"%d.zi" % i) for i in range(4)]
    names += [(b"pa", b"%d.pa" % i) for i in range(3)]
    mhmi = build_main_hmi(names)
    print("[main.HMI] %d B，名字表 %d 条（4 字库 + 3 页面）" % (len(mhmi), len(names)))

    # ---- 5. 字库 ----
    print("[字库] 使用 %s 中的 font0..3.zi" % args.font_dir)
    print("       " + "  ".join("%d.zi=%dB" % (i, len(z)) for i, z in enumerate(zis)))

    # ---- 6. Program.s（上电初始化）----
    prog = ("// 矢量电压表 UI 上电初始化\r\n"
            "int sys0=0\r\n"
            "baud=115200\r\n"
            "bkcmd=0\r\n"
            "dim=100\r\n"
            "page 0\r\n").encode("gbk")

    # ---- 7. 容器 ----
    entries = [(b"Program.s", prog, TAG_TEXT), (b"main.HMI", mhmi, TAG_TEXT)]
    for i, z in enumerate(zis):
        entries.append((b"%d.zi" % i, z, TAG_ZI))
    for n, pa in enumerate(pages):
        entries.append((b"%d.pa" % n, pa, len(pa) & 0xFFFFFF00))   # 实测：.pa tag = size & ~0xFF
    for n, p in enumerate(IMAGES):
        i_blob, _, _ = build_i_member(p)
        s_blob, _, _ = build_png_member(p)
        entries.append((b"%d.i" % n, i_blob, TAG_I))
        entries.append((b"%d.is" % n, s_blob, TAG_IS))
        entries.append((b"%d.ib" % n, s_blob, TAG_IB))

    path = os.path.join(OUT, "vvm.HMI")
    with open(path, "wb") as f:
        f.write(build_container(entries))
    print("\n[容器] %s  %.2f MB  %d 个成员"
          % (path, os.path.getsize(path) / 1048576.0, len(entries)))
    ok = selfcheck_container(path)

    # ---- 8. 预览 ----
    for n, layout in enumerate(LAYOUTS):
        img = Image.new("RGB", (W, H), BG)
        for w in layout:
            if w["type"] in (TYPE_PIC, TYPE_BTN):
                src = Image.open(IMAGES[w["pic"]]).convert("RGB").crop((0, 0, w["w"], w["h"]))
                img.paste(src, (w["x"], w["y"]))
        d = ImageDraw.Draw(img)
        for w in layout:
            if w["type"] == TYPE_TXT:
                d.text((w["x"], w["y"] + 1), w["txt"].decode("gbk"),
                       font=font_cn(FONT_PX[w["font"]]), fill=from565(w["pco"]), anchor="lt")
        img.save(os.path.join(OUT, "preview_page%d.png" % n))
    print("[预览] preview_page0/1/2.png")

    write_mcu_header(tags, mark_idx)

    if not ok:
        print("\n容器自检未通过，请勿交付。")
        return 1
    print("\n下一步：上位机打开 vvm.HMI → 确认型号(480×272) → 编译 → 下载到屏。")
    return 0


def write_mcu_header(tags, mark_idx):
    """把屏上的控件名、图片索引、坐标与命令表写成 MCU 侧头文件，避免两边手工同步出错。"""
    names = {0: "RUN", 1: "HOLD", 2: "CAL", 3: "WEAK", 4: "OVERLOAD"}
    lines = [
        "/* 自动生成：scripts/build_vvm.py —— 请勿手改 */",
        "#ifndef UI_PROTO_H",
        "#define UI_PROTO_H",
        "",
        "/* 串口屏：陶晶驰 480x272，USART2 115200 8N1，帧尾 FF FF FF */",
        "",
        "/* --- 图片索引（<控件>.pic=N） --- */",
    ]
    for i, n in names.items():
        lines.append("#define PIC_STATUS_%-10s %du" % (n, tags[i]))
    lines += [
        "#define PIC_MARK                 %du" % mark_idx,
        "",
        "/* --- 页面 --- */",
        "#define PAGE_MAIN                0",
        "#define PAGE_CAL                 1",
        "#define PAGE_SET                 2",
        "",
        "/* --- 主测量页数值控件 --- */",
        "#define OBJ_A_PEAK               \"x0\"      /* font3 48px，单位 mV */",
        "#define OBJ_A_VPP                \"t5\"      /* font0 16px */",
        "#define OBJ_A_VRMS               \"t6\"      /* font0 16px */",
        "#define OBJ_FREQ                 \"x1\"      /* font2 32px，单位 kHz */",
        "#define OBJ_PHASE                \"x2\"      /* font2 32px，单位 度 */",
        "#define OBJ_LEVEL                \"t_lvl\"   /* 电平百分比 */",
        "#define OBJ_TIME                 \"t_time\"  /* HH:MM:SS */",
        "#define OBJ_STATUS               \"st\"      /* 状态胶囊 pic */",
        "",
        "/* --- 标定页数值控件 --- */",
        "#define OBJ_CAL_GAIN             \"t_gain\"",
        "#define OBJ_CAL_OFFSET           \"t_off\"",
        "#define OBJ_CAL_MARK             \"mark\"    /* 选中条：CH0 -> x=14，CH1 -> x=130 */",
        "",
        "/* --- 设置页数值控件 --- */",
        "#define OBJ_SET_AVG              \"t_avg\"",
        "#define OBJ_SET_RATE             \"t_rate\"",
        "#define OBJ_SET_MARK             \"mark\"    /* 峰值 x=14 / 有效值 x=140 / 峰峰值 x=266 */",
        "",
        "/* --- 屏 -> MCU 命令（按钮弹起事件发 ASCII + '\\n'） --- */",
        "#define CMD_CAL                  \"CAL\"",
        "#define CMD_SET                  \"SET\"",
        "#define CMD_HOLD                 \"HOLD\"",
        "#define CMD_TREND                \"TREND\"",
        "#define CMD_BACK                 \"BACK\"",
        "#define CMD_ZERO                 \"ZERO\"",
        "#define CMD_SPAN                 \"SPAN\"",
        "#define CMD_CH0                  \"CH0\"",
        "#define CMD_CH1                  \"CH1\"",
        "#define CMD_GAIN_UP              \"G+\"",
        "#define CMD_GAIN_DOWN            \"G-\"",
        "#define CMD_OFFS_UP              \"O+\"",
        "#define CMD_OFFS_DOWN            \"O-\"",
        "#define CMD_SAVE                 \"SAVE\"",
        "#define CMD_DEFAULT              \"DEF\"",
        "#define CMD_SHOW_PEAK            \"PK\"",
        "#define CMD_SHOW_RMS             \"RMS\"",
        "#define CMD_SHOW_PP              \"PP\"",
        "#define CMD_AVG_UP               \"A+\"",
        "#define CMD_AVG_DOWN             \"A-\"",
        "#define CMD_RATE_UP              \"R+\"",
        "#define CMD_RATE_DOWN            \"R-\"",
        "",
        "#endif /* UI_PROTO_H */",
        "",
    ]
    p = os.path.join(OUT, "ui_proto.h")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print("[MCU头] %s" % p)


if __name__ == "__main__":
    sys.exit(main())
