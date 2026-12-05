#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TJC / USART HMI serial-screen tool: probe a live panel, upload a .tft, or
monitor what the panel sends back to the MCU.

Requires pyserial (``pip install pyserial``).

Why this exists next to the vendor downloader: the vendor editor's "下载"
dialog handshakes at a hard-coded 9600 baud, so it cannot talk to a panel whose
project sets a different baud (e.g. ``baud=115200`` in Program.s).  The
handshake below is issued at the panel's *current* baud instead, which is what
the bootloader actually expects.

Protocol facts used here (verified against a TJC1060X570_011C):

* Every instruction is ASCII (or a raw byte) terminated by ``FF FF FF``.
* ``connect``      -> ``comok <ver>,<firmware>-0,<model>,<a>,<b>,<uid>,<flash>-0``
* ``sendme``       -> ``0x66 <page_id> FF FF FF``
* ``get dim``      -> ``0x71 <uint32 LE> FF FF FF``
* ``get <obj>.txt``-> ``0x70 <GBK bytes> FF FF FF``
* Upload handshake: ``whmi-wri <total_bytes>,<download_baud>,0`` at the panel's
  current baud, then switch to ``download_baud``.  The bootloader acknowledges
  with a single ``0x05`` after the handshake and again after EVERY 4096-byte
  block.  The stream is strictly sequential.

* One handshake per session.  Verified 2026-10-16 on a TJC1060X570_011C: after
  a transfer finishes, a second ``whmi-wri`` is not acknowledged, so a transfer
  cannot be resumed at a later offset -- an interrupted download must be
  restarted from byte 0.  Splitting a file into two ranges leaves the panel
  running a half-written project (it stops answering until power-cycled), so
  never do it on a panel you care about.

A panel that answers our own bytes back verbatim (at any baud) is not
answering at all -- it is powered down, its TX line is disconnected, or the
adapter's RX is floating.  ``probe`` and ``upload`` detect and report that
explicitly instead of timing out silently.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

try:
    import serial
except ImportError:  # pragma: no cover - environment problem, not logic
    sys.stderr.write("需要 pyserial：pip install pyserial\n")
    raise SystemExit(2)

TERMINATOR = b"\xff\xff\xff"
ACK = b"\x05"
CHUNK_SIZE = 4096
ACK_KINDS = {0x66: "page", 0x70: "string", 0x71: "number", 0x65: "touch_event"}


# --------------------------------------------------------------------------- io
def open_port(port: str, baud: int, timeout_s: float) -> "serial.Serial":
    ser = serial.Serial(port, baud, timeout=timeout_s, write_timeout=timeout_s)
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    return ser


def send(ser, command) -> None:
    if isinstance(command, str):
        command = command.encode("ascii")
    ser.write(command + TERMINATOR)
    ser.flush()


def read_frame(ser, timeout_s: float = 1.0) -> bytes:
    """Read one FF FF FF terminated frame (returns the payload, without it)."""
    deadline = time.monotonic() + timeout_s
    buf = bytearray()
    while time.monotonic() < deadline:
        b = ser.read(1)
        if not b:
            continue
        buf += b
        if buf.endswith(TERMINATOR):
            return bytes(buf[:-3])
    return bytes(buf)


def looks_like_self_echo(sent: bytes, got: bytes) -> bool:
    """True when the panel merely returned our own bytes (panel not answering)."""
    return bool(got) and (sent in got or got.startswith(sent[:4]))


