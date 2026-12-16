#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mutants for the red-then-green host tests, kept out of the shipping sources.

A host test proves it can catch a fault by building a mutant of the code under test and checking that the mutant FAILS.
The mutants live in sim/mutants/*.mut, one file per source:

    file: fw2/cores/ramp_core.h      the source the mutants edit
    macro: BUG                       the mutant family (a test asks for "BUG 3"; aout.c and tone.c have their own)
    === mutant 3: what it breaks
    <<< find
    ...exact lines of the source...
    >>> replace
    ...the mutated lines...

A mutant may have several find/replace edits. Every find text must occur EXACTLY ONCE in the source, so a refactor of the
source can never silently disable a mutant: apply() raises, and sim/test_mutants_integrity.py checks every mutant.

argv(cmd, n) turns a host compile command into the command that builds mutant n: it copies fw2/ and the sim/ sources
into a scratch tree, applies mutant n of every source in that translation unit (the files `cc -M` lists), and points
the command's inputs at the copy. That is what the old `-DBUG=n` did, without hooks in the firmware.

  python3 sim/mutate.py SOURCE ID [-o OUT]       write the mutated source (stdout by default)
  python3 sim/mutate.py --list                    list every mutant
"""
import atexit, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import toolchain                                # noqa: E402  (a working SDKROOT for the native compiler, B-985)
MUT_DIR = ROOT / "sim" / "mutants"
MARK = re.compile(r"^(=== mutant (\d+)(?::\s*(.*))?|<<< find|>>> replace)$")


class MutantError(Exception):
    pass


def parse(path):
    """-> {"file": rel path, "macro": name, "mutants": {id: {"what": str, "edits": [(find, replace), ...]}}}"""
    head, muts, cur, edit, buf = {}, {}, None, None, None
    for ln in Path(path).read_text().splitlines(True):
        m = MARK.match(ln.rstrip("\n"))
        if m:
            if buf is not None: edit.append("".join(buf))
            if m.group(2):
                n = int(m.group(2))
                if n in muts: raise MutantError("%s: mutant %d twice" % (path, n))
                cur = muts[n] = {"what": m.group(3) or "", "edits": []}; edit = buf = None
            elif ln.startswith("<<<"):
                if cur is None: raise MutantError("%s: an edit outside a mutant" % path)
                edit = []; cur["edits"].append(edit); buf = []
            else:
                if edit is None or len(edit) != 1: raise MutantError("%s: '>>> replace' without its find" % path)
                buf = []
            continue
        if buf is not None: buf.append(ln)
        elif cur is None and not ln.startswith("#") and ":" in ln:
            k, v = ln.split(":", 1); head[k.strip()] = v.strip()
    if buf is not None: edit.append("".join(buf))
    for n, mu in muts.items():
        if not mu["edits"] or any(len(e) != 2 for e in mu["edits"]): raise MutantError("%s: mutant %d is incomplete" % (path, n))
        mu["edits"] = [tuple(e) for e in mu["edits"]]
    if "file" not in head: raise MutantError("%s: no 'file:' line" % path)
    return {"file": head["file"], "macro": head.get("macro", "BUG"), "mutants": muts}


def catalogue():
    return [parse(p) for p in sorted(MUT_DIR.glob("*.mut"))]


def apply(text, edits, where="source"):
    """the text with every edit applied; each find must occur exactly once in the ORIGINAL text, edits must not overlap"""
    spans = []
    for f, r in edits:
        n = text.count(f)
        if n != 1: raise MutantError("%s: a mutant's find text occurs %d times (must be exactly once):\n%s" % (where, n, f))
        s = text.index(f); spans.append((s, s + len(f), r))
    spans.sort(); out, p = [], 0
    for s, e, r in spans:
        if s < p: raise MutantError("%s: two edits of one mutant overlap" % where)
        out += [text[p:s], r]; p = e
    return "".join(out) + text[p:]


def mutated(src, n, macro="BUG"):
    """the text of source src (path) with mutant n applied"""
    rel = str(Path(src).resolve().relative_to(ROOT))
    for c in catalogue():
        if c["file"] == rel and c["macro"] == macro:
            if n not in c["mutants"]: raise MutantError("%s has no %s mutant %d" % (rel, macro, n))
            return apply((ROOT / rel).read_text(), c["mutants"][n]["edits"], "%s %s %d" % (rel, macro, n))
    raise MutantError("no mutants for %s" % rel)


def _inputs(cmd):
    """the compile command without its output, for `cc -M`"""
    out, skip = [], False
    for a in cmd:
        if skip: skip = False; continue
        if a == "-o": skip = True; continue
        if a.startswith(("-l", "-L")): continue                  # linker inputs (-Werror would refuse them unused)
        out.append(a)
    return out


def _deps(cmd, env=None):
    r = subprocess.run(_inputs(cmd) + ["-M"], capture_output=True, text=True, env=env or toolchain.host_env())
    if r.returncode: raise MutantError("cc -M failed:\n" + r.stderr)
    toks = r.stdout.replace("\\\n", " ").replace("\\ ", "\0").split()             # make syntax: a space in a path is "\ "
    return {os.path.realpath(t.replace("\0", " ")) for t in toks if not t.endswith(":")}


_MIRRORS = []


def _cleanup():
    for d in _MIRRORS: shutil.rmtree(d, ignore_errors=True)


atexit.register(_cleanup)


def _mirror():
    """a scratch root: fw2/ and the sim/ sources copied, every other top-level entry linked"""
    d = Path(tempfile.mkdtemp(prefix="tau_mutant_")); _MIRRORS.append(d)
    shutil.copytree(ROOT / "fw2", d / "fw2", symlinks=True)
    shutil.copytree(ROOT / "sim", d / "sim", symlinks=True,
                    ignore=lambda p, names: [x for x in names if os.path.isfile(os.path.join(p, x)) and not x.endswith((".c", ".h", ".inc"))])
    for e in ROOT.iterdir():
        if e.name not in ("fw2", "sim", ".git"): os.symlink(e, d / e.name)
    return d


def _remap(cmd, root):
    out, after_o = [], False
    for a in cmd:
        if after_o: out.append(a); after_o = False; continue
        if a == "-o": out.append(a); after_o = True; continue
        for pre in ("", "-I", "-iquote", "-include"):
            if a == pre + str(ROOT): a = pre + str(root); break
            for top in ("fw2", "sim"):
                base = pre + str(ROOT / top)
                if a == base or a.startswith(base + os.sep):
                    a = pre + str(root / top) + a[len(base):]
        out.append(a)
    return out


def argv(cmd, n, macro="BUG", env=None):
    """the compile command `cmd` (a list, without -D<macro>) turned into the build of mutant n: mutant n of every source of
    family `macro` that this translation unit includes is applied in a scratch copy of the tree. n = 0: cmd unchanged."""
    if not n: return list(cmd)
    deps = _deps(cmd, env)
    hits = [c for c in catalogue() if c["macro"] == macro and n in c["mutants"] and os.path.realpath(ROOT / c["file"]) in deps]
    if not hits: raise MutantError("no source in this build has %s mutant %d (project sources: %s)" % (macro, n, sorted(d for d in deps if d.startswith(str(ROOT)))))
    root = _mirror()
    for c in hits:
        (root / c["file"]).write_text(apply((ROOT / c["file"]).read_text(), c["mutants"][n]["edits"], "%s %s %d" % (c["file"], macro, n)))
    new = _remap(cmd, root)
    got = _deps(new, env)
    for c in hits:
        if os.path.realpath(root / c["file"]) not in got: raise MutantError("the mutated %s is not the one compiled" % c["file"])
    if any(p.startswith(str(ROOT) + os.sep) and p.endswith(tuple(c["file"] for c in hits)) for p in got):
        raise MutantError("the build still reaches an unmutated copy of a mutated source")
    log = os.environ.get("TAU_MUTANT_LOG")
    if log:
        with open(log, "a") as f: f.write("%s=%d %s\n" % (macro, n, " ".join(c["file"] for c in hits)))
    return new


def texts(rels, n, macro="BUG"):
    """{rel: text} for sources a test copies into its own tree, with mutant n applied to every one that has it (what
    -Dmacro=n did to that tree); raises if none of them has mutant n. n = 0: the sources as they are."""
    out, hit = {}, []
    by_file = {c["file"]: c for c in catalogue() if c["macro"] == macro}
    for rel in rels:
        text = (ROOT / rel).read_text(); c = by_file.get(rel)
        if n and c and n in c["mutants"]:
            text = apply(text, c["mutants"][n]["edits"], "%s %s %d" % (rel, macro, n)); hit.append(rel)
        out[rel] = text
    if n and not hit: raise MutantError("none of these sources has %s mutant %d" % (macro, n))
    if n and os.environ.get("TAU_MUTANT_LOG"):
        with open(os.environ["TAU_MUTANT_LOG"], "a") as f: f.write("%s=%d %s\n" % (macro, n, " ".join(hit)))
    return out


def main(a):
    if a[:1] == ["--list"]:
        for c in catalogue():
            for n, mu in sorted(c["mutants"].items()): print("%-36s %-8s %3d  %s" % (c["file"], c["macro"], n, mu["what"]))
        return 0
    if len(a) < 2: print(__doc__); return 2
    macro = "BUG"
    if "--macro" in a: i = a.index("--macro"); macro = a[i + 1]; del a[i:i + 2]
    text = mutated(a[0], int(a[1]), macro)
    if "-o" in a: Path(a[a.index("-o") + 1]).write_text(text)
    else: sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
