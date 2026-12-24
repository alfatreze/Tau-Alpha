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