# ----------------------------------------------------------------------- probe
def cmd_probe(args) -> int:
    result = {"port": args.port, "baud": args.baud, "commands": [], "ok": False}
    with open_port(args.port, args.baud, args.timeout_ms / 1000.0) as ser:
        time.sleep(0.2)

        sent = b"connect" + TERMINATOR
        ser.write(sent)
        ser.flush()
        frame = read_frame(ser, args.timeout_ms / 1000.0)
        entry = {"command": "connect", "hex": frame.hex(" "),
                 "text": frame.decode("latin1")}
        if frame.startswith(b"comok"):
            fields = frame.decode("latin1")[len("comok"):].strip().split(",")
            entry.update({"kind": "comok",
                          "firmware": fields[1] if len(fields) > 1 else None,
                          "model": fields[2] if len(fields) > 2 else None,
                          "flash_bytes": int(fields[-1].split("-")[0])
                          if fields and fields[-1].split("-")[0].isdigit() else None})
            result["ok"] = True
        elif looks_like_self_echo(sent, frame):
            entry["kind"] = "self_echo"
            entry["diagnosis"] = ("panel returned our own bytes -> it is not answering. "
                                 "Panel powered off / TX not wired / adapter RX floating. "
                                 "Power-cycle the panel and re-check TX<->RX.")
        result["commands"].append(entry)

        if result["ok"]:
            for cmd in ["sendme", "get dim"] + [f"get {o}" for o in args.get]:
                ser.reset_input_buffer()
                send(ser, cmd)
                frame = read_frame(ser, args.timeout_ms / 1000.0)
                e = {"command": cmd, "hex": frame.hex(" ")}
                if frame and frame[0] in ACK_KINDS:
                    e["kind"] = ACK_KINDS[frame[0]]
                    body = frame[1:]
                    if frame[0] == 0x71 and len(body) >= 4:
                        e["value"] = int.from_bytes(body[:4], "little")
                    elif frame[0] == 0x66:
                        e["value"] = body[0] if body else None
                    else:
                        e["value"] = body.decode("gbk", "replace")
                elif not frame:
                    e["kind"] = "no_response"
                else:
                    e["kind"] = "unexpected"
                    e["text"] = frame.decode("latin1")
                result["commands"].append(e)
    _emit(result, args.json, _format_probe)
    return 0 if result["ok"] else 1


def _format_probe(r: dict) -> None:
    print("端口 %s @ %d" % (r["port"], r["baud"]))
    for c in r["commands"]:
        line = "  %-18s %s" % (c["command"], c.get("kind", "?"))
        if "value" in c:
            line += "  = %r" % (c["value"],)
        if c.get("model"):
            line += "  model=%s firmware=%s flash=%s" % (c["model"], c["firmware"], c["flash_bytes"])
        if c.get("text") and c.get("kind") not in ("comok",):
            line += "  %r" % c["text"]
        print(line)
        if c.get("diagnosis"):
            print("      !! %s" % c["diagnosis"])
    print("结论: %s" % ("联机正常" if r["ok"] else "联机失败"))


def cmd_detect_baud(args) -> int:
    """Scan common bauds for a comok reply -- the panel's baud is not always known."""
    found = []
    for baud in args.bauds:
        try:
            with open_port(args.port, baud, 0.5) as ser:
                time.sleep(0.15)
                sent = b"connect" + TERMINATOR
                ser.write(sent)
                ser.flush()
                frame = read_frame(ser, 0.8)
        except serial.SerialException as exc:
            print("  %8d 打不开: %s" % (baud, exc))
            continue
        tag = ""
        if frame.startswith(b"comok"):
            tag = "  <<<<<< comok"
            found.append(baud)
        elif looks_like_self_echo(sent, frame):
            tag = "  (self-echo: 屏未应答)"
        print("  %8d -> %r%s" % (baud, frame[:80], tag))
    print("comok 出现在: %s" % (found or "（无）"))
    return 0 if found else 1


