#!/usr/bin/env python3
"""tools/blank_author_lines.py on a throw-away git repo with two authors: HarpMudd's lines (one run in the middle, one at the end) are replaced by one marker per run,
the other author's lines stay byte-identical and in order, the original file is untouched, and the unit name lands in the marker."""
import subprocess, sys, tempfile, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "tools"))
import blank_author_lines as B
fails = 0
def check(n, c, d=""):
    global fails
    print(("ok   " if c else "FAIL ") + n + ("" if c else f"  {d}"))
    if not c: fails += 1
def git(d, *a, **kw): subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, **kw)
with tempfile.TemporaryDirectory() as t:
    d = Path(t); git(d, "init", "-q"); f = d / "x.sv"
    f.write_text("a1\na2\nh1\nh2\nh3\nb1\nh4\n")
    git(d, "add", "x.sv")
    for who, lines in (("Abel Santos", None),):
        git(d, "-c", "user.name=HarpMudd", "-c", "user.email=h@x", "commit", "-qm", "all by H")
    # the owner rewrites a1, a2, b1: they become the owner's lines
    f.write_text("A1\nA2\nh1\nh2\nh3\nB1\nh4\n")
    git(d, "add", "x.sv"); git(d, "-c", "user.name=Abel Santos", "-c", "user.email=a@x", "commit", "-qm", "owner")
    auth, text = B.blame_authors(f, cwd=d)
    check("blame sees both authors", set(auth) == {"HarpMudd", "Abel Santos"}, auth)
    res, removed = B.blank(auth, text, "HarpMudd", "// [REMOVED run %d: %d lines]", {"U1": [[3, 5]]})
    check("two runs removed (3 + 1 lines)", removed == 4, removed)
    check("owner's lines kept in order", [x for x in res if not x.startswith("// [")] == ["A1", "A2", "B1"], res)
    check("one marker per run with the unit name", res[2] == "// [REMOVED run 1: 3 lines] (U1)" and res[4] == "// [REMOVED run 2: 1 lines]", res)
    check("original untouched", f.read_text() == "A1\nA2\nh1\nh2\nh3\nB1\nh4\n")
print("FAILS:", fails); sys.exit(1 if fails else 0)
