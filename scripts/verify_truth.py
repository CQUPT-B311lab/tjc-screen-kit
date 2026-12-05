# -*- coding: utf-8 -*-
"""
自产工程回归。可附加工程路径，逐像素检查该工程的图片（需要 Pillow）。

    python scripts/verify_truth.py [工程.HMI]
"""
import argparse
import hashlib
from pathlib import Path
import struct
import sys

import pa_codec_v5 as P
from tjc_container import TAG_TEXT, build_container, build_main_hmi
from verify_project import check_container, check_main, check_pages

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print("  [%s] %-34s %s" % ("PASS" if ok else "FAIL", name, detail))
    return ok


def test_generated_project():
    # 只在主机上测试编码器。该样例的按钮引用的字库槽没有嵌入项目。
    widgets = [dict(type=0x62, objname=b"b_test", x=10, y=20, w=80, h=40,
                    txt=b"TEST", codesup="printh 54 0A")]
    page = P.build_page(widgets, page_no=0)
    manifest = build_main_hmi([(b"pa", b"0.pa")])
    entries = [(b"Program.s", b"page 0\r\n", TAG_TEXT),
               (b"0.pa", page, len(page) & 0xFFFFFF00),
               (b"main.HMI", manifest, TAG_TEXT)]
    blob = build_container(entries)
    digest = hashlib.sha256(blob).hexdigest()
    expected = "c8997f332340d984673c247b218d5a6e730f01c90a52a9bace00fd96ee87ad56"
    check("自产工程 SHA-256", digest == expected, digest)

    def report(line):
        print("      " + line)

    container_ok, directory = check_container(blob, report)
    members = {name: blob[offset:offset + size] for name, offset, size, _ in directory}
    check("容器与原始成员", container_ok and members == {n: b for n, b, _ in entries})
    check("页面结构和 CRC", check_pages(members, report))
    check("名字表和 main.HMI CRC", check_main(members, directory, report))
    button = dict(P.decode_groups(members[b"0.pa"])[1][1])
    check("按钮名称、文字和释放事件", button.get("objname") == b"b_test"
          and button.get("txt", b"").rstrip(b"\x00") == b"TEST"
          and "codesup-1" in button and "printh 54 0A" in button)


def parse_members(b):
    count = struct.unpack_from("<I", b, 0)[0]
    out = {}
    for i in range(count):
        e = 4 + 28 * i
        off, size, tag = struct.unpack_from("<III", b, e + 16)
        out[b[e:e + 16].rstrip(b"\x00").decode("ascii", "replace")] = (off, size, tag)
    return out


def test_i_members(path):
    print("\n4) .i 屏显图互检（payload[20:] vs PNG 转 RGB565）")
    try:
        from PIL import Image
    except ImportError:
        return check("Pillow", False, "图片互检需要安装 pillow")
    import io
    b = path.read_bytes()
    mem = parse_members(b)
    idx = sorted(int(n[:-2]) for n in mem if n.endswith(".i"))
    if not idx:
        print("  [SKIP] 该工程无图片")
        return

    all_ok = True
    for n in idx:
        off, size, tag = mem["%d.i" % n]
        i_data = b[off:off + size]
        payload = i_data[24:]
        if "%d.is" % n in mem:
            o2, s2, _ = mem["%d.is" % n]
            d = b[o2:o2 + s2]
            p = d.find(b"\x89PNG")
            img = Image.open(io.BytesIO(d[p:])).convert("RGBA")
            W, H = img.size
            px = img.load()
            raw = bytearray()
            for y in range(H):
                for x in range(W):
                    r, g, bl, a = px[x, y]
                    v = 0x0000 if a < 128 else ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (bl >> 3)
                    raw += struct.pack("<H", v)
            match = payload[20:] == bytes(raw)
            all_ok &= match
            print("      图%2d %dx%d .i(%d B tag=0x%08X) RGB565 一致=%s"
                  % (n, W, H, size, tag, match))
        else:
            # 无 .is 时退化为检查 payload 长度自洽
            w, h = struct.unpack_from("<HH", i_data, 12)
            expect = 20 + w * h * 2
            ok = len(payload) == expect
            all_ok &= ok
            print("      图%2d %dx%d .i payload 长度自洽=%s（无 .is 可比对）" % (n, w, h, ok))
    check(".i 全部图片互检", all_ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("project", type=Path, nargs="?", help="额外检查此工程的图片")
    args = parser.parse_args()
    results.clear()
    print("=" * 78)
    print("淘晶驰 .HMI 自产工程回归")
    print("=" * 78)
    test_generated_project()
    if args.project is not None:
        test_i_members(args.project)

    print("\n" + "=" * 78)
    if all(results):
        print("全部通过（%d 项）" % len(results))
        return 0
    print("有失败项：%d/%d" % (results.count(False), len(results)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
