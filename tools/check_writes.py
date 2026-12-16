#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""One writer module per shared variable (rule P2 of docs/specs/reference/PLAYER_V2_SPEC.md section 3): a non-const object declared `extern` in a header of module M
(and defined at file scope in a .c file of module M, or, for a link-script symbol, declared in M's header) may be assigned only by
files of M. Every other module reads it, or changes it through a function (or a static inline function in M's own header) that M
provides. Usage: check_writes.py [fw2-dir]  (default ../fw2); exit 1 and a list of violations if the rule is broken; --list prints every shared object and its writers.

What counts as a write (text, after comments and string literals are removed): `X = ...`, a compound assignment (`X += ...`, `X |= ...`, ...), `X++`, `++X`, `X--`, `--X`, the
same on an element or member (`X[i].f = ...`, `X.a.b++`, `X->f = ...`), and `memset`/`memcpy`/`memmove` with X as the destination.

Limits (a simple, honest static check, not a compiler):
* a write through a pointer obtained elsewhere (`uint32_t *p = &X; *p = 1;`, or `&X` passed to a function that writes it) is not seen;
* a macro that expands to a write is seen only where the macro's own text is (in the module that defines the macro);
* a local variable or parameter with the same name as a shared object hides it: a file that declares such a local is skipped for that name (reported with --list);
* `extern const ...` objects are read-only by construction and are not listed; a pointer declared `extern const T *p` is treated the same (the pointer itself could be
  re-pointed: none exists in fw2);
* only headers declare shared objects: an `extern` inside a .c file is refused by tools/check_deps.py.
"""
import re, sys
from pathlib import Path

# A recorded exception names the object, the writing module and the reason. Keep it empty if you can.
EXCEPTIONS = {}

def strip(text):
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)
    return re.sub(r"'(?:\\.|[^'\\\n])*'", "''", text)

def split_top(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{": depth += 1
        elif ch in ")]}": depth -= 1
        if ch == "," and depth == 0: out.append(cur); cur = ""
        else: cur += ch
    out.append(cur)
    return out

def extern_objects(text):
    """The names of the non-const objects a header declares extern."""
    names = []
    for m in re.finditer(r"(?m)^\s*extern\s+([^;{}]*);", text):
        decl = m.group(1)
        if decl.startswith('"'): continue                          # extern "C"
        fp = re.search(r"\(\s*\*\s*(\w+)\s*\)", decl)
        if fp: names.append(fp.group(1)); continue                 # a function pointer object
        if "(" in decl: continue                                   # a function
        if re.match(r"\s*(volatile\s+)?const\b", decl): continue   # read-only by construction
        for p in split_top(decl):
            p = re.sub(r"=.*$", "", p, flags=re.S)
            p = re.sub(r"\[[^\]]*\]", "", p).strip()
            w = re.findall(r"\w+", p)
            if w: names.append(w[-1])
    return names

def module_of(path, root):
    rel = path.relative_to(root)
    return rel.parts[0] if len(rel.parts) > 1 else None

POST = r"(?:\s*\[[^\]\n]*\]|\s*\.\s*\w+|\s*->\s*\w+)*"
def write_re(n):
    return re.compile(r"(?<![\w.>])(?:" + n + POST + r"\s*(?:<<=|>>=|[-+*/%&|^]?=(?!=)|\+\+|--)|(?:\+\+|--)\s*" + n + r"\b|\b(?:memset|memcpy|memmove)\s*\(\s*\(?\s*(?:\w+\s*\*\s*\)\s*)?&?\s*" + n + r"\b)")

TYPES = r"(?:uint8_t|uint16_t|uint32_t|uint64_t|int8_t|int16_t|int32_t|int64_t|int|char|unsigned|signed|long|short|float|double|size_t|\w+_t|struct\s+\w+)"
def shadows(text, n):
    """A local or parameter of the same name hides the shared object in this file: an indented declaration line (`uint32_t a, mp, b;`) or a parameter (`(T *n,`)."""
    for line in text.splitlines():
        if "extern" in line: continue
        if re.search(r"(?:^\s+|[{;]\s*)(?:static\s+)?(?:const\s+)?(?:volatile\s+)?" + TYPES + r"\b[^;]*?[\s*,]" + n + r"\s*(?:[,;=\[)])", line): return True
        if re.search(r"[(,]\s*(?:const\s+)?" + TYPES + r"[\s*]+(?:const\s+)?" + n + r"\s*[,)\[]", line): return True
    return False

def definitions(texts, root):
    """name -> the module of the .c/.inc file that defines it at file scope (column 0, not extern)."""
    out = {}
    for f, t in texts.items():
        if f.suffix not in (".c", ".inc"): continue
        mod = module_of(f, root)
        for line in t.splitlines():
            if not line or line[0] in " \t#}" or line.startswith(("extern", "static", "typedef", "return")) or "(" in line.split("=")[0]: continue
            decl = line.split(";")[0]
            for part in split_top(re.sub(r"=[^,]*", "", decl)):
                w = re.findall(r"\w+", re.sub(r"\[[^\]]*\]", "", part))
                if len(w) >= 1: out.setdefault(w[-1], mod)
    return out

def scan(root):
    files = [f for f in sorted(root.rglob("*")) if f.suffix in (".c", ".h", ".inc") and f.is_file() and module_of(f, root) not in (None, "generated")]
    texts = {f: strip(f.read_text()) for f in files}
    defs = definitions(texts, root)
    owner = {}
    for h in files:
        if h.suffix != ".h": continue
        for n in extern_objects(texts[h]):
            owner.setdefault(n, (defs.get(n, module_of(h, root)), h.relative_to(root).as_posix()))   # the defining module; a link-script symbol has none: the header's
    viol, writers, skipped = [], {}, []
    for n, (mod, hdr) in sorted(owner.items()):
        rx = write_re(re.escape(n))
        for f in files:
            t = texts[f]
            if n not in t: continue
            fm = module_of(f, root)
            hits = [t.count("\n", 0, m.start()) + 1 for m in rx.finditer(t)]
            if not hits: continue
            if fm != mod and shadows(t, n): skipped.append(f"{f.relative_to(root)}: a local '{n}' hides the shared one"); continue
            writers.setdefault(n, set()).add(fm)
            if fm != mod and (n, fm) not in EXCEPTIONS:
                for ln in hits: viol.append(f"{f.relative_to(root)}:{ln}: writes '{n}', which {mod} owns ({hdr}); use a function of {mod}")
    return owner, writers, viol, skipped

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0]) if args else Path(__file__).resolve().parents[1] / "fw2"
    owner, writers, viol, skipped = scan(root)
    if "--list" in sys.argv:
        for n, (mod, hdr) in sorted(owner.items()): print(f"{n:28s} owner {mod:12s} ({hdr}) written by: {', '.join(sorted(writers.get(n, ()))) or '-'}")
        for s in skipped: print("skipped:", s)
    for v in viol: print("VIOLATION:", v)
    print(f"check_writes: {'FAIL' if viol else 'OK'} ({len(owner)} shared objects)")
    return 1 if viol else 0

if __name__ == "__main__": sys.exit(main())
