#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Build the exact screen preview: the player's own screens (fw2/ui, fw2/gfx, fw2/art, the fonts, icons and themes) compiled to WebAssembly over a software model of the drawing engine.

  python3 tools/screens/build.py              writes tools/screens/out/screens.wasm and screens.json (the SHA-256 of every source it was built from)
  python3 tools/screens/build.py --check      exit 1 when a source changed since the committed module was built; with the same compiler it also rebuilds and compares the bytes

It is the picture of the Pocket's own screen (P2_WIDE=0, 400 x 360), not the docked one.
The firmware sources are compiled unchanged, with one exception that is checked: the tag buffer is read through the uncached alias 0xC0000000, which only exists on the Pocket, so art.c and mpreset_host.c
are compiled from a copy in which that constant is 0, and lang.c keeps its file in an array instead of a fixed PSRAM address (the build stops when it does not find each exactly once)."""
import hashlib, json, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools")); import toolchain
OUT = HERE / "out"
UI = "views nowplaying browser_view settings_view meterlist_view meterlist_thumb grid_view fullscreen_view halcyon_view controls_view help_view chapters_view configure_view theme theme_file themeedit_view lyrics_host lang appearance helios xfade meter_winamp_bars"
SOURCES = ["fw2/ui/%s.c" % n for n in UI.split()] + ["fw2/gfx/gfx.c", "fw2/gfx/font.c", "fw2/gfx/icon.c", "fw2/gfx/cjk.c", "fw2/gfx/scroll.c", "fw2/generated/icon_data.c", "fw2/generated/font_data.c", "fw2/aout/halcyon.c",
           "fw2/diagnostics/about_page.c", "fw2/transport/browser.c", "fw2/art/art.c", "fw2/art/mpreset_host.c", "tools/screens/engine.c", "tools/screens/rv32.c", "tools/screens/packs.c", "tools/screens/app.c"]
ALIASED = {"fw2/art/art.c": ("0xC0000000u", "0u"), "fw2/art/mpreset_host.c": ("0xC0000000u", "0u"), "fw2/ui/lang.c": ("(uint8_t *)(uintptr_t)LANG_AT", "host_lang")}
FLAGS = ["--target=wasm32", "-O2", "-nostdlib", "-ffreestanding", "-fno-builtin", "-w", "-DP2_HOST=1", "-DP2_PACKS=1", "-DP2_WIDE=0", "-DP2_DIAG=0", "-DP2_FLAC=1", "-DTAU_LPC_FW=1", "-DP2_SAVE_PROBE=0",
         "-I" + str(ROOT / "fw2/cores"), "-include", str(HERE / "host_pre.h")]


def sha(b): return hashlib.sha256(b).hexdigest()


def tools():
    t = toolchain.wasm_tools()
    if not t: sys.exit("no WebAssembly toolchain: brew install llvm lld, or set WASM_CLANG and WASM_LD")
    return t


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: sys.exit("%s\n%s" % (" ".join(cmd[-3:]), r.stderr))
    return r.stdout


def compile_all(td):
    clang, ld = tools(); deps = {"src/fpga/core/font_ram.v"}
    star = re.findall(r"mem\[\s*(\d+)\] = 32'h([0-9A-F]{8})", (ROOT / "src/fpga/core/font_ram.v").read_text()); star = [w for i, w in star if 6112 <= int(i) < 6144]
    if len(star) != 32: sys.exit("font_ram.v: the favorites star is not where it was")
    (Path(td) / "star.inc").write_text(", ".join("0x%su" % w for w in star) + "\n")
    def one(s):
        src, extra = ROOT / s, []
        if s in ALIASED:
            t = src.read_text()
            if t.count(ALIASED[s][0]) != 1: sys.exit("%s: %s is no longer there exactly once" % (s, ALIASED[s][0]))
            src = Path(td) / Path(s).name; src.write_text(re.sub(r'#include "(?!/)([^"]+)"', lambda m: '#include "%s"' % (ROOT / s).parent.joinpath(m.group(1)).resolve(), t.replace(*ALIASED[s])))
        o = Path(td) / (s.replace("/", "_") + ".o")
        run([clang] + FLAGS + extra + ["-I", td, "-MMD", "-MF", str(o) + ".d", "-c", "-o", str(o), str(src)])
        names = [x.replace("\\ ", " ") for x in re.split(r"(?<!\\)\s+", (Path(str(o) + ".d").read_text().replace("\\\n", " ").split(": ", 1)[1]).strip())]
        return o, {s} | {str(Path(n).resolve().relative_to(ROOT)) for n in names if n and Path(n).resolve().is_relative_to(ROOT)}
    with ThreadPoolExecutor(8) as ex: res = list(ex.map(one, SOURCES))
    for _, d in res: deps |= d
    w = Path(td) / "screens.wasm"
    run([ld, "--no-entry", "--strip-all", "--gc-sections", "-z", "stack-size=262144", "-o", str(w)] + [str(o) for o, _ in res])
    return w.read_bytes(), sorted(deps)


def main():
    meta_p, wasm_p = OUT / "screens.json", OUT / "screens.wasm"
    version = toolchain.clang_version(tools()[0]) if toolchain.wasm_tools() else ""
    if "--check" in sys.argv:
        meta = json.loads(meta_p.read_text())
        bad = [s for s, h in meta["sources"].items() if not (ROOT / s).exists() or sha((ROOT / s).read_bytes()) != h]
        if sha(wasm_p.read_bytes()) != meta["wasm_sha256"]: bad.append("screens.wasm's own checksum")
        if bad: print("STALE: rebuild with tools/screens/build.py; changed: " + ", ".join(bad)); return 1
        if version and version == meta["clang"]:
            with tempfile.TemporaryDirectory() as td: wasm, _ = compile_all(td)
            if wasm != wasm_p.read_bytes(): print("screens.wasm differs from a fresh build"); return 1
        print("screens.wasm is current (%d B, %d sources)" % (len(wasm_p.read_bytes()), len(meta["sources"]))); return 0
    with tempfile.TemporaryDirectory() as td: wasm, deps = compile_all(td)
    OUT.mkdir(exist_ok=True); wasm_p.write_bytes(wasm)
    meta_p.write_text(json.dumps({"about": "The player's own screens as WebAssembly, built by tools/screens/build.py", "wasm_sha256": sha(wasm), "bytes": len(wasm), "clang": version, "sources": {s: sha((ROOT / s).read_bytes()) for s in deps}}, indent=1) + "\n")
    print("wrote tools/screens/out/screens.wasm (%d B, %d sources)" % (len(wasm), len(deps))); return 0


if __name__ == "__main__": sys.exit(main())
