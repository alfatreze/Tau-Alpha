#!/usr/bin/env python3
"""Licence header checker and applier (D-L03, docs/research/provenance/RELICENSING_HEADER_POLICY_2026-11-25.md).

  python3 tools/check_licence_headers.py            fail when an owner-authored source file lacks the two header lines
  python3 tools/check_licence_headers.py --apply    insert the header where it is missing (idempotent)
  python3 tools/check_licence_headers.py --report   counts per class

Header (comment syntax by file type), in the first 12 lines:
  SPDX-License-Identifier: Apache-2.0
  Copyright 2026 alfatreze
A file that already carries another SPDX or copyright line is third-party text and is left alone.
Exempt paths and the holder come from docs/legal/licence_registry.json ("hold" = files deliberately left without a header, with a reason).
"""
import fnmatch, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "docs" / "legal" / "licence_registry.json"
SLASH = {".c", ".h", ".cpp", ".hpp", ".sv", ".v", ".vh", ".svh", ".js"}
HASH = {".py", ".sh", ".mk", ".tcl"}
BLOCK = {".S", ".s"}
HEAD_LINES = 12
import re
GENERATED = re.compile(r"^\W*(auto-?generated|generated (by|from|file|with)|this file is (auto-?)?generated|do not edit)", re.I | re.M)


def style(path: str):
    p = Path(path)
    if p.name == "Makefile": return "#"
    if p.suffix in SLASH: return "//"
    if p.suffix in HASH: return "#"
    if p.suffix in BLOCK: return "/*"
    return None


def header(st: str, reg) -> list:
    a, b = f"SPDX-License-Identifier: {reg['spdx']}", f"Copyright {reg['year']} {reg['holder']}"
    return [f"/* {a} */", f"/* {b} */"] if st == "/*" else [f"{st} {a}", f"{st} {b}"]


def load(root=ROOT):
    return json.loads((Path(root) / "docs" / "legal" / "licence_registry.json").read_text())


def tracked(root=ROOT):
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=True).stdout
    return [f for f in out.split("\0") if f]


def exempt(path, reg):
    for e in reg["exempt"] + reg.get("hold", []):
        if fnmatch.fnmatch(path, e["glob"]):
            return e["origin"] if "origin" in e else "hold"
    return None


def classify(path, reg, root=ROOT):
    """-> (class, st). class: no-style | exempt:<origin> | foreign | ok | missing"""
    st = style(path)
    if st is None: return "no-style", None
    ex = exempt(path, reg)
    if ex: return "exempt:" + ex, st
    try:
        lines = (Path(root) / path).read_text(errors="replace").splitlines()[:HEAD_LINES]
    except OSError:
        return "no-style", st
    top = "\n".join(lines)
    has_spdx = f"SPDX-License-Identifier: {reg['spdx']}" in top and f"Copyright {reg['year']} {reg['holder']}" in top
    if has_spdx: return "ok", st                                               # a generator that emits the header makes its output an ordinary file
    if GENERATED.search(top): return "exempt:generated-marker", st            # written by a generator that does not emit it: the generator carries the licence note
    if "SPDX-License-Identifier" in top or "Copyright" in top or "copyright" in top: return "foreign", st
    return "missing", st


def insert(text: str, st: str, hdr: list, path: str) -> str:
    lines = text.split("\n")
    i = 0
    if lines and lines[0].startswith("#!"): i = 1
    if st == "#" and i < len(lines) and "coding" in lines[i][:20] and lines[i].startswith("#"): i += 1
    return "\n".join(lines[:i] + hdr + lines[i:])


def main(argv, root=ROOT):
    reg = load(root)
    res = {}
    for f in tracked(root):
        c, st = classify(f, reg, root)
        res.setdefault(c, []).append((f, st))
    if "--apply" in argv:
        n = 0
        for f, st in res.get("missing", []):
            p = Path(root) / f
            t = p.read_text()
            if f.endswith(".sh") or t.startswith("#!"):
                pass
            p.write_text(insert(t, st, header(st, reg), f)); n += 1
        print(f"header added to {n} files"); return 0
    if "--report" in argv:
        for c in sorted(res): print(f"{c:28} {len(res[c])}")
        return 0
    bad = res.get("missing", [])
    for f, _ in bad[:50]: print(f"check_licence_headers: {f}: no `SPDX-License-Identifier: {reg['spdx']}` / `Copyright {reg['year']} {reg['holder']}` in the first {HEAD_LINES} lines")
    if len(bad) > 50: print(f"... and {len(bad) - 50} more")
    print(f"check_licence_headers: {len(res.get('ok', []))} ok, {len(res.get('foreign', []))} carry their own notice, {sum(len(v) for k, v in res.items() if k.startswith('exempt'))} exempt, {len(bad)} missing")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