# ---------------------------------------------------------------------- upload
def cmd_upload(args) -> int:
    payload = open(args.file, "rb").read()
    chunks = (len(payload) + CHUNK_SIZE - 1) // CHUNK_SIZE

    if args.dry_run:
        print(json.dumps({"file": args.file, "size": len(payload), "chunks": chunks,
                          "chunk_size": CHUNK_SIZE, "download_baud": args.download_baud,
                          "estimated_s": len(payload) * 10.0 / args.download_baud},
                         ensure_ascii=False, indent=2))
        return 0

    started = time.monotonic()
    with open_port(args.port, args.baud, args.timeout_ms / 1000.0) as ser:
        time.sleep(0.2)
        chunks_total, sent_total = _handshake_and_stream(
            ser, payload, args.baud, args.download_baud, args.timeout_ms / 1000.0,
            args.prepare, args.prepare_delay_ms, args.prepare_wait_ms,
            args.progress)
        ser.baudrate = args.baud
        time.sleep(0.3)

    result = {"file": args.file, "size": len(payload), "bytes_sent": sent_total,
              "chunks_sent": chunks_total, "chunk_size": CHUNK_SIZE,
              "port": args.port, "initial_baud": args.baud,
              "download_baud": args.download_baud,
              "elapsed_s": round(time.monotonic() - started, 2), "success": True}
    if args.verify:
        result["verify"] = _verify(args.port, args.baud, args.timeout_ms, args.expect_page)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("烧写成功: %d B / %d 块 / %.1f s  (%s @%d -> %d)"
              % (sent_total, chunks_total, result["elapsed_s"], args.port,
                 args.baud, args.download_baud))
        for k, v in (result.get("verify") or {}).items():
            print("  验证 %-16s %s" % (k, v))
    return 0


def _wait_ack(ser, timeout_s: float, label: str, echo_probe: bytes | None = None) -> None:
    deadline = time.monotonic() + timeout_s
    seen = bytearray()
    while time.monotonic() < deadline:
        data = ser.read(1)
        if not data:
            continue
        if data == ACK:
            return
        seen.extend(data)
    if echo_probe and looks_like_self_echo(echo_probe, bytes(seen)):
        raise SystemExit("!! %s 超时：屏把我们的字节原样回送（%r）。屏未应答——多半是断电/未上电，"
                         "或 TX 线没接到适配器 RX。给屏断电重插后重试。" % (label, bytes(seen[:40])))
    raise SystemExit("!! %s 超时；收到 %r。若 connect 能拿到 comok 而运行指令无响应，"
                     "屏可能处于卡死态：断电重插，或用 SD 卡恢复。" % (label, bytes(seen[:40])))


def _handshake_and_stream(ser, payload: bytes, init_baud: int, download_baud: int,
                          timeout_s: float, prepare: bool, delay_ms: int, wait_ms: int,
                          progress: bool) -> tuple[int, int]:
    """Handshake then stream the whole payload; returns (chunks, bytes)."""
    if prepare:
        send(ser, "delay=%d" % delay_ms)
        time.sleep(wait_ms / 1000.0)
        send(ser, b"\x00")
        time.sleep(0.02)
        ser.reset_input_buffer()

    handshake = "whmi-wri %d,%d,0" % (len(payload), download_baud)
    send(ser, handshake)
    time.sleep(0.08)
    if ser.baudrate != download_baud:
        ser.baudrate = download_baud
    time.sleep(0.05)
    _wait_ack(ser, timeout_s, "whmi-wri ack (%d B)" % len(payload),
              echo_probe=handshake.encode())

    chunks_total = 0
    sent_total = 0
    total = (len(payload) + CHUNK_SIZE - 1) // CHUNK_SIZE
    for off in range(0, len(payload), CHUNK_SIZE):
        chunk = payload[off:off + CHUNK_SIZE]
        ser.write(chunk)
        ser.flush()
        _wait_ack(ser, timeout_s, "chunk %d @%d" % (chunks_total, off))
        chunks_total += 1
        sent_total += len(chunk)
        if progress and chunks_total % 25 == 0:
            sys.stderr.write("  %d/%d 块\n" % (chunks_total, total))
    return chunks_total, sent_total


