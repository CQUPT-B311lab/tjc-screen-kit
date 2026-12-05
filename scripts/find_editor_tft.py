#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Locate the .tft the USART HMI editor just compiled.

The vendor editor's "编译" (Build) button does NOT write the .tft next to the
.HMI.  It writes it into a per-session work directory keyed by a timestamp:

    %APPDATA%\\USART HMI\\work\\a-<yyyyMMddHHmmss><ms>\\output\\<project>.tft

Knowing that path is what makes a code-generated .HMI usable at all: generate
the .HMI, click 编译 once in the editor, then pick the .tft up from here and
flash it over serial (see ``screen.py upload``).

Because the directory name is a timestamp, the newest ``output/*.tft`` is the
freshest build.  ``--wait`` polls for one to appear, so it can be run right
after triggering a compile.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path


def work_root() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "USART HMI" / "work"


def find(root: Path, name: str | None, newer_than_s: float | None) -> list[dict]:
    now = time.time()
    hits = []
    for path in root.glob("*/output/*.tft"):
        try:
            st = path.stat()
        except OSError:
            continue
        if name and name.lower() not in path.name.lower():
            continue
        if newer_than_s is not None and now - st.st_mtime > newer_than_s:
            continue
        hits.append({"path": str(path), "name": path.name, "size": st.st_size,
                     "mtime": st.st_mtime, "work_dir": str(path.parent.parent),
                     "sha256": _sha256(path)})
    hits.sort(key=lambda h: h["mtime"], reverse=True)
    return hits


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="override the editor work root")
    ap.add_argument("--name", help="substring of the project name, e.g. VVM_UI_1024")
    ap.add_argument("--newer-than", type=float, metavar="SECONDS",
                    help="only builds modified within the last N seconds")
    ap.add_argument("--wait", type=float, default=0, metavar="SECONDS",
                    help="poll until a match appears (use right after clicking 编译)")
    ap.add_argument("--copy-to", metavar="DIR", help="copy the newest match there")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = Path(args.root) if args.root else work_root()
    if not root.is_dir():
        sys.stderr.write("找不到编辑器工作目录: %s\n" % root)
        return 2

    deadline = time.monotonic() + args.wait
    hits: list[dict] = []
    while True:
        hits = find(root, args.name, args.newer_than)
        if hits or time.monotonic() >= deadline:
            break
        time.sleep(1.0)

    if not hits:
        empty = not any(root.iterdir()) if root.is_dir() else True
        sys.stderr.write("在 %s 下没找到匹配的 .tft\n" % root)
        if empty:
            sys.stderr.write("  工作目录是空的 —— 编辑器退出时会清空自己的 work 目录，"
                             "所以编译产物只在编辑器运行期间存在。\n"
                             "  保持编辑器打开（点一次「编译」），或编译后立刻 --copy-to 保存出来。\n")
        else:
            sys.stderr.write("  目录非空但无匹配；去掉 --name 看看有哪些，或先在编辑器里点一次「编译」。\n")
        return 1

    copied = None
    if args.copy_to:
        dest_dir = Path(args.copy_to)
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied = dest_dir / hits[0]["name"]
        shutil.copy2(hits[0]["path"], copied)

    if args.json:
        print(json.dumps({"root": str(root), "matches": hits,
                          "copied_to": str(copied) if copied else None},
                         ensure_ascii=False, indent=2))
        return 0

    print("编辑器工作目录: %s" % root)
    for h in hits[:10]:
        print("  %s  %12d B  %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(h["mtime"])),
                                    h["size"], h["path"]))
        print("      sha256=%s" % h["sha256"])
    if len(hits) > 10:
        print("  ...共 %d 个匹配" % len(hits))
    if copied:
        print("\n已拷贝 -> %s" % copied)
    return 0


if __name__ == "__main__":
    sys.exit(main())
