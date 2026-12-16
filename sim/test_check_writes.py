#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/check_writes.py on synthetic fw2 trees: the owner writing its own shared variable passes; another module assigning it (plain, compound, ++/--, a member,
an element, memset) fails; reading it, a static inline setter in the owner's header, a const object and a local of the same name pass; and the real fw2/ tree passes."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
def tree(files):
    d = Path(tempfile.mkdtemp())
    for rel, body in files.items():
        p = d / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body)
    return d
def rc(d): return subprocess.run([sys.executable, str(ROOT / "tools/check_writes.py"), str(d)], capture_output=True, text=True).returncode
H = ('#include <stdint.h>\ntypedef struct { uint32_t a, b[4]; } st_t;\nextern uint32_t cnt, arr[4];   /* the owner writes */\nextern st_t st;\n'
     'extern const uint32_t ro;\nstatic inline void cnt_set(uint32_t v) { cnt = v; }\n')
base = {"stream/s.h": H, "stream/s.c": '#include "s.h"\nuint32_t cnt, arr[4];\nst_t st;\nconst uint32_t ro = 1;\nvoid s_tick(void) { cnt++; arr[1] = 2; st.a += 3; st.b[2] = 4; }\n',
        "app/m.c": '#include "../stream/s.h"\nuint32_t m(void) { cnt_set(5); return cnt + arr[0] + st.a + (cnt == 3u) + ro; }\n'}
check("the owner writes, the other module reads and uses the owner's inline setter: passes", rc(tree(base)) == 0)
for what, stmt in (("a plain assignment", "cnt = 1;"), ("a compound assignment", "cnt |= 1u;"), ("a post-increment", "cnt++;"), ("a pre-decrement", "--cnt;"),
                   ("an element", "arr[2] = 9;"), ("a member", "st.a = 1;"), ("a member's element", "st.b[1] += 2;"), ("a shift-assignment", "cnt <<= 1;"),
                   ("memset of the object", "memset(&st, 0, sizeof st);")):
    b = dict(base); b["app/m.c"] += "void w(void) { %s }\n" % stmt
    check("another module writing it fails: %s" % what, rc(tree(b)) == 1)
b = dict(base); b["app/m.c"] += "void w(void) { uint32_t q = cnt; (void)q; if (cnt == 2u || cnt != 3u || cnt >= 4u || cnt <= 5u) {} }\n"; check("comparisons are reads, not writes", rc(tree(b)) == 0)
b = dict(base); b["app/m.c"] += "void w(void) { uint32_t a = 0, cnt = 2; cnt++; (void)a; }\n";   check("a local of the same name hides the shared one (not a write to it)", rc(tree(b)) == 0)
b = dict(base); b["app/m.c"] += "/* cnt = 4; */\n// cnt = 5;\n";                                   check("a write inside a comment is not a write", rc(tree(b)) == 0)
b = dict(base); b["stream/s.h"] += "extern const uint32_t *const rop;\n"; b["app/m.c"] += "void w(void) { uint32_t x; x = 1; (void)x; }\n"; check("const objects are not listed", rc(tree(b)) == 0)
check("the real fw2/ tree passes", subprocess.run([sys.executable, str(ROOT / "tools/check_writes.py")], capture_output=True).returncode == 0)
print("PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
