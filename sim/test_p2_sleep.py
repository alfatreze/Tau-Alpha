#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The sleep resume record (fw2/cores/sleep_core.h, docs/specs/features/playback/SLEEP_RESUME_SPEC.md): an independent model (Python struct + zlib CRC-32) must produce the same 32 words as the firmware for
random records and the corners; a generation round-trips; a flipped bit anywhere, a foreign bitstream (CORE_VERSION) or a rebuilt library (build id) is refused; of two generations the newest valid wins (also across
the 32-bit sequence wrap), a torn one is skipped, two bad ones give nothing; the queue is rebuilt to the SAME order for a natural queue, a shuffle kept from the playing track (anchor) and a shuffle-all (no anchor),
with the playing track at its place and the repeat mode; a library that no longer fits (length, anchor, track) is refused; 'already there' skips a restore that would only jump back; a change of anything but the
position is a change worth writing at once. Mutants: CRC unchecked; build id unchecked; the older generation wins; unsigned sequence compare; 'already' ignores the track; the anchor ignored; a change of track not seen; the position truncated."""
import random, struct, subprocess, sys, tempfile, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / ("s%d" % bug)
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_sleep_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return exe
def run(exe, text): return subprocess.run([str(exe)], input=text, capture_output=True, text=True).stdout.strip().split("\n")
FIELDS = "started playing held repeat shuffle keep exact kind parent qpos qn seed anchor id pos volume rg_mode rate_mode sel_pitch sel_stretch".split()
MASK = dict(started=1, playing=1, held=1, repeat=3, shuffle=1, keep=1, exact=1, kind=255, parent=65535, qpos=65535, qn=65535, seed=2**32 - 1, anchor=2**32 - 1, id=2**32 - 1, pos=2**32 - 1, volume=255, rg_mode=15, rate_mode=3, sel_pitch=15, sel_stretch=15)
def rnd_rec(rnd):
    r = {f: rnd.randrange(0, MASK[f] + 1) if f not in ("seed", "anchor", "id", "pos") else rnd.getrandbits(32) for f in FIELDS}
    r["anchor"] = rnd.choice([0xFFFF, rnd.randrange(0, 16384)]); r["id"] = rnd.randrange(0, 16384); r["pos"] = rnd.getrandbits(rnd.choice([8, 20, 28, 32]))
    return r
def txt(r): return " ".join(str(r[f]) for f in FIELDS)
def model(r, seq, cv, bid):
    w = [0] * 32
    w[0] = 0x54534C50; w[1] = 1 | (32 << 8); w[2] = seq; w[3] = cv; w[4] = bid
    w[5] = r["started"] * 1 | r["playing"] * 2 | r["held"] * 4 | r["shuffle"] * 8 | r["keep"] * 16 | r["exact"] * 32 | (r["repeat"] & 3) << 8
    w[6] = (r["kind"] & 255) | (r["parent"] & 65535) << 8
    w[7] = (r["qpos"] & 65535) | (r["qn"] & 65535) << 16
    w[8] = r["seed"]; w[9] = r["anchor"]; w[10] = r["id"]; w[11] = r["pos"]
    w[12] = (r["volume"] & 255) | (r["rg_mode"] & 15) << 8 | (r["rate_mode"] & 3) << 12 | (r["sel_pitch"] & 15) << 16 | (r["sel_stretch"] & 15) << 20
    w[31] = zlib.crc32(struct.pack("<31I", *w[:31])) & 0xFFFFFFFF
    return w
def parse(line):
    if line == "-": return None
    v = [int(x) for x in line.split()]
    return v[0], dict(zip(FIELDS, v[1:]))
def rng_shuffle(ids, seed, keep_anchor_pos):
    """The library's own shuffle (xorshift32, Fisher-Yates from the end), as queue_core.h: independent re-implementation."""
    ids = list(ids); n = len(ids); frm = 0; pos = 0
    if keep_anchor_pos is not None:
        ids[0], ids[keep_anchor_pos] = ids[keep_anchor_pos], ids[0]; frm = 1
    s = seed
    def nxt():
        nonlocal s
        x = s if s else 0x9E3779B9
        x ^= (x << 13) & 0xFFFFFFFF; x ^= x >> 17; x ^= (x << 5) & 0xFFFFFFFF; s = x; return x
    m = n - frm
    for i in range(m, 1, -1):
        j = nxt() % i
        ids[frm + i - 1], ids[frm + j] = ids[frm + j], ids[frm + i - 1]
    return ids
