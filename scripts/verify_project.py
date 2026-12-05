# -*- coding: utf-8 -*-
"""自检一个生成的 .HMI：容器、页面、名字表、图片四层。

    python scripts/verify_project.py out/vvm/vvm.HMI

对生成的工程检查结构和校验值。发布版的自产样例回归见 verify_truth.py。

退出码 0 = 全部通过，1 = 有问题（可直接接 CI）。

注意：`.pa` 目前**没有** decode→rebuild 的逆函数（pa_codec_v5 只提供正向
build_page），所以这里查的是结构不变量而不是往返。别把这条写成"往返一致"。
"""

import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pa_codec_v5 as P  # noqa: E402
from build_sorter import main_checksum
from tjc_crc import dir_crc

FIRST_MEMBER = 0x700000
DIR_COPY = 0x80000


def parse_dir(blob):
    count = struct.unpack_from("<I", blob, 0)[0]
    entries = []
    for i in range(count):
        base = 4 + 28 * i
        name = blob[base:base + 16].rstrip(b"\x00")
        offset, size, tag = struct.unpack_from("<III", blob, base + 16)
        entries.append((name, offset, size, tag))
    return count, entries


def check_container(blob, report):
    ok = True
    count, entries = parse_dir(blob)
    report("条目数 %d" % count)

    # 1) 目录区副本必须逐字节相同
    copy_len = 4 + 28 * count + 4
    stored_crc = struct.unpack_from("<I", blob, copy_len - 4)[0]
    crc_ok = stored_crc == dir_crc(blob[:copy_len - 4])
    ok &= crc_ok
    report("目录 CRC: %s" % crc_ok)
    same = blob[0:copy_len] == blob[DIR_COPY:DIR_COPY + copy_len]
    ok &= same
    report("目录副本一致: %s" % same)

    # 2) 成员首尾相接，从 FIRST_MEMBER 开始
    pos = FIRST_MEMBER
    contiguous = True
    for name, offset, size, _tag in entries:
        if offset != pos:
            contiguous = False
            report("偏移不连续: %s @0x%X，期望 0x%X" % (name.decode(errors="replace"), offset, pos))
        pos += size
    ok &= contiguous
    report("成员首尾相接: %s" % contiguous)

    # 3) EOF 就是最后一个成员结束处
    eof_ok = pos == len(blob)
    ok &= eof_ok
    report("EOF 对齐: %s (末成员结束 0x%X / 文件 0x%X)" % (eof_ok, pos, len(blob)))

    # 4) 每个成员都在文件范围内
    in_range = all(off + size <= len(blob) for _n, off, size, _t in entries)
    ok &= in_range
    report("成员都在范围内: %s" % in_range)
    return ok, entries


def check_pages(members, report):
    ok = True
    found = 0
    for name, data in members.items():
        if not name.endswith(b".pa"):
            continue
        found += 1
        label = name.decode(errors="replace")
        total = struct.unpack_from("<I", data, 4)[0]
        nobj = struct.unpack_from("<I", data, 0x0C)[0]
        f38 = struct.unpack_from("<I", data, 0x38)[0]

        checks = [
            ("长度字段 == 文件长度", total == len(data)),
            ("尾部 4×NUL", data[-4:] == b"\x00\x00\x00\x00"),
            ("头部校验值", P.page_checksum(data) == struct.unpack_from("<I", data, 0)[0]),
            ("+0x38 == 12×控件数", f38 == 12 * nobj),
        ]
        for label_c, passed in checks:
            ok &= passed
            if not passed:
                report("  %s: %s 失败" % (label, label_c))
    report("页面数 %d，结构%s" % (found, "正常" if ok else "有问题"))
    return ok


def check_main(members, entries, report):
    if b"main.HMI" not in members:
        report("缺少 main.HMI")
        return False
    m = members[b"main.HMI"]
    if len(m) < 0x60:
        report("main.HMI 头部截断")
        return False
    crc_ok = struct.unpack_from("<I", m)[0] == main_checksum(m)
    report("main.HMI CRC: %s" % crc_ok)
    count = struct.unpack_from("<I", m, 0x1C)[0]
    if len(m) != 0x60 + 16 * count:
        report("main.HMI 名字表长度与条目数不符")
        return False
    names = []
    for i in range(count):
        base = 0x60 + 16 * i
        names.append((m[base:base + 8].rstrip(b"\x00"), m[base + 8:base + 16].rstrip(b"\x00")))
    report("名字表 %d 条: %s" % (count, [n[1].decode(errors="replace") for n in names]))

    # 名字表里登记的成员必须真的在容器里
    present = {n for n, _o, _s, _t in entries}
    registered = {n[1] for n in names}
    missing = registered - present
    ok = not missing
    if missing:
        report("名字表登记但容器里没有: %s" % sorted(x.decode(errors="replace") for x in missing))
    report("名字表与容器成员一致: %s" % ok)
    return ok and crc_ok


def check_images(members, report):
    idx = [int(n[:-2]) for n in members if n.endswith(b".i") and n[:-2].isdigit()]
    bad = 0
    for i in sorted(idx):
        ib = members[b"%d.i" % i]
        w, h = struct.unpack_from("<HH", ib, 12)
        want = 24 + 20 + w * h * 2
        if len(ib) != want:
            bad += 1
            report("  %d.i 长度 %d，按 %dx%d 应为 %d" % (i, len(ib), w, h, want))
        isb = members.get(b"%d.is" % i)
        if isb is not None:
            iw, ih = struct.unpack_from("<HH", isb, 12)
            if (w, h) != (iw, ih):
                bad += 1
                report("  %d.i/.is 尺寸不一致 %dx%d vs %dx%d" % (i, w, h, iw, ih))
    report("图片 %d 张，%s" % (len(idx), "一致" if bad == 0 else "%d 处异常" % bad))
    return bad == 0


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python scripts/verify_project.py <file.HMI>")
        return 2
    path = sys.argv[1]
    blob = open(path, "rb").read()

    print("自检 %s  (%d B)" % (os.path.basename(path), len(blob)))
    results = []

    def report(msg):
        print("  " + msg)

    print("\n[容器]")
    ok, entries = check_container(blob, report)
    results.append(ok)

    members = {}
    for name, offset, size, _tag in entries:
        members[name] = blob[offset:offset + size]

    print("\n[页面 .pa]")
    results.append(check_pages(members, report))

    print("\n[main.HMI]")
    results.append(check_main(members, entries, report))

    print("\n[图片]")
    results.append(check_images(members, report))

    ok = all(results)
    print("\n结论：%s" % ("全部通过" if ok else "存在问题"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
