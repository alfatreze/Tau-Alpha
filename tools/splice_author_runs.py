#!/usr/bin/env python3
"""Replace whole runs of lines attributed (git blame -w -M -C -C) to one author with new text, run by run.

Used for the in-place HarpMudd replacement (docs/research/HARPMUDD_REPLACEMENT_PLAN_TALOS_2026-12-11.md). Run numbers are those printed by tools/blank_author_lines.py on the SAME file
state (the blanked view the replacement author saw). Replacement JSON: {"12": "text", ...}; a run not listed is left alone. The tool never prints the text it removes.

  python3 tools/splice_author_runs.py FILE --author HarpMudd --runs OUT_U2.json --expect 12:1,13:6,14:1,15:22 -o OUT
`--expect` (run:lines, comma separated) checks the size of each run to be replaced, so a stale run number cannot replace the wrong lines.
"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blank_author_lines import blame_authors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file"); ap.add_argument("--author", default="HarpMudd"); ap.add_argument("--runs", required=True); ap.add_argument("--expect"); ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    repl = {int(k): v for k, v in json.loads(Path(a.runs).read_text()).items()}
    exp = dict((int(x.split(":")[0]), int(x.split(":")[1])) for x in a.expect.split(",")) if a.expect else {}
    auth, text = blame_authors(Path(a.file).resolve(), cwd=str(Path(a.file).resolve().parent))
    res, i, run, done = [], 0, 0, set()
    while i < len(auth):
        if auth[i] == a.author:
            j = i
            while j < len(auth) and auth[j] == a.author: j += 1
            run += 1
            if run in repl:
                if run in exp and exp[run] != j - i: sys.exit(f"run {run}: expected {exp[run]} lines, found {j - i}")
                res.extend(repl[run].rstrip("\n").split("\n")); done.add(run)
            else:
                res.extend(text[i:j])
            i = j
        else:
            res.append(text[i]); i += 1
    missing = set(repl) - done
    if missing: sys.exit(f"runs not found: {sorted(missing)}")
    Path(a.out).write_text("\n".join(res) + "\n")
    print(f"{a.file}: replaced runs {sorted(done)}; {len(auth)} -> {len(res)} lines")


if __name__ == "__main__":
    sys.exit(main())
