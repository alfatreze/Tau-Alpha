#!/usr/bin/env python3
"""tools/splice_author_runs.py on a throwaway git repo with two authors: the named runs are replaced, other runs and the other author's lines are untouched, a wrong size expectation and an unknown run are refused."""
import json, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
fails = 0
def check(n, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + n); fails += 0 if ok else 1
def git(d, *a, **k): return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True, **k)
with tempfile.TemporaryDirectory() as td:
    d = Path(td); git(d, "init", "-q")
    f = d / "f.sv"
    f.write_text("own1\nown2\n"); git(d, "add", "f.sv"); git(d, "-c", "user.name=Own", "-c", "user.email=o@x", "commit", "-q", "-m", "a")
    f.write_text("own1\nH1\nH2\nown2\nH3\n"); git(d, "add", "f.sv"); git(d, "-c", "user.name=Har", "-c", "user.email=h@x", "commit", "-q", "-m", "b")
    j = d / "r.json"; j.write_text(json.dumps({"1": "N1\nN2\nN3", "2": "M1"}))
    out = d / "o.sv"
    r = subprocess.run([sys.executable, str(ROOT / "tools/splice_author_runs.py"), str(f), "--author", "Har", "--runs", str(j), "--expect", "1:2,2:1", "-o", str(out)], capture_output=True, text=True)
    check("splice succeeds", r.returncode == 0)
    check("runs replaced, own lines kept in order", out.read_text() == "own1\nN1\nN2\nN3\nown2\nM1\n")
    j.write_text(json.dumps({"2": "M1"}))
    r = subprocess.run([sys.executable, str(ROOT / "tools/splice_author_runs.py"), str(f), "--author", "Har", "--runs", str(j), "-o", str(out)], capture_output=True, text=True)
    check("an unlisted run is left alone", r.returncode == 0 and out.read_text() == "own1\nH1\nH2\nown2\nM1\n")
    r = subprocess.run([sys.executable, str(ROOT / "tools/splice_author_runs.py"), str(f), "--author", "Har", "--runs", str(j), "--expect", "2:5", "-o", str(out)], capture_output=True, text=True)
    check("a wrong size expectation is refused", r.returncode != 0)
    j.write_text(json.dumps({"9": "x"}))
    r = subprocess.run([sys.executable, str(ROOT / "tools/splice_author_runs.py"), str(f), "--author", "Har", "--runs", str(j), "-o", str(out)], capture_output=True, text=True)
    check("an unknown run is refused", r.returncode != 0)
print("PASSED" if not fails else "FAILED"); sys.exit(1 if fails else 0)
