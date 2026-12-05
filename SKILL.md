---
name: tjc-screen-kit
description: Build and check TJC / USART HMI serial-screen projects with Python, compile them in the official editor, and flash or debug the panel over serial. Use for .HMI generation, .zi font problems, .tft upload, live commands, and MCU integration on TJC panels.
---

# TJC Screen Kit

Resolve `kit.py`, `scripts/`, and `docs/` relative to this file. Run the examples from that directory. Check Python and optional dependencies with `python kit.py doctor`. Use the platform's Python 3 executable if its command name differs.

## Select a workflow

- **Start locally.** Run `python kit.py demo` for the generated regression and a blank-page HMI without extra dependencies. For labels and a button, run `python kit.py demo --font path/to/ascii.zi` with a local editor-compatible font that covers ASCII. See [USAGE.md](USAGE.md).
- **Build or edit a project.** Get the target model and resolution, page and object names, font slots, and MCU commands from the project. Start with `examples/minimal.py` and reuse `scripts/pa_codec_v5.py` and `scripts/tjc_container.py`. Run `python kit.py verify path/to/project.HMI`. For pictures, add `python kit.py regress path/to/project.HMI` with Pillow installed. See [format notes](docs/HMI_FORMAT.md) and [layout rules](docs/ui-layout.md).
- **Fix missing glyphs.** Check the widget font slot and glyph coverage for both static and runtime text. For GB2312 subset ZI v6, use `python scripts/fix_zi_font.py --check path/to/font.zi`. Default repair creates a separate file. See the [ZI contract](docs/zi-font-contract.md).
- **Compile and flash.** Open the `.HMI` in the official Windows editor, select the actual panel model, and compile to `.tft`. Use the editor's output path or `scripts/find_editor_tft.py`. Confirm the intended serial port and panel before writing, close other serial clients, then use `scripts/screen.py upload --verify` with the actual port and baud. A failed transfer restarts from byte zero. See [editor workflow](docs/editor-workflow.md) and [flash and verify](docs/flash-and-verify.md).
- **Debug the live panel or MCU.** List ports with `python -m serial.tools.list_ports`, then use `scripts/screen.py probe`. Use `probe --get`, `set`, `click`, `frame` or `monitor` as appropriate. `scripts/tjc_sim.py` without `--port` prints the sorter scenario commands. Use the [protocol](docs/PROTOCOL.md), [runtime guide](docs/runtime-debug.md), and [MCU notes](docs/mcu-integration.md) when aligning baud, object names, button events and responses.

Report the generated files and the checks performed. Treat software regression, editor compilation, serial verification and panel rendering as distinct results. The shipped regression fingerprints a project produced by this kit. Validate new editor versions or models with a local editor-saved project and a real panel when available.
