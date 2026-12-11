#!/usr/bin/env python3
"""Write a copy of a file with every line attributed (git blame -w -M -C -C) to a given author replaced by a one-line marker per run.

Used for the in-place HarpMudd replacement (owner decision 2026-12-11): the replacement author gets the file with the HarpMudd-attributed lines
removed, so they never read HarpMudd's text, only the owner's code around the holes, the behavioural contract and the vectors.
The blame method is a lower bound: a line the owner edited later counts as the owner's.

  python3 tools/blank_author_lines.py FILE --author HarpMudd -o OUT [--marker "// [REMOVED run %d: %d lines]"] [--units units.json]

`--units` (optional JSON: {"U1": [[1,61],[146,182]], ...}, 1-based inclusive line ranges of the ORIGINAL file) puts the unit name into the marker of a run that
falls inside a unit. Prints the number of removed and kept lines. The original file is never modified.
"""
import argparse, json, subprocess, sys
from pathlib import Path


def blame_authors(path, cwd=None):
    out = subprocess.run(["git", "blame", "-w", "-M", "-C", "-C", "--line-porcelain", str(path)], capture_output=True, text=True, check=True, cwd=cwd).stdout.split("\n")
    auth, text, a = [], [], None
    for l in out:
        if l.startswith("author "): a = l[7:]
        elif l.startswith("\t"): auth.append(a); text.append(l[1:])
    return auth, text


def blank(auth, text, author, marker, units=None):
    units = units or {}
    def unit_of(i):
        for n, rs in units.items():
            if any(s <= i <= e for s, e in rs): return n
        return ""
    res, i, run, removed = [], 0, 0, 0
    while i < len(auth):
        if auth[i] == author:
            j = i
            while j < len(auth) and auth[j] == author: j += 1
            run += 1; removed += j - i
            res.append(marker % (run, j - i) + (f" ({unit_of(i + 1)})" if unit_of(i + 1) else ""))
            i = j
        else:
            res.append(text[i]); i += 1
    return res, removed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file"); ap.add_argument("--author", default="HarpMudd"); ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--marker", default="// [REMOVED run %d: %d lines]"); ap.add_argument("--units")
    a = ap.parse_args()
    units = json.loads(Path(a.units).read_text()) if a.units else None
    auth, text = blame_authors(a.file)
    res, removed = blank(auth, text, a.author, a.marker, units)
    Path(a.out).write_text("\n".join(res) + "\n")
    print(f"{a.file}: {len(auth)} lines, {removed} removed ({a.author}), {len(auth) - removed} kept, {len(res)} written")


if __name__ == "__main__":
    sys.exit(main())
