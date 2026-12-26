#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Language files: the builder (tools/gen_strings.py), the firmware reader (fw2/cores/lang_core.h) and the tables in strings/."""
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_strings as gs  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


def blank(chars):
    return {ord(c): [[0] * 16 for _ in range(16)] for c in chars}


with tempfile.TemporaryDirectory() as td:
    exe, bin_ = Path(td) / "h", Path(td) / "l.bin"
    subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                    str(ROOT / "sim/p2_lang_harness.c"), "-o", str(exe)], check=True)

    def run(data, *keys):
        bin_.write_bytes(data)
        r = subprocess.run([str(exe), str(bin_), *keys], capture_output=True)
        return r.returncode, r.stdout.splitlines()

    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "fw2").rglob("*.[ch]"))
    limits = gs.read_limits()
    stale = [en for en in limits if '"%s"' % en not in src and not en.startswith("ACCENT ")]
    check("every string of strings/limits.txt is in the firmware %s" % stale, not stale)
    # the other way round: a capital-letter text of the player (not the diagnostic pages) or a Help / CONTROLS line that has no entry is a text somebody forgot to translate
    KEPT = {  # names, tags and file markers that stay as they are in every language
        "NOTO SANS", "FLAC", "MONO", "STEREO", "DEFAULT", "ALFATREZE", "PRST", "METR", "THEM", "FLAC ", "TUSR", "TAMZEN", "TAMZEN BOLD", "GROTESK SEMIBOLD", "GROTESK BOLD", "MY THEME 1", "TPRI", "TPRS",
        "ENGLISH", "DEUTSCH", "ITALIANO", "NEDERLANDS", "SVENSKA", "DANSK", "NORSK", "SUOMI",                                   # each language in itself
        "GREY", "ORANGE", "YELLOW", "KIWI", "TEAL", "INDIGO", "GRAPE", "PINK", "BERRY", "GLOW", "CLASSIC GB", "CLEAR", "SILVER", "GOLD", "SUPREME",        # theme names
        "FLAT", "WARM", "SPEECH", "LOW VOLUME", "SMOOTH", "A/B: OFF",                                                            # EQ preset names, the A/B tag
        "LOUD", "BRIGHT", "NOISE", "CREST", "HITS", "WATERFALL NEEDS ITS PACK", "CHLADNI UNAVAILABLE", "LAYERED WAVE UNAVAILABLE",      # inside a meter's own picture
        "COLD IMAGE FAILED E00", "TAU-COLD.BIN MISSING OR WRONG BUILD" }                                                          # shown before any language file can load
    lost = []
    for p in sorted((ROOT / "fw2").rglob("*.[ch]")):
        if {"diagnostics", "generated", "decode"} & set(p.relative_to(ROOT).parts) or p.name in ("counters_core.h", "replaygain.h", "platform.c", "suite_core.h"): continue
        code = re.sub(r"/\*.*?\*/|//[^\n]*|^\s*#[^\n]*", "", p.read_text(encoding="utf-8"), flags=re.S | re.M)
        texts = re.findall(r'"((?:[^"\\\n]|\\.)*)"', code)
        lost += ["%s: %s" % (p.name, t) for t in texts if re.search("[A-Z]{4}", t) and not re.search("[a-z]", t) and t not in limits and t not in KEPT and "GITHUB.COM" not in t and "ABCDEF" not in t and "\\0" not in t]
        if p.name == "help_core.h": lost += [t for t in re.findall(r'HS_(?:TEXT|DIM), "([^"\\]+)"', code) if re.search("[a-z]{3}", t) and t not in limits and "tools/" not in t and t != "  --library" and "docs/" not in t]
    check("every text the player draws has an entry in strings/limits.txt %s" % lost[:40], not lost)
    tables = sorted((ROOT / "strings").glob("*.tsv"))
    check("the twelve languages have a table", [t.stem for t in tables] == sorted("ja zh fr de es it pt nl sv da no fi".split()))
    for table in tables:
        rows = gs.read_table(table)
        bad = gs.check(rows, limits)
        check("%s: complete, nothing too wide %s" % (table.name, bad[:3]), not bad)
        data = gs.build(rows, blank)
        rc, out = run(data, *[en for en, _ in rows], "NOT IN THE TABLE")
        chars = sorted({c for _, t in rows for c in t if ord(c) > 0xFF})
        index = {c: i for i, c in enumerate(chars)}
        check("%s: all %d strings read back in the screen encoding, an unknown one stays English" % (table.name, len(rows)),
              rc == 0 and out == [b"1"] + [gs.encode(t, index) for _, t in rows] + [b"NOT IN THE TABLE"])
    check("a key that is not listed and a too wide translation are refused", len(gs.check([("MENU", "X" * 99), ("NOPE", "A")], {"MENU": 40})) == 2)

    data = gs.build([("MENU", "菜单"), ("AUDIO", "音频")], blank)
    for name, bad in (("short", data[:10]), ("magic", b"X" + data[1:]), ("version", data[:4] + b"\2" + data[5:]), ("flipped byte", data[:20] + bytes([data[20] ^ 1]) + data[21:]),
                      ("truncated", data[:-1])):
        rc, out = run(bad, "MENU")
        check("refused (%s), English shown" % name, rc == 0 and out == [b"0", b"MENU"])
    body = bytearray(data[16:])
    body[4:8] = struct.pack("<I", 0x7FFFFFF0)          # an entry pointing outside the file, with a matching CRC
    rc, out = run(data[:8] + struct.pack("<I", zlib.crc32(bytes(body))) + data[12:16] + bytes(body), "MENU")
    check("refused (entry outside the strings)", rc == 0 and out == [b"0", b"MENU"])

print("test_p2_lang: %s" % ("PASSED" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
