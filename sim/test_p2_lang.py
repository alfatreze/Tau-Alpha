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
        r = subprocess.run([str(exe), str(bin_), *keys], capture_output=True, text=True)
        return r.returncode, r.stdout.splitlines()

    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "fw2").rglob("*.[ch]"))
    for table in sorted((ROOT / "strings").glob("*.tsv")):
        rows = gs.read_table(table)
        data = gs.build(rows, blank)
        rc, out = run(data, *[en for en, _ in rows], "NOT IN THE TABLE")
        check("%s: all %d strings read back, an unknown one stays English" % (table.name, len(rows)), rc == 0 and out == ["1"] + [t for _, t in rows] + ["NOT IN THE TABLE"])
        stale = [en for en, _ in rows if '"%s"' % en not in src]
        check("%s: every key is a string in the firmware %s" % (table.name, stale), not stale)
    check("the tables have the same keys", len({tuple(en for en, _ in gs.read_table(t)) for t in (ROOT / "strings").glob("*.tsv")}) == 1)

    data = gs.build([("MENU", "菜单"), ("AUDIO", "音频")], blank)
    for name, bad in (("short", data[:10]), ("magic", b"X" + data[1:]), ("version", data[:4] + b"\2" + data[5:]), ("flipped byte", data[:20] + bytes([data[20] ^ 1]) + data[21:]),
                      ("truncated", data[:-1])):
        rc, out = run(bad, "MENU")
        check("refused (%s), English shown" % name, rc == 0 and out == ["0", "MENU"])
    body = bytearray(data[16:])
    body[4:8] = struct.pack("<I", 0x7FFFFFF0)          # an entry pointing outside the file, with a matching CRC
    rc, out = run(data[:8] + struct.pack("<I", zlib.crc32(bytes(body))) + data[12:16] + bytes(body), "MENU")
    check("refused (entry outside the strings)", rc == 0 and out == ["0", "MENU"])

print("test_p2_lang: %s" % ("PASSED" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
