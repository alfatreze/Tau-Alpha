#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The sleep service of the firmware (fw2/transport/sleep_resume.c) against a model of the sleep block (the record RAM and control word of src/fpga/core/tau_sleep_ctl.sv) and a fake player (sim/p2_sleep_io_harness.c).
Write-through: nothing is written on the first pass (the block is probed), the record appears when due, in the generation that is NOT the newest, with the sequence number rising; a paused player that did not change is not
written again, a playing one every 250 ms (not every pass), any other change at the next pass; at every moment one generation is complete (the older one is only ever overwritten). Wake: the Pocket's blob with load_pending is
applied (the player gets the record), the flag is cleared, the next record is newer than the loaded one and written at once; a record of another bitstream or library, a torn blob, a library that does not fit are refused and the
flag is cleared; a player that is already there (the core never stopped) is not touched; with the library not loaded yet the flag stays and the Pocket's record is not overwritten; a build without the block does nothing.
Mutants: the flag is not cleared; the same generation is always written; a wake is applied although the player is already there; the record is written while a wake waits; the position is written every pass; a change is not written;
the block is not probed."""
import subprocess, sys, tempfile, struct, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / ("io%d" % bug)
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unknown-pragmas", "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_sleep_io_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return exe
FIELDS = "started playing held repeat shuffle keep exact kind parent qpos qn seed anchor id pos volume rg_mode rate_mode sel_pitch sel_stretch".split()
CV, BID = 0x4D50331B, 0x5B106DFD
def rec(**kw):
    r = dict(started=1, playing=1, held=0, repeat=0, shuffle=0, keep=0, exact=1, kind=1, parent=3, qpos=4, qn=12, seed=0, anchor=0xFFFF, id=17, pos=100000, volume=80, rg_mode=1, rate_mode=0, sel_pitch=2, sel_stretch=0)
    r.update(kw); return r
def txt(r): return " ".join(str(r[f]) for f in FIELDS)
def model(r, seq, cv=CV, bid=BID):
    w = [0] * 32
    w[0] = 0x54534C50; w[1] = 1 | (32 << 8); w[2] = seq; w[3] = cv; w[4] = bid
    w[5] = r["started"] * 1 | r["playing"] * 2 | r["held"] * 4 | r["shuffle"] * 8 | r["keep"] * 16 | r["exact"] * 32 | (r["repeat"] & 3) << 8
    w[6] = (r["kind"] & 255) | (r["parent"] & 65535) << 8; w[7] = (r["qpos"] & 65535) | (r["qn"] & 65535) << 16
    w[8] = r["seed"]; w[9] = r["anchor"]; w[10] = r["id"]; w[11] = r["pos"]
    w[12] = (r["volume"] & 255) | (r["rg_mode"] & 15) << 8 | (r["rate_mode"] & 3) << 12 | (r["sel_pitch"] & 15) << 16 | (r["sel_stretch"] & 15) << 20
    w[31] = zlib.crc32(struct.pack("<31I", *w[:31])) & 0xFFFFFFFF
    return w
class Sim:
    def __init__(self, exe): self.exe = exe; self.cmds = []
    def do(self, *c): self.cmds.append(" ".join(str(x) for x in c)); return self
    def run(self):
        out = subprocess.run([str(self.exe)], input="\n".join(self.cmds) + "\n", capture_output=True, text=True).stdout.strip().split("\n"); return out
    def stat(self):
        self.do("stat"); v = [int(x) for x in self.run()[-1].split()]
        return dict(zip("present saves loads writes applied skipped rejects reason seq last_seq pos_delta pending ramw applies".split(), v))
    def ram(self):
        self.do("ram"); return [int(x) for x in self.run()[-1].split()]
def steps(s, t0, t1, every=50):
    t = t0
    while t <= t1: s.do("t", t); s.do("s"); t += every
def newest(ram):
    best = None
    for g in (0, 1):
        w = ram[32 * g:32 * g + 32]
        if w[0] == 0x54534C50 and w[31] == (zlib.crc32(struct.pack("<31I", *w[:31])) & 0xFFFFFFFF):
            if best is None or ((w[2] - best[1]) & 0xFFFFFFFF < 2 ** 31 and w[2] != best[1]): best = (g, w[2], w)
    return best
def props(exe):
    ok = {}
    base = lambda: Sim(exe).do("present", 1).do("lib", 1, BID).do("fake", 1, txt(rec())).do("now", 99, 0, 0, 44100)
    # 1. the first pass only probes; the record appears once due
    s = base(); s.do("t", 0).do("s"); st = s.stat()
    ok["the first pass writes nothing (the block is probed)"] = st["present"] == 0 and st["writes"] == 0 or st["writes"] == 0
    s = base(); steps(s, 0, 100); st = s.stat(); ram = s.ram()
    ok["a record is written on the next due pass, sequence 1, into generation 1 (the older one)"] = st["writes"] == 1 and st["seq"] == 1 and ram[32:64] == model(rec(), 1) and ram[0:32] == [0] * 32
    # 2. cadence while playing
    s = base(); steps(s, 0, 1000); st = s.stat()
    ok["playing: the position is written about every 250 ms, not every pass (1 s: 4 to 5 writes)"] = 4 <= st["writes"] <= 6
    # a changing position shows in the record
    s = base(); steps(s, 0, 100); s.do("fake", 1, txt(rec(pos=555555))); steps(s, 150, 450); ram = s.ram(); nw = newest(ram)
    ok["the written position follows the player"] = nw is not None and nw[2][11] == 555555
    # 3. paused and unchanged: no more writes
    s = base(); s.do("fake", 1, txt(rec(held=1))); steps(s, 0, 100); w1 = s.stat()["writes"]; steps(s, 150, 3000); w2 = s.stat()["writes"]
    ok["a paused player that did not change is written once, not again"] = w1 == 1 and w2 == 1
    # 4. a change goes at the next pass
    s = base(); s.do("fake", 1, txt(rec(held=1))); steps(s, 0, 100); s.do("fake", 1, txt(rec(held=1, id=42, qpos=5))); steps(s, 150, 200); st = s.stat()
    ok["a change of track is written at the next pass, even paused"] = st["writes"] == 2 and newest(s.ram())[2][10] == 42
    s = base(); s.do("fake", 1, txt(rec(held=1))); steps(s, 0, 100); s.do("fake", 1, txt(rec(held=1, volume=60))); steps(s, 150, 200)
    ok["a change of volume is written at the next pass"] = s.stat()["writes"] == 2
    # 5. generations alternate and one is always complete
    s = base(); steps(s, 0, 100); s.do("fake", 1, txt(rec(id=1))); steps(s, 150, 200); s.do("fake", 1, txt(rec(id=2))); steps(s, 250, 300)
    out = s.run(); ram = s.ram(); st = s.stat()
    ok["three records: sequence 1, 2, 3 in generations 1, 0, 1; the newest valid is sequence 3"] = st["seq"] == 3 and ram[32:64] == model(rec(id=2), 3) and ram[0:32] == model(rec(id=1), 2) and newest(ram)[1] == 3
    # 6. no valid snapshot: nothing is written
    s = base(); s.do("fake", 0, txt(rec())); steps(s, 0, 600)
    ok["when the player has no record to give (no queue, a track change) nothing is written"] = s.stat()["writes"] == 0
    # 7. no block built in
    s = Sim(exe).do("present", 0).do("lib", 1, BID).do("fake", 1, txt(rec())); steps(s, 0, 1000); st = s.stat()
    ok["a bitstream without the sleep block: no register is written, nothing happens"] = st["present"] == 0 and st["writes"] == 0 and st["ramw"] == 0
    # 8. wake
    blob_rec = rec(id=55, pos=777777, qpos=9, held=0)
    blob = model(blob_rec, 20) + model(rec(id=54, pos=700000), 19)
    s = base(); steps(s, 0, 100); s.do("wake", *blob); steps(s, 150, 200); st = s.stat()
    s.do("lastapply"); la = s.run()[-1]
    ok["a wake: the Pocket's newest generation is handed to the player, the flag is cleared"] = st["applied"] == 1 and st["applies"] == 1 and st["pending"] == 0 and la == txt(blob_rec) and st["loads"] == 1
    ok["after a wake the next record is newer than the one loaded and goes to the other generation"] = st["seq"] > 20 and st["seq"] % 2 == 1 and newest(s.ram())[1] == st["seq"] and st["last_seq"] == 20
    s = base(); steps(s, 0, 100); s.do("fake", 1, txt(rec(id=77))); s.do("wake", *blob); steps(s, 150, 200)
    ok["the record written after a wake is the player's state, written at once"] = newest(s.ram())[2][10] == 77
    # foreign
    for what, b in (("a record of another bitstream", model(blob_rec, 20, cv=CV + 1) + model(blob_rec, 19, cv=CV + 1)), ("a record of another library build", model(blob_rec, 20, bid=BID ^ 1) + model(blob_rec, 19, bid=BID ^ 1)),
                    ("a torn blob (both generations damaged)", [x ^ (32 if i in (10, 40) else 0) for i, x in enumerate(model(blob_rec, 20) + model(blob_rec, 19))]), ("an empty RAM", [0] * 64)):
        s = base(); steps(s, 0, 100); s.do("wake", *b); steps(s, 150, 200); st = s.stat()
        ok["a wake with %s is refused, the flag cleared" % what] = st["applied"] == 0 and st["applies"] == 0 and st["rejects"] == 1 and st["reason"] == 1 and st["pending"] == 0
    s = base(); steps(s, 0, 100); s.do("apply", 0).do("wake", *blob); steps(s, 150, 200); st = s.stat()
    ok["a wake the library does not fit (the player refuses) is counted and cleared"] = st["applies"] == 1 and st["applied"] == 0 and st["rejects"] == 1 and st["reason"] == 2 and st["pending"] == 0
    # already there
    s = base(); steps(s, 0, 100); s.do("now", 55, 777777 + 10000, 1, 44100).do("wake", *blob); steps(s, 150, 200); st = s.stat()
    ok["a player that is already there (same track, within 2 s) is not touched"] = st["skipped"] == 1 and st["applies"] == 0 and st["pending"] == 0 and st["pos_delta"] == 10000
    s = base(); steps(s, 0, 100); s.do("now", 55, 777777 + 200000, 1, 44100).do("wake", *blob); steps(s, 150, 200); st = s.stat()
    ok["the same track far away from the record is applied"] = st["skipped"] == 0 and st["applies"] == 1
    # library not loaded yet
    s = Sim(exe).do("present", 1).do("lib", 0, 0).do("fake", 0, txt(rec())); steps(s, 0, 100); s.do("fake", 1, txt(rec())).do("wake", *blob); steps(s, 150, 300); st = s.stat(); ram = s.ram()
    ok["library not loaded: the flag stays, the Pocket's record is left alone, nothing is applied or written"] = st["pending"] == 1 and st["applies"] == 0 and st["writes"] == 0 and ram == blob
    s.do("lib", 1, BID).do("fake", 1, txt(rec())); steps(s, 350, 450); st = s.stat()
    ok["and it is applied once the library is there"] = st["applies"] == 1 and st["applied"] == 1 and st["pending"] == 0
    # counters
    s = base(); steps(s, 0, 100)
    for _ in range(3): s.do("save")
    steps(s, 150, 200)
    for _ in range(255): s.do("save")
    steps(s, 250, 300); st = s.stat()
    ok["the save counter follows the bitstream's 8-bit counter across its wrap"] = st["saves"] == 258
    return ok
with tempfile.TemporaryDirectory() as td:
    g = build(td, 0)
    for k, v in props(g).items(): check(k, v)
    names = {201: "the flag is not cleared", 202: "the same generation is always written", 203: "a wake is applied although the player is already there", 204: "the record is written while a wake waits",
             205: "the position is written every pass", 206: "a change is not written", 207: "the block is not probed"}
    for bug, name in names.items():
        check("mutant (%s) is caught" % name, not all(props(build(td, bug)).values()))
print("PASSED" if not fails else "FAILED (%d)" % fails); sys.exit(1 if fails else 0)
