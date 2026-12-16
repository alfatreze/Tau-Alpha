#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The mutant catalogue (sim/mutants/*.mut, applied by sim/mutate.py) still fits the sources it mutates:
  * every .mut file parses, names a source that exists, and no two files claim the same source and family;
  * every edit's find text occurs EXACTLY ONCE in its source and the edits of one mutant do not overlap, so a refactor of a
    source can never silently disable a mutant (it turns this test red instead);
  * every mutant changes the source;
  * the shipping sources carry no mutant hooks any more (no BUG / AOUT_BUG / TONE_BUG macro in fw2/ or the sim/ harnesses);
  * apply() refuses a find text that is missing or ambiguous (red: the guard itself works)."""
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate
fails = 0
def check(name, ok, info=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("  " + str(info) if info and not ok else ""))
    fails += 0 if ok else 1

cat, errs, seen, n = [], [], set(), 0
for p in sorted(mutate.MUT_DIR.glob("*.mut")):
    try: c = mutate.parse(p)
    except mutate.MutantError as e: errs.append(str(e)); continue
    cat.append(c)
    key = (c["file"], c["macro"])
    if key in seen: errs.append("%s: %s %s claimed twice" % (p.name, *key))
    seen.add(key)
    if not (ROOT / c["file"]).is_file(): errs.append("%s: no source %s" % (p.name, c["file"])); continue
    text = (ROOT / c["file"]).read_text()
    for k, mu in sorted(c["mutants"].items()):
        n += 1
        try:
            if mutate.apply(text, mu["edits"], "%s %d" % (c["file"], k)) == text: errs.append("%s mutant %d changes nothing" % (c["file"], k))
        except mutate.MutantError as e: errs.append(str(e))
check("%d mutant files parse and name existing sources, one file per source and family" % len(cat), not [e for e in errs if "occurs" not in e and "nothing" not in e] and len(cat) > 40, errs)
check("every one of the %d mutants applies: each find text occurs exactly once in its source, no overlaps, and the source changes" % n, not errs and n >= 190, errs)
hook = re.compile(r"#\s*(if|ifdef|ifndef|elif)\b.*\b(AOUT_|TONE_)?BUG\b|\b(AOUT_|TONE_)?BUG\s*[=!]=|#\s*define\s+(AOUT_|TONE_)?BUG\b")
left = ["%s:%d" % (f.relative_to(ROOT), i + 1) for f in sorted(list((ROOT / "fw2").rglob("*.[ch]")) + list((ROOT / "sim").glob("*.[ch]")))
        for i, l in enumerate(f.read_text(errors="replace").splitlines()) if hook.search(l)]
check("no mutant hooks (BUG / AOUT_BUG / TONE_BUG) in fw2/ or the sim/ harnesses", not left, left[:10])
red = []
for f, why in (("no such text anywhere", "missing"), ("}\n", "ambiguous")):
    try: mutate.apply("int a;\n}\n}\n", [(f, "x")]); red.append(why)
    except mutate.MutantError: pass
check("red: apply() refuses a missing and an ambiguous find text", not red, red)
print("PASSED" if not fails else "%d FAILED" % fails); sys.exit(1 if fails else 0)
