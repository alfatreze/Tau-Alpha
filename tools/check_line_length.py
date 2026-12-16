#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Line length of the firmware sources (fw2/**/*.c, .h, .inc, .S; fw2/generated/ is tool output and is left out).

The limit is LIMIT = 200 characters. Why 200 and not 120: the tree's convention is one statement or declaration per line with its explanation as a trailing comment,
so lines are long by design. When the check was introduced (B-1314) 22,760 lines were measured: 3,929 exceeded 120, 1,860 exceeded 160, 667 exceeded 200 (2.9%), 128
exceeded 250. 200 is the 97th percentile, still fits a side-by-side diff on a wide screen, and catches the real problem (the 300-500 character lines that nobody reads
to the end) without forcing a mass reformat.

The existing offenders are a baseline (tools/line_length_baseline.json: file -> the number of lines over the limit) that can only shrink: a file may not have more
long lines than its baseline count, and a file not in the baseline may have none. So new and changed code keeps to the limit, and wrapping an old line by hand is
always allowed. After wrapping, run --update to record the lower counts; --update refuses to raise any count or add a file.

Usage: check_line_length.py [--root DIR] [--update]   exit 1 and a list when a file has more long lines than its baseline allows.
"""
import json, sys
from pathlib import Path

LIMIT = 200
SUFFIXES = (".c", ".h", ".inc", ".S")

def counts(root):
    out = {}
    fw2 = root / "fw2"
    for p in sorted(fw2.rglob("*")):
        if p.suffix not in SUFFIXES or not p.is_file() or "generated" in p.relative_to(fw2).parts: continue
        n = sum(1 for line in p.read_text(errors="replace").split("\n") if len(line) > LIMIT)
        if n: out[p.relative_to(root).as_posix()] = n
    return out

def main():
    args = sys.argv[1:]
    root = Path(args[args.index("--root") + 1]) if "--root" in args else Path(__file__).resolve().parents[1]
    base_path = root / "tools/line_length_baseline.json"
    base = json.loads(base_path.read_text())["files"] if base_path.exists() else {}
    now = counts(root)
    over = {f: (n, base.get(f, 0)) for f, n in now.items() if n > base.get(f, 0)}
    if "--update" in args:
        if over:
            for f, (n, b) in sorted(over.items()): print(f"REFUSED: {f} has {n} lines over {LIMIT} (baseline {b}); the baseline only shrinks: wrap them")
            return 1
        doc = {"about": f"Lines over {LIMIT} characters allowed per file (tools/check_line_length.py). Counts only ever go down: wrap lines, then run --update.",
               "limit": LIMIT, "files": dict(sorted(now.items()))}
        base_path.write_text(json.dumps(doc, indent=2) + "\n")
        print(f"check_line_length: baseline written ({sum(now.values())} long lines in {len(now)} files)")
        return 0
    for f, (n, b) in sorted(over.items()):
        print(f"LONG: {f}: {n} lines over {LIMIT} characters, the baseline allows {b}: wrap the new or changed ones")
    shrunk = sum(1 for f, b in base.items() if now.get(f, 0) < b)
    note = f"; {shrunk} file(s) now below their baseline: run --update to record it" if shrunk else ""
    print(f"check_line_length: {'FAIL' if over else 'OK'} ({sum(now.values())} lines over {LIMIT} in {len(now)} files, baseline {sum(base.values())}{note})")
    return 1 if over else 0

if __name__ == "__main__": sys.exit(main())
