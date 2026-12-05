#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make a ZI font (.zi) acceptable to the USART HMI editor and to TJC screens.

A .zi that violates any of the three invariants below is NOT rejected loudly:
the editor silently drops the font, substitutes its own default libraries, and
every glyph the original covered renders as a blank / fallback box.  So run
``--check`` on every font before shipping it.

The three invariants (all verified against fonts the editor itself wrote):

1. ``0x24`` (uint32) == this font's OWN character count, i.e. the value at
   ``0x0C``.  ZI version 6 spec calls 0x24 "Actual Number of Characters of the
   subset".  ZiCli writes the count of the whole codepage instead (GB2312 ->
   8273), which does not match the subset and invalidates the font.
2. The internal name must be ``font0``..``font3``.  The editor writes the file
   out as ``font<N>.zi`` and binds it to font slot N by that name; a name such
   as ``0.zi`` leaves the font unlinked ("字库没链接进去").
3. The character record table must be sorted ascending by the STORED uint16
   codepoint, ``record[0] | record[1] << 8``.  The editor and the screen locate
   glyphs by binary search, so an unsorted table silently fails to find them
   (the glyph falls back to record 0 -- typically ``°``).  ZiCli emits records
   in codepage order; for GB2312 that means hanzi come out non-ascending.
   Each record's glyph offset is relative to the table start, so re-sorting the
   records is byte-safe.

Verified layout (v6): 0x04 codepage, 0x05 mode, 0x0C count, 0x10 version,
0x11 header extension length, 0x20 name length, 0x24 subset count, name at
0x2C, character table at ``44 + 0x11``, 10 bytes per record.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

NAME_OFFSET = 0x2C
NAME_LEN_OFFSET = 0x20
COUNT_OFFSET = 0x0C
SUBSET_COUNT_OFFSET = 0x24
VERSION_OFFSET = 0x10
HEADER_EXT_OFFSET = 0x11
RECORD_SIZE = 10


def table_base(raw: bytes) -> int:
    return 44 + raw[HEADER_EXT_OFFSET]


def stored_codepoint(rec: bytes) -> int:
    return rec[0] | (rec[1] << 8)


def read_name(raw: bytes) -> str:
    n = raw[NAME_LEN_OFFSET]
    return raw[NAME_OFFSET:NAME_OFFSET + n].decode("latin1")


def read_records(raw: bytes) -> list[bytes]:
    count = struct.unpack_from("<I", raw, COUNT_OFFSET)[0]
    base = table_base(raw)
    return [bytes(raw[base + RECORD_SIZE * i: base + RECORD_SIZE * i + RECORD_SIZE])
            for i in range(count)]


def inspect(raw: bytes) -> dict:
    count = struct.unpack_from("<I", raw, COUNT_OFFSET)[0]
    version = raw[VERSION_OFFSET]
    recs = read_records(raw)
    cps = [stored_codepoint(r) for r in recs]
    subset = struct.unpack_from("<I", raw, SUBSET_COUNT_OFFSET)[0] if version == 6 else None
    return {
        "size": len(raw),
        "codepage": raw[0x04],
        "mode": raw[0x05],
        "version": version,
        "name": read_name(raw),
        "count": count,
        "subset_count_0x24": subset,
        "table_base": table_base(raw),
        "records_sorted": cps == sorted(cps),
        "first_codepoints": [hex(c) for c in cps[:3]],
        "last_codepoints": [hex(c) for c in cps[-3:]],
    }


def check(raw: bytes) -> list[str]:
    """Return a list of invariant violations (empty means the font is well-formed)."""
    info = inspect(raw)
    problems = []
    if info["version"] == 6 and info["subset_count_0x24"] != info["count"]:
        problems.append("0x24=%s != 0x0C=%d (editor requires the subset's own count)"
                        % (info["subset_count_0x24"], info["count"]))
    if not (len(info["name"]) == 5 and info["name"].startswith("font")
            and info["name"][4].isdigit()):
        problems.append("internal name %r is not font0..font3" % info["name"])
    if not info["records_sorted"]:
        problems.append("character table is not sorted ascending by stored codepoint")
    return problems


def fix(raw: bytes, name: str | None = None) -> bytes:
    raw = bytearray(raw)
    count = struct.unpack_from("<I", raw, COUNT_OFFSET)[0]

    if raw[VERSION_OFFSET] == 6:
        struct.pack_into("<I", raw, SUBSET_COUNT_OFFSET, count)

    if name:
        encoded = name.encode("ascii")
        struct.pack_into("<B", raw, NAME_LEN_OFFSET, len(encoded))
        raw[NAME_OFFSET:NAME_OFFSET + len(encoded)] = encoded

    base = table_base(raw)
    recs = [bytes(raw[base + RECORD_SIZE * i: base + RECORD_SIZE * i + RECORD_SIZE])
            for i in range(count)]
    recs.sort(key=stored_codepoint)
    raw[base:base + RECORD_SIZE * count] = b"".join(recs)
    return bytes(raw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", help=".zi file(s)")
    ap.add_argument("--name", help="rewrite the internal name (font0..font3)")
    ap.add_argument("--check", action="store_true",
                    help="only report invariant violations; never write")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--in-place", action="store_true",
                    help="overwrite the input (default: write <stem>.fixed.zi)")
    args = ap.parse_args()

    results = []
    failed = False
    for path in args.files:
        raw = open(path, "rb").read()
        before = inspect(raw)
        problems = check(raw)

        if args.check:
            results.append({"file": path, "ok": not problems,
                            "problems": problems, "info": before})
            failed = failed or bool(problems)
            continue

        if not problems and not args.name:
            results.append({"file": path, "changed": False, "problems": [],
                            "info": before, "out": path})
            continue

        out = path if args.in_place else os.path.join(
            os.path.dirname(os.path.abspath(path)),
            os.path.splitext(os.path.basename(path))[0] + ".fixed.zi")
        open(out, "wb").write(fix(raw, args.name))
        after = inspect(open(out, "rb").read())
        remaining = check(open(out, "rb").read())
        failed = failed or bool(remaining)
        results.append({"file": path, "out": out, "changed": True,
                        "fixed": problems, "remaining": remaining,
                        "info": after})

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print("== %s" % r["file"])
            i = r["info"]
            print("   size=%d codepage=%d mode=%d ver=%d name=%r count=%d 0x24=%s 表升序=%s"
                  % (i["size"], i["codepage"], i["mode"], i["version"], i["name"],
                     i["count"], i["subset_count_0x24"], i["records_sorted"]))
            if r.get("fixed"):
                print("   已修: %s" % "; ".join(r["fixed"]))
            if r.get("problems"):
                print("   不合规: %s" % "; ".join(r["problems"]))
            if r.get("remaining"):
                print("   !! 仍不合规: %s" % "; ".join(r["remaining"]))
            if r.get("out") and r.get("changed"):
                print("   -> %s" % r["out"])
            if not r.get("problems") and not r.get("remaining") and not r.get("changed"):
                print("   合规，未改动")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