def props(exe):
    rnd = random.Random(11); ok = {}
    recs = [rnd_rec(rnd) for _ in range(200)]
    zero = {f: 0 for f in FIELDS}; full = {f: MASK[f] for f in FIELDS}; full["anchor"] = 0xFFFF; full["id"] = 16383
    recs += [zero, full]
    cv, bid = 0x4D50331B, 0x5B106DFD
    seqs = [rnd.getrandbits(32) for _ in recs]
    words = [[int(x) for x in l.split()] for l in run(exe, "".join("e %d %d %d %s\n" % (s, cv, bid, txt(r)) for s, r in zip(seqs, recs)))]
    ok["the firmware's words are the model's (200 random records and the corners; CRC-32 as zlib)"] = all(w == model(r, s, cv, bid) for w, r, s in zip(words, recs, seqs))
    back = [parse(l) for l in run(exe, "".join("d %d %d %s\n" % (cv, bid, " ".join(map(str, w))) for w in words))]
    ok["decode of an encoded generation is the identity (every field, the sequence)"] = all(b is not None and b[0] == s and b[1] == r for b, r, s in zip(back, recs, seqs))
    flips = []
    for w in words[:60]:
        for wi in (0, 1, 2, 5, 9, 11, 12, 20, 31):
            for bit in (0, 7, 31):
                v = list(w); v[wi] ^= 1 << bit; flips.append("d %d %d %s\n" % (cv, bid, " ".join(map(str, v))))
    ok["a flipped bit in a header word, a field, a reserved word or the CRC is refused"] = all(x == "-" for x in run(exe, "".join(flips)))
    ok["a record of another bitstream (CORE_VERSION) is refused"] = all(x == "-" for x in run(exe, "".join("d %d %d %s\n" % (cv + 1, bid, " ".join(map(str, w))) for w in words[:20])))
    ok["a record of another library build is refused"] = all(x == "-" for x in run(exe, "".join("d %d %d %s\n" % (cv, bid ^ 1, " ".join(map(str, w))) for w in words[:20])))
    ok["an all-zero blob and a half-erased generation are refused"] = run(exe, "d %d %d %s\n" % (cv, bid, " ".join(["0"] * 32))) == ["-"] and run(exe, "d %d %d %s\n" % (cv, bid, " ".join(map(str, words[0][:16] + [0] * 16)))) == ["-"]
    a, b = recs[3], recs[4]
    def gen(r, s): return model(r, s, cv, bid)
    def pick(g1, g2, c=cv, i=bid): return parse(run(exe, "p %d %d %s\n" % (c, i, " ".join(map(str, g1 + g2))))[0])
    ok["of two valid generations the newer sequence wins (either slot)"] = pick(gen(a, 10), gen(b, 11)) == (11, b) and pick(gen(a, 12), gen(b, 11)) == (12, a)
    ok["the sequence wraps: 0 is newer than 0xFFFFFFFF"] = pick(gen(a, 0xFFFFFFFF), gen(b, 0)) == (0, b) and pick(gen(a, 0), gen(b, 0xFFFFFFFF)) == (0, a)
    torn = gen(b, 99); torn[10] ^= 0x1234
    ok["a torn generation is skipped for the other one"] = pick(gen(a, 5), torn) == (5, a) and pick(torn, gen(a, 5)) == (5, a)
    ok["two bad generations give nothing, a good one beside an erased slot is used"] = pick(torn, torn) is None and pick(gen(a, 1), [0] * 32) == (1, a) and pick([0] * 32, gen(a, 1)) == (1, a)
    ok["a pick for another library gives nothing"] = pick(gen(a, 1), gen(b, 2), cv, bid + 1) is None
    # changes
    base = recs[7]; same = dict(base); same["pos"] = (base["pos"] + 123456) & 0xFFFFFFFF
    ok["the position alone is not a change worth writing at once"] = run(exe, "s %s %s\n" % (txt(base), txt(same))) == ["0"]
    chg = []
    for f in FIELDS:
        if f == "pos": continue
        o = dict(base); o[f] = base[f] ^ 1 if f not in ("anchor", "seed", "id") else (base[f] + 1) & 0xFFFFFFFF; chg.append("s %s %s\n" % (txt(base), txt(o)))
    ok["a change of any other field is"] = all(x == "1" for x in run(exe, "".join(chg)))
    # already there
    r0 = dict(zero); r0.update(started=1, id=77, pos=1000000)
    def already(r, i, p, st, sl): return run(exe, "a %s %d %d %d %d\n" % (txt(r), i, p, st, sl))[0]
    ok["already there: the same track within the slack, either side"] = already(r0, 77, 1000100, 1, 4800) == "1" and already(r0, 77, 999000, 1, 4800) == "1" and already(r0, 77, 1004800, 1, 4800) == "1"
    ok["not there: another track, too far, nothing started now, a record of a stopped player"] = already(r0, 78, 1000000, 1, 4800) == "0" and already(r0, 77, 1004801, 1, 4800) == "0" and already(r0, 77, 1000000, 0, 4800) == "0" and already(dict(r0, started=0), 77, 1000000, 1, 4800) == "0"
    # queue rebuild
    def rebuild(r, ids): return run(exe, "b %s %d %s\n" % (txt(r), len(ids), " ".join(map(str, ids))))[0]
    nat = list(range(100, 140))
    rn = dict(zero); rn.update(started=1, repeat=1, kind=1, parent=3, qpos=17, qn=len(nat), id=nat[17], shuffle=0)
    res = rebuild(rn, nat).split()
    ok["a natural queue comes back as it was: order, position, repeat"] = [int(x) for x in res] == [17, 1] + nat
    seed = 0xC0FFEE11; anchor_pos = 9
    shuf = rng_shuffle(nat, seed, anchor_pos)                      # keep_current: the playing track (then at nat[9]) first
    qp = 11
    rk = dict(rn); rk.update(shuffle=1, keep=1, exact=1, seed=seed, anchor=nat[anchor_pos], qpos=qp, id=shuf[qp], repeat=2)
    res = [int(x) for x in rebuild(rk, nat).split()]
    ok["a shuffle kept from the playing track returns the same order (the library's shuffle, the anchor first)"] = res == [qp, 2] + shuf and shuf[0] == nat[anchor_pos]
    shuf0 = rng_shuffle(nat, seed, None); qp = 30
    ra = dict(rn); ra.update(shuffle=1, keep=0, exact=1, seed=seed, anchor=0xFFFF, qpos=qp, id=shuf0[qp])
    res = [int(x) for x in rebuild(ra, nat).split()]
    ok["a shuffle-all (no anchor) returns the same order"] = res == [qp, 1] + shuf0
    rm = dict(ra); rm["qpos"] = 5
    res = [int(x) for x in rebuild(rm, nat).split()]
    ok["a stored position that does not hold the track: the track is found by id"] = res[0] == shuf0.index(shuf0[qp]) and res[2:] == shuf0
    ok["a library that no longer fits is refused (length, anchor not in the queue, track not in the queue)"] = rebuild(rn, nat[:-1]) == "-" and rebuild(dict(rk, anchor=999), nat) == "-" and rebuild(dict(rn, id=999), nat) == "-" and rebuild(rn, []) == "-"
    ok["the first and the last place of the queue"] = rebuild(dict(rn, qpos=0, id=nat[0]), nat).split()[0] == "0" and rebuild(dict(rn, qpos=39, id=nat[39]), nat).split()[0] == "39"
    big = list(range(5000, 5000 + 3000)); seed2 = 0xDEADBEEF; sh = rng_shuffle(big, seed2, None)
    rb = dict(zero); rb.update(started=1, kind=3, shuffle=1, keep=0, exact=1, seed=seed2, anchor=0xFFFF, qpos=2999, qn=3000, id=sh[2999])
    ok["a 3,000 track shuffle is reproduced to the last place"] = [int(x) for x in rebuild(rb, big).split()] == [2999, 0] + sh
    return ok
with tempfile.TemporaryDirectory() as td:
    g = build(td, 0)
    for k, v in props(g).items(): check(k, v)
    names = {101: "the CRC is not checked", 102: "the library build id is not checked", 103: "the older generation wins", 104: "the sequence compare is unsigned (no wrap)",
             105: "'already there' ignores the track", 106: "the shuffle anchor is ignored", 107: "a change of track is not seen", 108: "the position is truncated to 16 bits"}
    for bug, name in names.items():
        check("mutant (%s) is caught" % name, not all(props(build(td, bug)).values()))
print("PASSED" if not fails else "FAILED (%d)" % fails); sys.exit(1 if fails else 0)
