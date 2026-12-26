#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The user playlists (fw2/cores/uplist_core.h): every edit gives the bytes that tools/user_state.py builds from the same operations on plain lists; limits and damaged sections.
Mutants must be caught."""
import random, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain
import user_state as us

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:300]) if (extra and not ok) else ""))
    if not ok: fails += 1


def build(d, bug):
    exe = d / f"h{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-o", str(exe),
                                    str(ROOT / "sim/p2_uplist_harness.c")], bug), env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe


def run(exe, cmds):
    o = subprocess.run([str(exe)], input="\n".join(cmds) + "\n", capture_output=True, text=True)
    out = []
    for ln in o.stdout.splitlines():
        a, name = ln.split(" [", 1)
        f = a.split(" ")
        out.append((int(f[0]), bytes.fromhex(f[1]), int(f[2]), name[:-1]))
    return out if len(out) == len(cmds) else [(-99, b"", 0, o.stderr[-200:])] * len(cmds)


class Model:
    def __init__(self): self.lists, self.next = [], 1
    def size(self, extra=0): return 4 + sum(4 + len(n) + 6 * len(k) for n, k in self.lists) + extra

    def do(self, c):
        """-> (command line, the return value the core must give)"""
        L = self.lists
        if c[0] == "c":
            name = c[1][:31]
            if len(L) >= 32 or self.size(4 + len(name)) > us.PLST_GROW: return f"c {c[1]}", -1
            L.append([name, []]); self.next += 1
            return f"c {c[1]}", len(L) - 1
        i = c[1]
        if c[0] == "r":
            name = c[2][:31]
            ok = i < len(L) and self.size(len(name) - len(L[i][0])) <= us.PLST_GROW
            if ok: L[i][0] = name
            return f"r {i} {c[2]}", int(ok)
        if c[0] == "d":
            ok = i < len(L)
            if ok: del L[i]
            return f"d {i}", int(ok)
        if c[0] == "a":
            ok = i < len(L) and len(L[i][1]) < 300 and self.size(6) <= us.PLST_GROW
            if ok: L[i][1].append(c[2])
            return f"a {i} {c[2]:x}", int(ok)
        k = c[2]
        if c[0] == "x":
            ok = i < len(L) and k < len(L[i][1])
            if ok: del L[i][1][k]
            return f"x {i} {k}", int(ok)
        j = k + (1 if c[3] else -1)
        if i < len(L) and k < len(L[i][1]) and 0 <= j < len(L[i][1]):
            L[i][1][k], L[i][1][j] = L[i][1][j], L[i][1][k]
            return f"m {i} {k} {c[3]}", j
        return f"m {i} {k} {c[3]}", k


def random_ops(rng, n):
    names = ["Road", "a", "Late night", "x" * 40, "Mix 2", "Ünder"]
    ops = []
    for _ in range(n):
        kind = rng.choice("ccraaaaaaaaaxmmd")
        i = rng.randrange(0, 4)
        ops.append(("c", rng.choice(names[:-1])) if kind == "c" else ("r", i, rng.choice(names[:-1])) if kind == "r" else ("d", i) if kind == "d" else
                   ("a", i, rng.getrandbits(48)) if kind == "a" else ("x", i, rng.randrange(0, 6)) if kind == "x" else ("m", i, rng.randrange(0, 6), rng.randrange(0, 2)))
    return ops


def agrees(exe, ops):
    m = Model(); cmds, want = [], []
    for c in ops:
        line, ret = m.do(c)
        cmds.append(line); want.append((ret, us.plst_pack(m.lists, m.next), f"Playlist {m.next}"))
    got = run(exe, cmds)
    for n, ((ret, data, name), g) in enumerate(zip(want, got)):
        if (g[0], g[1], g[2], g[3]) != (ret, data, 1, name): return False, (n, cmds[n], g[0], ret, g[1][:40].hex(), data[:40].hex())
    return True, m


def results(exe):
    r = {}
    ok, info = agrees(exe, random_ops(random.Random(1), 600))
    r["600 random edits give the reference's bytes and return values"] = ok
    ok, m = agrees(exe, [("c", "full")] + [("a", 0, k) for k in range(302)] + [("x", 0, 0), ("a", 0, 7)])
    r["a playlist holds 300 tracks, then refuses"] = ok and len(m.lists[0][1]) == 300
    ok, m = agrees(exe, [("c", f"list {i}") for i in range(34)])
    r["32 playlists, then refuses"] = ok and len(m.lists) == 32
    fill = [("c", f"l{i}") for i in range(6)] + [("a", i, i * 1000 + k) for i in range(6) for k in range(300)]
    ok, m = agrees(exe, fill + [("r", 0, "a much longer name than before"), ("c", "more")])
    total = sum(len(k) for _n, k in m.lists)
    r["the section's room is the limit: about 1,500 tracks, and nothing is written past it"] = ok and 1480 < total < 1600 and m.size() <= us.PLST_GROW
    good = us.plst_pack([("Road", [1, 2])], 2)
    bad = [good[:-1], good + b"\0", b"\x02" + good[1:], good[:1] + b"\x02" + good[2:], good[:4] + b"\x00" + good[5:], good[:6] + b"\xff\x00" + good[8:], b""]
    got = run(exe, ["v " + good.hex()] + ["v " + b.hex() for b in bad])
    r["a good section is accepted, damaged ones are not"] = [g[0] for g in got] == [1] + [0] * len(bad)
    r["the reference reads its own bytes back and refuses the damaged ones"] = us.plst_unpack(good) == ([("Road", [1, 2])], 2) and all(_refuses(b) for b in bad[:-1])
    return r


def _refuses(b):
    try: us.plst_unpack(b)
    except Exception: return True
    return False


with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    for name, ok in results(build(d, 0)).items(): check(name, ok)
    for bug, name in ((1, "the track limit ignored"), (2, "a delete keeps the count"), (3, "validation accepts left-over bytes")):
        check(f"mutant {bug} ({name}) is caught", not all(results(build(d, bug)).values()))
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