def cmd_rescue(args) -> int:
    """Re-flash a panel whose project is corrupt (app never boots / Data ERROR!).

    A corrupt resource makes the runtime app fail to start, so the panel stops
    using the project's baud and falls back to the firmware default; it may also
    boot-loop, answering ``connect`` only during brief windows.  So: poll
    ``connect`` across candidate bauds, grab the first reply, and immediately
    handshake and stream the file.  A window that opens mid-transfer is
    survivable because chunk writes read their ACK with a generous timeout.
    """
    payload = open(args.file, "rb").read()
    started = time.monotonic()
    bauds = args.bauds
    deadline = time.monotonic() + args.window_s
    attempt = 0

    while time.monotonic() < deadline:
        for baud in bauds:
            attempt += 1
            try:
                ser = open_port(args.port, baud, 0.25)
            except serial.SerialException as exc:
                print("  %d 打不开: %s" % (baud, exc))
                continue
            with ser:
                ser.write(b"connect" + TERMINATOR)
                time.sleep(0.3)
                reply = ser.read(256)
                if b"comok" not in reply:
                    continue
                print("[%.1fs] 第 %d 次尝试在 %d 拿到: %s"
                      % (time.monotonic() - started, attempt, baud, reply[:70]))
                try:
                    chunks, sent = _handshake_and_stream(
                        ser, payload, baud, args.download_baud,
                        args.timeout_ms / 1000.0, True, args.prepare_delay_ms,
                        args.prepare_wait_ms, True)
                except SystemExit as exc:
                    print("   握手/写入失败: %s" % exc)
                    continue
                result = {"port": args.port, "handshake_baud": baud,
                          "file": args.file, "size": len(payload),
                          "bytes_sent": sent, "chunks_sent": chunks,
                          "download_baud": args.download_baud,
                          "elapsed_s": round(time.monotonic() - started, 2),
                          "success": True}
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print("救援烧写成功: %d B / %d 块 / %.1fs（握手波特率 %d）"
                          % (sent, chunks, result["elapsed_s"], baud))
                return 0
    print("在 %d 秒内没能进入下载态（%d 次尝试）。请给屏断电重插，并检查 TX↔RX 接线。"
          % (args.window_s, attempt))
    return 1


def _verify(port: str, baud: int, timeout_ms: int, expect_page: int | None) -> dict:
    out = {}
    with open_port(port, baud, timeout_ms / 1000.0) as ser:
        time.sleep(0.6)
        sent = b"connect" + TERMINATOR
        ser.write(sent)
        ser.flush()
        frame = read_frame(ser, timeout_ms / 1000.0)
        out["connect"] = frame.decode("latin1") if frame.startswith(b"comok") else "失败 %r" % frame
        for cmd, key in (("sendme", "page"), ("get dim", "dim")):
            send(ser, cmd)
            frame = read_frame(ser, timeout_ms / 1000.0)
            if not frame:
                out[key] = "无响应"
            elif frame[0] == 0x66:
                out[key] = frame[1] if len(frame) > 1 else None
            elif frame[0] == 0x71:
                out[key] = int.from_bytes(frame[1:5], "little")
            else:
                out[key] = repr(frame)
        if expect_page is not None and out.get("page") != expect_page:
            out["page_mismatch"] = "期望 page%d，实际 %r" % (expect_page, out.get("page"))
    return out


# ------------------------------------------------------------------- runtime
def _encode(value: str) -> bytes:
    """Panel strings are GBK."""
    return value.encode("gbk", "replace")


def send_attr(ser, path: str, value: str) -> bytes:
    """Write one attribute.  String attributes MUST be quoted.

    ``v_a.txt=123.4`` is silently ignored by the panel; ``v_a.txt="123.4"``
    works.  Numeric attributes (``.val``, ``.bco``, ...) must NOT be quoted.
    """
    if path.endswith(".txt"):
        return _encode('%s="%s"' % (path, value))
    return _encode("%s=%s" % (path, value))


def cmd_set(args) -> int:
    with open_port(args.port, args.baud, args.timeout_ms / 1000.0) as ser:
        time.sleep(0.15)
        payload = send_attr(ser, args.target, args.value)
        ser.write(payload + TERMINATOR)
        ser.flush()
        if args.verify:
            time.sleep(0.3)
            ser.reset_input_buffer()
            send(ser, "get " + args.target)
            frame = read_frame(ser, args.timeout_ms / 1000.0)
            if frame[:1] == b"\x70":
                got = frame[1:].decode("gbk", "replace")
            elif frame[:1] == b"\x71" and len(frame) >= 5:
                got = str(int.from_bytes(frame[1:5], "little"))
            elif not frame:
                got = None
            else:
                got = repr(frame)
            print("写入 %s=%s" % (args.target, args.value))
            print("读回 %s -> %r  %s" % (args.target, got,
                                         "一致" if got == args.value else "!! 不一致"))
            return 0 if got == args.value else 1
        print("已写 %s=%s  (%s)" % (args.target, args.value, payload.decode("gbk", "replace")))
    return 0


