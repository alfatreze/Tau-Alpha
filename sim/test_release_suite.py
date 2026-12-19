#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/dbg/release_suite.py on synthetic logs (no Pocket): the gate table, the sleep-gate scoring (every rule has a red case), the report and the reload plan.

The logs are written in the line grammar of tools/dbg/mera_gates.py (MARK / WATCH / PORT / ABORT). The scorer is also run against mutants of itself: a rule that
nothing notices being removed is a rule the suite does not really check."""
import re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/dbg"))
SRC = (ROOT / "tools/dbg/release_suite.py").read_text()
import release_suite as RS

fails = 0
def check(ok, what):
    global fails
    if not ok: fails += 1
    print(("ok   " if ok else "FAIL ") + what)

RATE = 44100


def slot(v, seen=True, count=1): return ((count & 0xFFFF) << 36) | ((0xF if seen else 0) << 32) | (v & 0xFFFFFFFF)
def probe(vals, seen=None):
    seen = seen or [True] * 4
    return sum(slot(v, s) << (52 * i) for i, (v, s) in enumerate(zip(vals, seen)))
def port(cycles): return cycles << 16


def cap_lines(gate, n, group, v1, v2, t, secs=2.0):
    cid = f"{gate}.{n:03d}.{group}"
    cyc = int(secs * 66_666_667)
    return [f"CLR {t} {cid}", f"PORT {t} {cid}.pre 0", f"WATCH {t + 1000} {cid} 1 {probe(v1)}", f"PORT {t + 1000} {cid}.1 {port(0)}",
            f"WATCH {t + 1000 + int(secs * 1000)} {cid} 2 {probe(v2)}", f"PORT {t + 1000 + int(secs * 1000)} {cid}.2 {port(cyc)}"]


def log(gate, nps1, nps2, sla, slb, t0=1_000_000, secs=2.0):
    out = [f"MARK {t0} gate:{gate}:begin x"]
    out += cap_lines(gate, 1, "NPS", nps1, nps2, t0 + 10, secs)
    out += cap_lines(gate, 2, "SLA", sla, sla, t0 + 8000)
    out += cap_lines(gate, 3, "SLB", slb, slb, t0 + 16000)
    out.append(f"MARK {t0 + 30000} gate:{gate}:end")
    return "\n".join(out) + "\n"


def before(pos=100 * RATE, tid=7):
    return log("sleep_b", [tid, pos, 300 * RATE, RATE], [tid, pos + 2 * RATE, 300 * RATE, RATE], [50, 0, 0, 0], [0, 50, 0, 3])


def after(pos=103 * RATE, tid=7, applied=1, skipped=0, rejects=0, adv=None, secs=2.0):
    adv = 2 * RATE if adv is None else adv
    return log("sleep_a", [tid, pos, 300 * RATE, RATE], [tid, pos + adv, 300 * RATE, RATE], [51, applied, skipped, rejects], [0, 51, 50, 4], secs=secs)


v, w = RS.sleep_verdict(before(), after(), wall_s=10)
check(v == "PASS", f"a good wake passes ({v} {w})")
v, w = RS.sleep_verdict(before(), after(tid=9), wall_s=10)
check(v == "FAIL" and any("track id" in x for x in w), "another track after the wake fails")
v, w = RS.sleep_verdict(before(), after(pos=80 * RATE), wall_s=10)
check(v == "FAIL" and any("went back" in x for x in w), "a position 20 s back fails")
v, w = RS.sleep_verdict(before(), after(pos=160 * RATE), wall_s=10)
check(v == "FAIL" and any("wall clock" in x for x in w), "a position further ahead than the wall clock fails")
v, w = RS.sleep_verdict(before(), after(applied=0, skipped=0), wall_s=10)
check(v == "FAIL" and any("never handled" in x for x in w), "no applied and no skipped fails")
v, w = RS.sleep_verdict(before(), after(applied=0, skipped=1), wall_s=10)
check(v == "PASS", "a skipped wake (the core never stopped) passes")
v, w = RS.sleep_verdict(before(), after(rejects=1), wall_s=10)
check(v == "FAIL" and any("refused" in x for x in w), "a refused record fails")
v, w = RS.sleep_verdict(before(), after(adv=0), wall_s=10)
check(v == "FAIL" and any("real time" in x for x in w), "playing but not advancing fails")
v, w = RS.sleep_verdict(before(), after(adv=6 * RATE), wall_s=10)
check(v == "FAIL" and any("real time" in x for x in w), "advancing at three times real time fails")
v, w = RS.sleep_verdict(before(), after(adv=0), held=True, wall_s=10)
check(v == "PASS", f"held and still after the wake passes ({v} {w})")
v, w = RS.sleep_verdict(before(), after(adv=2 * RATE), held=True, wall_s=10)
check(v == "FAIL" and any("held, but" in x for x in w), "held but moving fails")
v, w = RS.sleep_verdict(before(), "ABORT no debug port answer: x\n", wall_s=10)
check(v == "INCONCLUSIVE" and "reloaded" in w[0], "no debug port after the wake is INCONCLUSIVE with the reason")
v, w = RS.sleep_verdict("", after(), wall_s=10)
check(v == "INCONCLUSIVE", "missing captures are INCONCLUSIVE")
unseen = log("sleep_a", [7, 0, 0, 0], [7, 0, 0, 0], [51, 1, 0, 0], [0, 0, 0, 0])
v, w = RS.sleep_verdict(before(), unseen.replace(f"{probe([7, 0, 0, 0])}", f"{probe([7, 0, 0, 0], [True, False, False, False])}"), wall_s=10)
check(v == "INCONCLUSIVE", "a position that was never stored is INCONCLUSIVE, not a pass")

# the gate table
ids = [g.id for g in RS.GATES]
check(len(set(ids)) == len(ids) and ids == sorted(ids), "gate ids are unique and in order")
check(all(g.kind in ("auto", "manual", "mixed") and g.decides and g.title for g in RS.GATES), "every gate says what decides it")
check({"R07", "R08"} <= set(ids), "the sleep gates are in the table")
r = subprocess.run([sys.executable, str(ROOT / "tools/dbg/release_suite.py"), "list"], capture_output=True, text=True)
check(r.returncode == 0 and "R07" in r.stdout, "the list command prints the table")

# manual gates and non-interactive runs
class A: pass
a = A(); a.dry_run = False; a.soak_minutes = 0
res = RS.BY_ID["R10"].run(RS.Ctx(a, None))
check(res.status == "SKIPPED", "a manual gate without a person is SKIPPED, never a pass")
res = RS.BY_ID["R10"].run(RS.Ctx(a, lambda m: "p clean"))
check(res.status == "MANUAL-PASS" and res.why == ["clean"], "a manual pass carries the note")
res = RS.BY_ID["R10"].run(RS.Ctx(a, lambda m: "f click at the boundary"))
check(res.status == "MANUAL-FAIL", "a manual fail is a fail")
check(RS.BY_ID["R07"].run(RS.Ctx(a, None)).status == "SKIPPED", "the sleep gate without a person is SKIPPED")
check(RS.BY_ID["R06"].run(RS.Ctx(a, None)).status == "SKIPPED", "the soak is SKIPPED unless asked for")

# the Mera-style verdict on an empty and an aborted log
check(RS.mera_verdict("", "baseline")[0] == "INCONCLUSIVE", "an empty log is INCONCLUSIVE")
check(RS.mera_verdict("MARK 1 gate:baseline:begin x\nABORT no debug port answer\n", "baseline")[0] == "FAIL", "an aborted session fails")

# the report
results = [RS.Result("R00", "PASS", ["port answers"], ["preflight"]), RS.Result("R07", "SKIPPED", ["needs a person"], []), RS.Result("R10", "MANUAL-FAIL", ["click"], [])]
text, ok = RS.render_report(results, "ab" * 32, "abc1234", "2026-12-18 10:00:00")
check(not ok and "FAILED" in text and "| R07 Sleep and wake while playing (exact resume) | SKIPPED |" in text and "must not be reported as passed" in text, "the report lists every row and fails on a manual fail")
text, ok = RS.render_report(results[:2], "ab" * 32, "abc1234", "x")
check(ok and "1 SKIPPED" in text, "skipped rows do not fail the run but are counted")

# reload plan (dry run): scp then quartus_pgm
r = subprocess.run([sys.executable, str(ROOT / "tools/dbg/release_suite.py"), "reload", "--sof", "/tmp/x.sof", "--dry-run"], capture_output=True, text=True)
check(r.returncode == 0 and "scp" in r.stdout and "quartus_pgm -m jtag" in r.stdout and "NOT change the firmware" in r.stdout, "reload --dry-run prints the copy and the quartus_pgm line")

# the dry run of the whole suite builds every session's Tcl without a Pocket (needs the Diagnostic ELF)
elf = ROOT / "work/diagnostics/player2/fw2.elf"
if elf.exists():
    r = subprocess.run([sys.executable, str(ROOT / "tools/dbg/release_suite.py"), "run", "--elf", str(elf), "--dry-run"], capture_output=True, text=True)
    check(r.returncode == 0 and "=== R07" in r.stdout and "proc slotv" in r.stdout and "cap_arm sleep_b" in r.stdout, f"run --dry-run plans every gate ({r.stderr[-200:]})")
else:
    print("note: no Diagnostic ELF built here, the whole-suite dry run was not exercised")

# mutants of the scorer: each must turn a green case red or a red case green
MUT = [("track id compare", 'id_b["v2"] != id_a["v2"]', 'id_b["v2"] == id_a["v2"]'),
       ("went back rule", "if pa + int(slack_s * rate) < pb:", "if False:"),
       ("wall clock rule", "pa > pb + int((wall_s + slack_s) * rate)", "False"),
       ("handled rule", "if not ((ap and ap[\"v2\"] > ap_b) or (sk and sk[\"v2\"] > sk_b)):", "if False:"),
       ("rejects rule", 'rej["v2"] > (seen(sb, "sleep_stat.rejects") or {"v2": 0})["v2"]', "False"),
       ("held rule", "if pos_a1 and pos_a1[\"seen\"] and pos_a1[\"delta\"] not in (None, 0) and pos_a1[\"delta\"] < 0x80000000:", "if False:"),
       ("real time rule", "if dt and not (0.5 * dt * rate <= adv <= 1.5 * dt * rate):", "if False:"),
       ("abort inconclusive", "if MG.abort_checks(ev_a) and not caps_a:", "if False:")]
CASES = [(before(), after(), {"wall_s": 10}, "PASS"), (before(), after(tid=9), {"wall_s": 10}, "FAIL"), (before(), after(pos=80 * RATE), {"wall_s": 10}, "FAIL"),
         (before(), after(pos=160 * RATE), {"wall_s": 10}, "FAIL"), (before(), after(applied=0), {"wall_s": 10}, "FAIL"), (before(), after(rejects=1), {"wall_s": 10}, "FAIL"),
         (before(), after(adv=0), {"wall_s": 10}, "FAIL"), (before(), after(adv=2 * RATE), {"held": True, "wall_s": 10}, "FAIL"),
         (before(), "ABORT no debug port answer: x\n", {"wall_s": 10}, "INCONCLUSIVE")]
for name, old, new in MUT:
    assert SRC.count(old) == 1, f"mutant text for {name} is not unique: {old}"
    ns = {"__name__": "mutant", "__file__": str(ROOT / "tools/dbg/release_suite.py")}
    exec(compile(SRC.replace(old, new), "release_suite_mutant", "exec"), ns)
    caught = any(ns["sleep_verdict"](b, a_, **kw)[0] != want for b, a_, kw, want in CASES) or \
        "reloaded" not in " ".join(ns["sleep_verdict"](before(), "ABORT no debug port answer: x\n", wall_s=10)[1])
    check(caught, f"mutant caught: {name}")

# R04's menu state is re-learned from the mp.tempo_idx a failed check stored, so a stale menu.json costs one retry and not the gate
MGm = RS.MG
st0 = MGm.MenuState(2, 3)
for idx, want in ((2, (0, 3)), (3, (2, 0)), (4, (2, 1)), (6, (2, 3)), (7, (2, 4)), (1, (2, 3)), (None, (2, 3)), (9, (2, 3))):
    n = MGm.state_from_tempo_idx(idx, st0)
    check((n.mode, n.sel) == want, f"tempo_idx {idx} gives menu state {want} (got {(n.mode, n.sel)})")
check("retried once" in SRC.split("def g_tempo")[1].split("def g_acct")[0] and "sync_menu" not in SRC, "R04 learns the real menu state from a failed check and retries once")

print("FAILED" if fails else "PASSED")
sys.exit(1 if fails else 0)
