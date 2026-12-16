#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/check_line_length.py on synthetic trees: lines at the limit pass; a new long line fails (in a new file and in a file at its baseline); wrapping is always
allowed and --update records the lower count; --update refuses to raise a count or add a file; generated/ is not checked; and the real tree passes."""
import json, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_line_length as cll
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
def tree(files, base=None):
    d = Path(tempfile.mkdtemp())
    for rel, body in files.items():
        p = d / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body)
    if base is not None: (d / "tools").mkdir(exist_ok=True); (d / "tools/line_length_baseline.json").write_text(json.dumps({"files": base}))
    return d
def rc(d, *extra): return subprocess.run([sys.executable, str(ROOT / "tools/check_line_length.py"), "--root", str(d), *extra], capture_output=True, text=True).returncode
L = cll.LIMIT
ok_line, long_line = "x" * L + "\n", "y" * (L + 1) + "\n"
check("a line of exactly the limit passes", rc(tree({"fw2/a/a.c": ok_line * 3}, {})) == 0)
check("a new file with one long line fails", rc(tree({"fw2/a/a.c": ok_line + long_line}, {})) == 1)
check("a file at its baseline passes", rc(tree({"fw2/a/a.c": long_line * 2}, {"fw2/a/a.c": 2})) == 0)
check("one more long line than the baseline fails", rc(tree({"fw2/a/a.c": long_line * 3}, {"fw2/a/a.c": 2})) == 1)
check("fewer long lines than the baseline passes", rc(tree({"fw2/a/a.c": long_line}, {"fw2/a/a.c": 2})) == 0)
check("fw2/generated/ is not checked", rc(tree({"fw2/generated/g.c": long_line * 5}, {})) == 0)
check("other suffixes are not checked", rc(tree({"fw2/a/notes.txt": long_line}, {})) == 0)
d = tree({"fw2/a/a.c": long_line}, {"fw2/a/a.c": 2})
check("--update after wrapping succeeds", rc(d, "--update") == 0 and json.loads((d / "tools/line_length_baseline.json").read_text())["files"] == {"fw2/a/a.c": 1})
d = tree({"fw2/a/a.c": long_line * 3}, {"fw2/a/a.c": 2})
check("--update refuses to raise a count", rc(d, "--update") == 1 and json.loads((d / "tools/line_length_baseline.json").read_text())["files"] == {"fw2/a/a.c": 2})
d = tree({"fw2/a/a.c": long_line, "fw2/b/b.c": long_line}, {"fw2/a/a.c": 1})
check("--update refuses to add a file", rc(d, "--update") == 1)
check("the real tree passes", subprocess.run([sys.executable, str(ROOT / "tools/check_line_length.py")], capture_output=True).returncode == 0)
print("PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