def cmd_click(args) -> int:
    """Simulate a touch on an object.

    The panel's instruction is ``click <obj>,<event>`` with a COMMA (a space is
    ignored); ``event 0`` fires the release/up slot, ``1`` the press/down slot.
    Whatever the object's up event prints (``printh``) comes back on the wire,
    so this is also how you verify the screen -> MCU command path.
    """
    event = {"up": "0", "down": "1", "0": "0", "1": "1"}[args.event]
    command = "click %s,%s" % (args.object, event)
    with open_port(args.port, args.baud, args.timeout_ms / 1000.0) as ser:
        time.sleep(0.15)
        ser.reset_input_buffer()
        send(ser, command)
        frame = read_frame(ser, args.timeout_ms / 1000.0)
        print("发送 %s" % command)
        if frame[:1] == b"\x01":
            print("  屏回执 0x01（指令成功）")
            tail = frame[1:]
            if tail:
                print("  对象事件发出: %r" % tail.decode("ascii", "replace"))
        elif not frame:
            print("  无回应 —— 对象名可能不存在（bkcmd=1 时合法指令才会回 0x01）")
        else:
            print("  回应: %r" % frame)
    return 0


def cmd_frame(args) -> int:
    """Push a whole frame of values, wrapped in ref_stop / ref_star.

    This is exactly the sequence the MCU should use: without it, writing fields
    one by one shows visible tearing.  Use it to prototype the MCU refresh path
    before writing any firmware.
    """
    pairs = []
    for item in args.set:
        if "=" not in item:
            raise SystemExit("--set 需要 key=value，收到 %r" % item)
        k, _, v = item.partition("=")
        pairs.append((k, v))
    if not pairs:
        raise SystemExit("至少给一个 --set")

    with open_port(args.port, args.baud, args.timeout_ms / 1000.0) as ser:
        time.sleep(0.15)
        if args.ref:
            send(ser, "ref_stop")
            time.sleep(0.05)
        for k, v in pairs:
            ser.write(send_attr(ser, k, v) + TERMINATOR)
            ser.flush()
            time.sleep(0.02)
        if args.ref:
            send(ser, "ref_star")
        time.sleep(0.3)
        print("已刷新 %d 项%s" % (len(pairs), "（ref_stop/ref_star 包裹）" if args.ref else ""))
        for k, v in pairs:
            print("   %-16s = %s" % (k, v))
    return 0


# --------------------------------------------------------------------- monitor
def cmd_monitor(args) -> int:
    """Print whatever the panel sends unprompted -- e.g. button printh lines."""
    print("监听 %s @ %d，%s（Ctrl+C 结束）" % (args.port, args.baud,
                                             "%.0f 秒后自动结束" % args.seconds if args.seconds else "持续"))
    deadline = time.monotonic() + args.seconds if args.seconds else None
    with open_port(args.port, args.baud, 0.2) as ser:
        buf = bytearray()
        try:
            while deadline is None or time.monotonic() < deadline:
                data = ser.read(256)
                if not data:
                    continue
                buf += data
                while b"\n" in buf:
                    line, _, rest = buf.partition(b"\n")
                    buf = bytearray(rest)
                    line = line.rstrip(b"\xff")
                    print("  %-28r %s" % (bytes(line), line.decode("ascii", "replace")))
        except KeyboardInterrupt:
            pass
        if buf.strip(b"\xff"):
            print("  (残余) %r" % bytes(buf))
    return 0


# ------------------------------------------------------------------------ main
def _emit(result: dict, as_json: bool, formatter) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        formatter(result)


