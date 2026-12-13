#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""B-1200: the pipelined sequencers of the MP3 window unit (tau_mp3_poly.sv SEQ 1 and 2) are bit-exact with the original sequencer (SEQ 0) and with the
integer model of the ABI (tools/mp3_v2/window_abi_check.py UnitPy), with the same protocol: pushes, go and clear ignored while busy, a 65th push ignored,
go ignored unless 64 words are pending, a clear zeroes the history and discards a partial push, busy until the PCM is written, slots_done counts.

One command script (sim/tb_tau_mp3_poly_script.v) is run against SEQ 0, 1 and 2 and against a Python protocol model; every PCM word and status read must agree.
Stimulus: random 32-bit words, small words, +-2^31 and 0x7FFFFFFF extremes (positive and negative clip16 saturation), all-zero slots, alternating extremes,
mono usage (one channel pushed twice: R == L), back-to-back slots (go right after busy falls), a clear while busy (ignored), pushes and a second go while
busy (ignored), a 65th push, go with fewer than 64 words, a partial push discarded by a clear, pushes during a clear (ignored).
Also measured: busy clocks per stereo slot and per mono slot for each sequencer (the bench counts as sim/tb_tau_mp3_poly.v: 4,691 for SEQ 0).
Red: every mutant (BUG 1-4 on all sequencers, BUG 5-8 on the pipelined ones) must make the transcript differ from the model."""
import random, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3_v2")); sys.path.insert(0, str(ROOT / "tools"))
import window_abi_check as A

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + detail))
    if not ok: fails += 1

M32 = 0xFFFFFFFF
EXPECT_CLOCKS = {0: 4691, 1: 1015, 2: 535}          # bench count per stereo slot (sim/tb_tau_mp3_poly.v counts the same way)

class Script:
    """builds the command file and, in step, the expected transcript (protocol model + integer model)"""
    def __init__(self):
        self.cmds, self.exp = [], []
        self.unit = A.UnitPy(); self.pending = []; self.busy = False; self.after_go = 0
        self.out = [0] * 64; self.slots = 0; self.kinds = []; self.bkind = None            # kinds: per accepted go, 'stereo'/'mono'
    def _c(self, op, arg=0):
        self.cmds.append("%09x" % ((op << 32) | (arg & M32)))
        # a command the model treats as 'while busy' must really fall inside the shortest busy time (535 clocks for SEQ 2, 1,024 for a clear)
        assert not self.busy or self.after_go < (1000 if self.bkind == "clear" else 480), "script error: command may land after busy ends"
    def push(self, w, n_clocks=1):
        self._c(1, w)
        if self.busy: self.after_go += 1
        elif len(self.pending) < 64: self.pending.append(w if w < 0x80000000 else w - (1 << 32))
    def go(self, kind="stereo"):
        self._c(2)
        if self.busy: self.after_go += 2; return
        if len(self.pending) == 64:
            p = self.pending
            self.out = self.unit.slot(p[:32], p[32:])
            self.busy = True; self.after_go = 1; self.kinds.append(kind); self.bkind = kind
    def wait(self):
        self._c(3)
        fresh = self.after_go == (0 if self.bkind == "clear" else 1)               # nothing ran between the go/clear and this wait: its clocks are the busy time
        self.exp.append(("W", self.busy, (self.bkind if fresh else "late") if self.busy else None))     # nonzero clocks expected iff busy
        if self.busy and self.bkind != "clear":
            self.slots += 1; self.pending = []
        self.busy = False; self.after_go = 0
    def idle(self, n):
        self._c(5, n)
        if self.busy: self.after_go += n
    def clear(self):
        self._c(6)
        if self.busy: self.after_go += 2; return
        self.unit = A.UnitPy(); self.pending = []; self.busy = True; self.after_go = 0; self.bkind = "clear"     # the PCM results stay
    def read(self):
        self._c(4)
        for k in range(32):
            self.exp.append(("R", k, ((self.out[32 + k] & 0xFFFF) << 16) | (self.out[k] & 0xFFFF)))
    def status(self):
        self._c(7); self.exp.append(("S", int(self.busy), self.slots & 0xFFFF))
    def slot(self, w64, kind="stereo"):
        for w in w64: self.push(w & M32)
        self.go(kind); self.wait(); self.read()
    def text(self): return "\n".join(self.cmds + ["000000000"]) + "\n"

def build_script(seed=1184):
    r = random.Random(seed)
    s = Script()
    s.clear(); s.wait(); s.status()
    rnd32 = lambda: r.getrandbits(32)
    small = lambda: r.randint(-(1 << 22), (1 << 22) - 1) & M32
    loud = lambda: r.randint(-(1 << 27), (1 << 27) - 1) & M32
    # the history must fill: 20 ordinary slots
    for _ in range(20): s.slot([small() for _ in range(64)])
    # saturation both ways and extremes
    for _ in range(6): s.slot([0x7FFFFFFF] * 64)
    for _ in range(6): s.slot([0x80000000] * 64)
    for i in range(8): s.slot([(0x7FFFFFFF if ((k + i) & 1) else 0x80000000) for k in range(64)])
    for _ in range(12): s.slot([rnd32() for _ in range(64)])
    for _ in range(12): s.slot([loud() for _ in range(64)])
    # all-zero slots until the history is silent again (16 slots), then one more
    for _ in range(17): s.slot([0] * 64)
    # single impulses at every word position of channel 1 and channel 0
    for p in (0, 1, 16, 17, 31, 32, 33, 48, 63): s.slot([(0x01000000 if k == p else 0) for k in range(64)])
    # mono usage: one channel's words pushed twice
    for _ in range(20):
        w = [loud() for _ in range(32)]; s.slot(w + w, "mono")
    # back-to-back: go immediately after busy falls (no idle), with status reads
    for _ in range(6):
        for w in [small() for _ in range(64)]: s.push(w)
        s.go(); s.status(); s.wait(); s.status(); s.read()
    # protocol corner cases, each followed by a normal slot so a wrongly accepted command changes later PCM
    w = [loud() for _ in range(64)]
    for x in w: s.push(x)
    s.go(); s.idle(20); s.clear(); s.idle(5)                       # clear while busy: ignored
    for _ in range(10): s.push(rnd32())                           # pushes while busy: ignored
    s.go(); s.status(); s.wait(); s.status(); s.read()            # a second go while busy: ignored
    s.slot([small() for _ in range(64)])
    for x in [small() for _ in range(64)]: s.push(x)
    for _ in range(3): s.push(rnd32())                            # 65th..67th push: ignored
    s.go(); s.wait(); s.read()
    for x in [small() for _ in range(40)]: s.push(x)
    s.go(); s.wait(); s.status()                                  # go with 40 words: ignored (no busy)
    for x in [small() for _ in range(24)]: s.push(x)
    s.go(); s.wait(); s.read()                                    # completes the slot
    for x in [rnd32() for _ in range(37)]: s.push(x)
    s.clear(); s.idle(3)
    for _ in range(8): s.push(rnd32())                            # pushes during the clear: ignored
    s.wait(); s.status()                                          # partial push discarded, history zero
    for _ in range(18): s.slot([loud() for _ in range(64)])
    s.clear(); s.wait()
    for _ in range(4):
        w = [rnd32() for _ in range(32)]; s.slot(w + w, "mono")
    s.status()
    return s

def run(td, script_txt, seq, bug=0):
    td = Path(td)
    (td / "s.hex").write_text(script_txt)
    vvp = td / f"tb_{seq}_{bug}.vvp"
    subprocess.run(["iverilog", "-g2012", "-I", str(ROOT / "src/fpga/core"), f"-Ptb_tau_mp3_poly_script.SEQ={seq}", f"-Ptb_tau_mp3_poly_script.BUG={bug}",
                    "-o", str(vvp), str(ROOT / "sim/tb_tau_mp3_poly_script.v"), str(ROOT / "src/fpga/core/tau_mp3_poly.sv")], check=True)
    o = td / f"o_{seq}_{bug}.txt"
    subprocess.run(["vvp", str(vvp), f"+script={td / 's.hex'}", f"+out={o}"], check=True, capture_output=True)
    lines = [l.split() for l in o.read_text().splitlines()]
    return lines

def compare(lines, exp):
    """-> (ok, first difference, list of W clock counts for busy waits)"""
    if len(lines) != len(exp): return False, f"{len(lines)} lines, expected {len(exp)}", []
    waits = []
    for i, (g, e) in enumerate(zip(lines, exp)):
        if e[0] == "W":
            c = int(g[1])
            if g[0] != "W" or (c > 0) != e[1] or c < 0: return False, f"line {i}: {g} want busy={e[1]}", waits
            if e[1]: waits.append((e[2], c))
        elif e[0] == "R":
            try: same = g[0] == "R" and int(g[1]) == e[1] and int(g[2], 16) == e[2]
            except ValueError: same = False                          # x/z bits from the RTL
            if not same: return False, f"line {i}: {g} want {e}", waits
        elif e[0] == "S":
            if g != ["S", str(e[1]), str(e[2])]: return False, f"line {i}: {g} want {e}", waits
    return True, "", waits

if not (shutil.which("iverilog") and shutil.which("vvp")):
    print("SKIP: iverilog/vvp not installed (this test never passes silently)"); sys.exit(1)

s = build_script()
txt = s.text()
nslots = s.slots
n_pcm = sum(1 for e in s.exp if e[0] == "R")
check(f"script exercises {nslots} accepted slots, {n_pcm} PCM words read, {len(s.kinds) - s.kinds.count('mono')} stereo and {s.kinds.count('mono')} mono",
      nslots >= 140 and s.kinds.count("mono") >= 20)
clipped = sum(1 for e in s.exp if e[0] == "R" and ((e[2] & 0xFFFF) in (0x7FFF, 0x8000) or (e[2] >> 16) in (0x7FFF, 0x8000)))
check(f"the expected PCM includes saturated samples ({clipped} words hold +32767 or -32768)", clipped > 50)

with tempfile.TemporaryDirectory() as td:
    trans = {}
    for seq in (0, 1, 2):
        lines = run(td, txt, seq)
        ok, why, waits = compare(lines, s.exp)
        check(f"SEQ {seq}: transcript equals the protocol + integer model (every PCM word, status and busy/idle outcome)", ok, why)
        trans[seq] = [l for l in lines if l[0] != "W"]
        # clock counts: a slot is a wait after an accepted go; clears take 1,024 + a few
        for kind in ("stereo", "mono"):
            st_w = sorted(set(c for k, c in waits if k == kind))
            check(f"SEQ {seq}: every {kind} slot takes the same {EXPECT_CLOCKS[seq]} clocks (bench count): measured {st_w}", st_w == [EXPECT_CLOCKS[seq]], str(st_w))
        cl = sorted(set(c for k, c in waits if k == "clear"))
        check(f"SEQ {seq}: a clear keeps busy 1,024 + a few clocks: measured {cl}", len(cl) == 1 and 1024 <= cl[0] <= 1030, str(cl))
    check("SEQ 1 and SEQ 2 transcripts are identical to SEQ 0 (all non-timing lines)", trans[0] == trans[1] == trans[2])
    # red: mutants
    for seq in (0, 1, 2):
        for bug in ((1, 2, 3, 4) if seq == 0 else (1, 2, 3, 4, 5, 6, 7, 8)):          # 7: channel 1 reads channel 0's words; 8: clear honoured while busy
            ok, why, _ = compare(run(td, txt, seq, bug), s.exp)
            check(f"red: SEQ {seq} mutant BUG={bug} is caught", not ok, "mutant survived")
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
