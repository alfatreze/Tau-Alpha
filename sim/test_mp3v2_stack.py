#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-20: the static stack bound of the Mera decode call chain (contract M-104; tools/mp3v2/stack_bound.py).

  * every decoder function has a compiler stack-usage entry and it is "static" (no alloca, no variable-length array);
  * the call graph from the linked code has no indirect call and no recursion (else the bound would be unknown);
  * the bound of each root (mp3v2_decode_frame, mp3v2_init, mp3v2_reset) is reported against the plan's 1.5 KB gate (a miss prints GATE MISSED: an owner item,
    as test_p2_mp3v2_build.py does for the heap gap; a bound that GROWS past the recorded one fails, so a new stack array cannot slip in);
  * red: a copy with a variable-length array is caught (not static); a copy with a 2 KB array in back_end puts the frame call's worst path through back_end (the graph
    reaches the back end); a copy whose back end calls the frame call again is caught as recursion."""
import shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import stack_bound as S
RECORDED = {"mp3v2_decode_frame": 2096, "mp3v2_init": 480, "mp3v2_reset": 464}   # WP-20 (B-1198); lower it when the bound improves
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)), flush=True)
    if not ok: fails += 1


def copy_with(path, a, b):
    td = Path(tempfile.mkdtemp(prefix="mera_stack_"))
    for d in ("fw2/decode", "fw2/cores", "fw2/platform", "fw"):
        shutil.copytree(ROOT / d, td / d)
    p = td / path; s = p.read_text(); assert a in s, a
    p.write_text(s.replace(a, b, 1))
    return td


b = S.bound()
check("every decoder function's frame is static (no alloca, no VLA)", not b["not_static"], b["not_static"])
check("no unknown edge: no indirect call, no recursion, every function has a frame entry", not b["unknown"], b["unknown"])
for r, (n, path) in b["roots"].items():
    print("     %s: %d B via %s" % (r, n, " -> ".join("%s(%d)" % (f, b["frames"].get(f, 0)) for f in path)))
    check("%s: bound %d B does not grow past the recorded %d B" % (r, n, RECORDED[r]), n <= RECORDED[r], n)
    if n > S.GATE: print("     GATE MISSED (owner item): %s stack bound %d B > %d B (plan section 1) by %d B" % (r, n, S.GATE, n - S.GATE))
    else: print("     gate met: %s %d B <= %d B" % (r, n, S.GATE))

BE = "    PROF_START;\n    mp3v2_granule_t *gr = st_gr(st);"
t = copy_with("fw2/decode/mp3v2/front_c.c", "    uint32_t c;\n    g->nch = (uint8_t)nch;", "    uint32_t c;\n    volatile uint8_t vla[nch + 1u]; vla[0] = 0;\n    g->nch = (uint8_t)nch;")
check("red: a variable-length array is reported (not static)", "mp3v2_fc_mark_zero" in S.bound(t)["not_static"])
t = copy_with("fw2/decode/mp3v2/mp3v2_decode.c", BE, "    PROF_START;\n    volatile int32_t big[512]; big[nch] = 0;\n    mp3v2_granule_t *gr = st_gr(st);")
bb, bpath = S.bound(t)["roots"]["mp3v2_decode_frame"]
check("red: a 2 KB array in back_end moves the frame call's worst path through back_end, >= its frame + 2 KB (%d -> %d via %s)" % (b["roots"]["mp3v2_decode_frame"][0], bb, "/".join(bpath)),
      bb > b["roots"]["mp3v2_decode_frame"][0] and "back_end" in bpath and bb >= b["frames"]["mp3v2_decode_frame"] + 2048)
t = copy_with("fw2/decode/mp3v2/mp3v2_decode.c", BE, "    PROF_START;\n    if (nch == 7u) (void)mp3v2_decode_frame(st, 0, 0, 0, pcm, 0);\n    mp3v2_granule_t *gr = st_gr(st);")
u = S.bound(t)["unknown"]
check("red: recursion through the frame call is reported", any("recursion" in x for x in u), u)
print("FAILED %d" % fails if fails else "all ok")
sys.exit(1 if fails else 0)