def resolve_port(requested: "str | None") -> str:
    """--port 没给时自动解析 —— 绝不回落到写死的端口号。

    为什么不保留原来的默认值 COM12：写死的号在别的机器上要么不存在（报错看不懂），
    要么**存在但是别的设备** —— 那会把 .tft 烧进错误的板子。宁可报错让人指定。
    """
    if requested:
        return requested
    try:
        from serial.tools import list_ports
    except Exception:  # noqa: BLE001
        raise SystemExit("需要 pyserial：pip install pyserial")
    ports = sorted(list_ports.comports(), key=lambda p: p.device)
    if len(ports) == 1:
        return ports[0].device
    if not ports:
        raise SystemExit("没检测到任何串口 —— 屏的 USB 插好了吗？也可以用 --port COMx 指定")
    listing = "\n".join("  %-8s %s" % (p.device, p.description) for p in ports)
    raise SystemExit("检测到多个串口，请用 --port 指定：\n" + listing)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=None,
                    help="串口号（如 COM3）。不给则自动选 —— 只有一个串口时才自动，多个会列出让你指定")
    ap.add_argument("--baud", type=int, default=115200,
                    help="面板当前波特率（Program.s 里的 baud），默认 115200")
    ap.add_argument("--timeout-ms", type=int, default=3000)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="action", required=True)

    p = sub.add_parser("probe", help="联机并读取页面/亮度/文本对象")
    p.add_argument("--get", action="append", default=["b_hold.txt", "t_state.txt"],
                   help="要读的文本对象名（可重复）")
    p.set_defaults(func=cmd_probe)

    d = sub.add_parser("detect-baud", help="扫描常见波特率找 comok")
    d.add_argument("--bauds", type=int, nargs="*",
                   default=[9600, 19200, 38400, 57600, 115200, 230400, 250000, 460800, 921600])
    d.set_defaults(func=cmd_detect_baud)

    u = sub.add_parser("upload", help="按屏当前波特率烧写 .tft（整文件，不可续传）")
    u.add_argument("file")
    u.add_argument("--download-baud", type=int, default=250000)
    u.add_argument("--dry-run", action="store_true")
    u.add_argument("--no-prepare", dest="prepare", action="store_false", default=True)
    u.add_argument("--prepare-delay-ms", type=int, default=2500)
    u.add_argument("--prepare-wait-ms", type=int, default=1500)
    u.add_argument("--progress", action="store_true")
    u.add_argument("--verify", action="store_true", help="烧完做一轮运行时验证")
    u.add_argument("--expect-page", type=int)
    u.set_defaults(func=cmd_upload)

    m = sub.add_parser("monitor", help="监听屏主动发出的内容（按钮 printh）")
    m.add_argument("--seconds", type=float, default=0)
    m.set_defaults(func=cmd_monitor)

    r = sub.add_parser("rescue", help="工程写坏/屏不应答时，反复抢窗口重烧")
    r.add_argument("file")
    r.add_argument("--bauds", type=int, nargs="*", default=[9600, 115200],
                   help="候选握手波特率（app 起不来时会退回固件默认，常见 9600）")
    r.add_argument("--window-s", type=float, default=300, help="总抢窗口时长")
    r.add_argument("--download-baud", type=int, default=250000)
    r.add_argument("--prepare-delay-ms", type=int, default=2500)
    r.add_argument("--prepare-wait-ms", type=int, default=1500)
    r.set_defaults(func=cmd_rescue)

    st = sub.add_parser("set", help="写一个对象属性（.txt 自动加引号）")
    st.add_argument("target", help="属性路径，例如 v_a.txt 或 v_a.bco")
    st.add_argument("value")
    st.add_argument("--verify", action="store_true", help="写完读回比对")
    st.set_defaults(func=cmd_set)

    f = sub.add_parser("frame", help="按 MCU 的方式整帧刷新（ref_stop/ref_star 包裹）")
    f.add_argument("--set", action="append", default=[], metavar="OBJ=VALUE",
                   help="要刷新的属性，可重复")
    f.add_argument("--no-ref", dest="ref", action="store_false", default=True,
                   help="不加 ref_stop/ref_star")
    f.set_defaults(func=cmd_frame)

    c = sub.add_parser("click", help="模拟点击对象（验证 printh 通路）")
    c.add_argument("object", help="对象名，例如 b_hold")
    c.add_argument("event", choices=["up", "down", "0", "1"], default="up", nargs="?")
    c.set_defaults(func=cmd_click)

    args = ap.parse_args()
    args.port = resolve_port(args.port)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
