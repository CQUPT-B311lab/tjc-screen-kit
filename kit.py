#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tjc-screen-kit 一键入口。

    python kit.py doctor                 环境自检（依赖 / 脚本可导入）
    python kit.py demo [--font 字库.zi] 回归 + 生成最小工程 + 四层自检
    python kit.py build examples/x.py    跑一个生成脚本
    python kit.py verify out/x.HMI       四层自检（容器/页面/名字表/图片）
    python kit.py regress [工程.HMI]    自产工程回归，可附加图片互检

退出码 0 = 通过。
"""

import os
import subprocess
import sys

# Windows 上 PowerShell 管道默认不走 UTF-8，中文输出会变成乱码（实测 doctor 全屏方块）。
# 自己 reconfigure，同时把 PYTHONIOENCODING 写进环境，让 kit.py 派生的子脚本也跟着用 UTF-8。
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable


def run(args):
    print("\n$ " + " ".join(args), flush=True)
    return subprocess.run(args, cwd=ROOT).returncode


def check_python():
    ok = sys.version_info >= (3, 8)
    print("  Python %s %s" % (sys.version.split()[0], "OK" if ok else "需要 3.8+"))
    return ok


def check_files():
    need = [
        ("scripts/pa_codec_v5.py", "页面编解码器"),
        ("scripts/tjc_crc.py", "CRC"),
        ("scripts/build_sorter.py", "容器实现"),
        ("scripts/verify_project.py", "工程自检"),
        ("scripts/verify_truth.py", "自产工程回归"),
        ("examples/minimal.py", "最小示例"),
    ]
    ok = True
    for rel, desc in need:
        exists = os.path.exists(os.path.join(ROOT, rel))
        ok &= exists
        print("  %-44s %s  %s" % (rel, "OK  " if exists else "缺失", desc))
    return ok


def check_imports():
    ok = True
    for mod in ("pa_codec_v5", "tjc_crc", "tjc_container"):
        try:
            code = "import sys; sys.path.insert(0, %r); import %s" % (SCRIPTS, mod)
            subprocess.run([PY, "-c", code], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("  import %-20s OK" % mod)
        except subprocess.CalledProcessError:
            print("  import %-20s 失败" % mod)
            ok = False
    return ok


def check_optional():
    """PIL / pyserial 只在特定步骤需要，缺了不影响"生成 .HMI"。"""
    for mod, note in (("PIL", "画素材、解 .i 为 PNG、出预览图"),
                      ("serial", "tjc_sim / screen.py 连屏")):
        try:
            __import__(mod)
            print("  %-8s 已安装  (%s)" % (mod, note))
        except ImportError:
            print("  %-8s 未安装  (%s —— 用不到可以忽略)" % (mod, note))


def cmd_doctor() -> int:
    print("=== 环境 ===")
    ok = check_python()
    print("\n=== 脚本 ===")
    ok &= check_files()
    print("\n=== 可导入 ===")
    ok &= check_imports()
    print("\n=== 可选依赖 ===")
    check_optional()
    print("\n结论：%s" % ("可以开工" if ok else "缺东西，先补齐上面的缺失项"))
    return 0 if ok else 1


def cmd_demo(args) -> int:
    rc = run([PY, "scripts/verify_truth.py"])
    if rc != 0:
        print("\n自产工程回归失败。")
        return rc
    rc = run([PY, "examples/minimal.py"] + args)
    if rc != 0:
        return rc
    return run([PY, "scripts/verify_project.py", "out/minimal.HMI"])


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    rest = sys.argv[2:]

    if cmd == "doctor":
        return cmd_doctor()
    if cmd == "demo":
        return cmd_demo(rest)
    if cmd == "regress":
        return run([PY, "scripts/verify_truth.py"] + rest)
    if cmd == "verify":
        if not rest:
            print("用法: python kit.py verify <file.HMI>")
            return 2
        return run([PY, "scripts/verify_project.py"] + rest)
    if cmd == "build":
        if not rest:
            print("用法: python kit.py build examples/minimal.py")
            return 2
        return run([PY] + rest)

    print("未知命令 %r\n" % cmd)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
