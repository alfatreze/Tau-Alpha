#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Release test suite over the JTAG debug port: every release gate in one table, one command, one pass/fail report.

Built on tools/dbg/pocket_dbg.py (pad override, watch) and tools/dbg/mera_gates.py (the Mera gate sessions and their analysis). The Pocket runs a bitstream
with TAU_DBG_PORT (tools/sleep_dbg_qsf_append.txt) loaded over USB-Blaster, and the matching firmware on the card. Gates that need a person (sleep and wake
are done by the Pocket OS, the audio loopback needs the interface and a listener) stop with an exact instruction and continue on Enter.

  release_suite.py list                                  the gate table (id, kind, what decides it)
  release_suite.py run --elf ELF [--gates ID,ID|all] [--dry-run] [--non-interactive] [--soak-minutes N] [--report-dir DIR]
  release_suite.py reload --sof FILE [--dry-run]         load a bitstream over JTAG (copies the .sof to the VM, quartus_pgm); the card's firmware is NOT changed
  release_suite.py sleep-verdict --before LOG --after LOG [--held]     score two saved logs of the sleep gate (no Pocket needed)
  release_suite.py report --from-log LOG [LOG...]        the Mera analysis of saved logs (same as mera_gates.py report)

Results are PASS, FAIL, MANUAL-PASS / MANUAL-FAIL (a person answered), SKIPPED (not asked for, or --non-interactive) or INCONCLUSIVE (the log cannot decide it, for
example the debug port vanished because the Pocket reloaded the core at wake). The report (work/gates/release_<UTC>.md) also carries what was loaded: the ELF's
SHA-256 and the git commit, so the result can be copied into docs/project/AUDIT_TRAIL.md with the evidence label POCKET (JTAG-driven).

NOT RUN ON A POCKET YET: the mechanics are the ones of mera_gates.py (which has run); the sleep gate and the reload command are new and host-tested only
(sim/test_release_suite.py).
"""
import argparse, hashlib, json, subprocess, sys, time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mera_gates as MG
import pocket_dbg as D
import coverage_walk as CW

ROOT = MG.ROOT
OUT = MG.OUT
CLK_HZ = MG.CLK_HZ
SLEEP_OFFSETS = {"present": 0, "saves": 4, "loads": 8, "writes": 12, "applied": 16, "skipped": 20, "rejects": 24, "reason": 28, "seq": 32, "last_seq": 36, "pos_delta": 40}   # sleep_stat_t (fw2/transport/sleep_resume.h)
MG.GROUPS["NPS"] = ["np.id", "np.pos", "np.total", "np.rate"]
MG.GROUPS["SLA"] = ["sleep_stat.writes", "sleep_stat.applied", "sleep_stat.skipped", "sleep_stat.rejects"]
MG.GROUPS["SLB"] = ["sleep_stat.reason", "sleep_stat.seq", "sleep_stat.last_seq", "sleep_stat.loads"]
_resolve = MG.resolve


def _resolve_sleep(name, elf, header):
    if name.startswith("sleep_stat."):
        return D.symbol_addr(elf, "sleep_stat") + SLEEP_OFFSETS[name[len("sleep_stat."):]]
    return _resolve(name, elf, header)


MG.resolve = _resolve_sleep

# ---------------------------------------------------------------- results


@dataclass
class Result:
    gate: str
    status: str
    why: list
    logs: list


PASSING = ("PASS", "MANUAL-PASS")


@dataclass
class Gate:
    id: str
    title: str
    kind: str                     # auto | manual | mixed
    decides: str                  # the counter or observation that decides it
    run: Callable                 # run(ctx) -> Result
    long: bool = False            # only with --soak-minutes etc.


class Ctx:
    """what a gate needs: the arguments, the prompt function (None when non-interactive) and the dry-run flag"""

    def __init__(self, args, ask=None):
        self.a, self.ask, self.dry = args, ask, bool(getattr(args, "dry_run", False))


# ---------------------------------------------------------------- scoring helpers (pure, host-tested)


def _caps_of(text):
    ev = MG.attach_gates(MG.parse_log(text))
    return ev, MG.build_caps(ev)


def mera_verdict(text, name):
    """PASS/FAIL of one Mera-style gate log by the same rules as mera_gates.py report"""
    ev, _ = _caps_of(text)
    aborts = MG.abort_checks(ev)
    if aborts: return "FAIL", ["aborted: " + a for a in aborts]
    gates, _, _ = MG.analyse(ev)
    if not gates: return "INCONCLUSIVE", ["the log holds no gate"]
    status, why = "PASS", []
    for n, g in gates.items():
        if not n: continue
        v, w = MG.verdict(name if name in ("baseline", "final") else n, g)
        if v == "FAIL": status = "FAIL"; why += [f"{n}: {x}" for x in w]
    return status, why


def seen(cap, field):
    r = MG.fval(cap, field)
    return r if r and r["seen"] else None


def sleep_verdict(before_text, after_text, held=False, wall_s=None, slack_s=3.0):
    """Score the sleep gate from the two logs (captures NPS and SLA/SLB before and after the Pocket slept).

    Playing: after the wake the position must be at or after the last position read before the sleep, no further ahead than the wall clock allows
    (position read before + elapsed time * rate + slack), and it must be advancing at about real time (second read against first).
    Held: the position must not move between the two reads after the wake.
    Both: the same track id, no refused record, and either one wake applied or one skipped (the core never stopped; the Pocket restored state into it).
    A log without the debug port (an ABORT) means the Pocket reloaded the core at wake: INCONCLUSIVE, and the open question is answered.
    """
    why = []
    ev_b, caps_b = _caps_of(before_text)
    ev_a, caps_a = _caps_of(after_text)
    if MG.abort_checks(ev_a) and not caps_a:
        return "INCONCLUSIVE", ["no debug port answer after the wake: the Pocket reloaded the core (a JTAG-loaded bitstream is replaced); the wake itself cannot be scored by JTAG"]
    nb = [c for c in caps_b.values() if c["group"] == "NPS"]
    na = [c for c in caps_a.values() if c["group"] == "NPS"]
    sa_b = [c for c in caps_b.values() if c["group"] == "SLA"]
    sa_a = [c for c in caps_a.values() if c["group"] == "SLA"]
    if not (nb and na and sa_b and sa_a): return "INCONCLUSIVE", ["the logs lack the NPS and SLA captures"]
    nb, na, sb, sa = nb[-1], na[0], sa_b[-1], sa_a[0]
    id_b, id_a = seen(nb, "np.id"), seen(na, "np.id")
    pos_b, pos_a1, pos_a2 = seen(nb, "np.pos"), MG.fval(na, "np.pos"), seen(na, "np.pos")
    rate = (seen(nb, "np.rate") or seen(na, "np.rate") or {"v2": 0})["v2"]
    if not pos_b or not pos_a2 or not rate: return "INCONCLUSIVE", ["the position or the rate was not stored in the windows (the watch only sees stored words)"]
    status = "PASS"
    if id_b and id_a and id_b["v2"] != id_a["v2"]: status = "FAIL"; why.append(f"track id {id_b['v2']} before, {id_a['v2']} after")
    rej = seen(sa, "sleep_stat.rejects")
    if rej and rej["v2"] > (seen(sb, "sleep_stat.rejects") or {"v2": 0})["v2"]: status = "FAIL"; why.append("a record was refused (sleep_stat.rejects rose)")
    ap, sk = seen(sa, "sleep_stat.applied"), seen(sa, "sleep_stat.skipped")
    ap_b, sk_b = (seen(sb, "sleep_stat.applied") or {"v2": 0})["v2"], (seen(sb, "sleep_stat.skipped") or {"v2": 0})["v2"]
    if not ((ap and ap["v2"] > ap_b) or (sk and sk["v2"] > sk_b)):
        status = "FAIL" if status != "FAIL" else status
        why.append("neither applied nor skipped rose: the firmware never handled a wake (no 00A4 load, or the record was not written)")
    pb, pa = pos_b["v2"], pos_a2["v2"]
    if held:
        if pos_a1 and pos_a1["seen"] and pos_a1["delta"] not in (None, 0) and pos_a1["delta"] < 0x80000000:
            status = "FAIL"; why.append(f"held, but the position moved by {pos_a1['delta']} pairs after the wake")
        if pa < pb: status = "FAIL"; why.append(f"held: the position went back by {(pb - pa) / rate:.2f} s")
    else:
        if pa + int(slack_s * rate) < pb: status = "FAIL"; why.append(f"the position went back by {(pb - pa) / rate:.2f} s against the last read before the sleep")
        if wall_s is not None and pa > pb + int((wall_s + slack_s) * rate): status = "FAIL"; why.append("the position is further ahead than the wall clock allows")
        if pos_a1 and pos_a1["seen"] and pos_a1["delta"] is not None:
            dt = MG.cap_seconds(na)
            adv = pos_a1["delta"]
            if dt and not (0.5 * dt * rate <= adv <= 1.5 * dt * rate): status = "FAIL"; why.append(f"not playing at real time after the wake (advanced {adv / rate:.2f} s in {dt:.2f} s)")
    if status == "PASS": why.append(f"track kept, position {pb / rate:.1f} s before and {pa / rate:.1f} s after, {'applied' if ap and ap['v2'] > ap_b else 'skipped'}")
    return status, why


# ---------------------------------------------------------------- the gates


def run_sessions(ctx, plans):
    texts, logs = [], []
    for p in plans:
        t = MG.execute(p, ctx.dry)
        texts.append(t)
        logs.append(f"{p.gate}")
    return texts, logs


def g_preflight(ctx):
    p = MG.Plan("preflight", ctx.a.elf, ctx.a.header); p.begin("port answers, firmware identified")
    p.probe("pre"); p.cap("POS", 1.0, 2.0); p.end()
    if ctx.dry: MG.execute(p, True); return Result("R00", "SKIPPED", ["dry run"], [])
    text = MG.execute(p, False)
    ev, caps = _caps_of(text)
    if MG.abort_checks(ev) or not caps: return Result("R00", "FAIL", ["the debug port did not answer: load the TAU_DBG_PORT bitstream (release_suite.py reload) and start the core"], ["preflight"])
    return Result("R00", "PASS", ["port answers"], ["preflight"])


def g_baseline(ctx):
    text = MG.execute(MG.gate_window(ctx.a, "baseline"), ctx.dry)
    if ctx.dry: return Result("R01", "SKIPPED", ["dry run"], [])
    v, w = mera_verdict(text, "baseline"); return Result("R01", v, w, ["baseline"])


def g_seek(ctx):
    texts = [MG.execute(MG.gate_seek_a(ctx.a), ctx.dry), MG.execute(MG.gate_seek_b(ctx.a), ctx.dry)]
    if ctx.dry: return Result("R02", "SKIPPED", ["dry run"], [])
    res = [mera_verdict(t, n) for t, n in zip(texts, ("seek", "seekb"))]
    st = "FAIL" if any(r[0] == "FAIL" for r in res) else "PASS"
    return Result("R02", st, [x for r in res for x in r[1]], ["seek", "seekb"])


def g_album(ctx):
    text = MG.execute(MG.gate_album_chunk(ctx.a, 8, True), ctx.dry)
    t2 = MG.execute(MG.gate_album_prev(ctx.a, 3), ctx.dry)
    if ctx.dry: return Result("R03", "SKIPPED", ["dry run"], [])
    r = [mera_verdict(text, "album"), mera_verdict(t2, "albump")]
    return Result("R03", "FAIL" if any(x[0] == "FAIL" for x in r) else "PASS", [w for x in r for w in x[1]], ["album", "albump"])


def g_coverage(ctx):
    a = ctx.a
    if not getattr(a, "coverage", None): return Result("R12", "SKIPPED", ["no --coverage MANIFEST given (tools/coverage_plan.py writes it)"], [])
    entries = CW.load_manifest(a.coverage)
    status, why, logs, tab = CW.run_walk(a, entries, a.coverage_from, a.coverage_to, ctx.dry)
    if tab:
        OUT.mkdir(parents=True, exist_ok=True)
        tp = OUT / f"coverage_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.md"
        tp.write_text(tab); why.append(f"per-track table: {tp}")
    return Result("R12", status, why, logs)


def g_tempo(ctx):
    why, logs, st_all = [], [], "PASS"
    for target in ("1.25", "1.75"):
        p, st = MG.gate_tempo(ctx.a, target)
        text = MG.execute(p, ctx.dry)
        if ctx.dry: continue
        ok, ti = MG.verify_nav(text, target); MG.save_menu(st)
        if not ok:                                     # the remembered stretch speed was stale: the index the Pocket stored is where the cursor really ended, so learn it and retry once
            real = MG.state_from_tempo_idx(ti["v2"] if ti and ti.get("seen") else None, st)
            if (real.mode, real.sel) != (st.mode, st.sel):
                why.append(f"{target}x: the remembered menu state {(st.mode, st.sel)} was stale (the Pocket stored tempo index {ti['v2']}); retried once from {(real.mode, real.sel)}")
                MG.save_menu(real)
                p, st = MG.gate_tempo(ctx.a, target)
                text = MG.execute(p, ctx.dry)
                ok, ti = MG.verify_nav(text, target); MG.save_menu(st)
        v, w = mera_verdict(text, "tempo" + target.replace(".", ""))
        if not ok: v = "FAIL"; w = w + [f"tempo_idx check failed ({ti})"]
        if v == "FAIL": st_all = "FAIL"
        why += [f"{target}x: {x}" for x in w]; logs.append("tempo" + target.replace(".", ""))
    p, st = MG.gate_restore(ctx.a); text = MG.execute(p, ctx.dry)
    if ctx.dry: return Result("R04", "SKIPPED", ["dry run"], [])
    ok, ti = MG.verify_nav(text, "1.00"); MG.save_menu(st)
    if not ok: st_all = "FAIL"; why.append(f"restore to 1.00x failed ({ti})")
    return Result("R04", st_all, why, logs + ["tempo100"])


def g_acct(ctx):
    text = MG.execute(MG.gate_acct(ctx.a), ctx.dry)
    if ctx.dry: return Result("R05", "SKIPPED", ["dry run"], [])
    v, w = mera_verdict(text, "acct"); return Result("R05", v, w, ["acct"])


def g_soak(ctx):
    minutes = getattr(ctx.a, "soak_minutes", 0) or 0
    if minutes <= 0: return Result("R06", "SKIPPED", ["not asked for: pass --soak-minutes N (60 for the release soak)"], [])
    if ctx.dry: MG.execute(MG.gate_soak_chunk(ctx.a, 1), True); return Result("R06", "SKIPPED", ["dry run"], [])
    t_start, done, why, status = time.time(), 0.0, [], "PASS"
    while time.time() - t_start < minutes * 60:
        text = MG.execute(MG.gate_soak_chunk(ctx.a, 9), False)
        v, w = mera_verdict(text, "soak")
        if v == "FAIL": status = "FAIL"; why += w; break
        done = time.time() - t_start
        print(f"soak {done / 60:.1f} of {minutes:.0f} min", flush=True)
    return Result("R06", status, why or [f"{minutes:.0f} min clean"], ["soak"])


def _sleep_gate(ctx, gid, held):
    if ctx.ask is None: return Result(gid, "SKIPPED", ["needs a person (sleep and wake are done by the Pocket OS): not run with --non-interactive"], [])
    pb = MG.Plan("sleep_b", ctx.a.elf, ctx.a.header); pb.begin("before the sleep")
    pb.cap("NPS", 1.0, 2.0); pb.cap("SLA", 1.0, 2.0); pb.cap("SLB", 1.0, 2.0); pb.end()
    if ctx.dry: MG.execute(pb, True); return Result(gid, "SKIPPED", ["dry run"], [])
    state = "paused (held)" if held else "playing"
    ctx.ask(f"[{gid}] Put the Pocket in this state: a track {state}, seek into it a little. Press Enter when it is ready.")
    tb = MG.execute(pb, False)
    t_read = time.time()
    ctx.ask(f"[{gid}] Now press the power button to SLEEP the Pocket, wait about 10 s, wake it, wait for the screen. Press Enter once it is awake.")
    wall = time.time() - t_read
    pa = MG.Plan("sleep_a", ctx.a.elf, ctx.a.header); pa.begin("after the wake")
    pa.cap("NPS", 1.0, 3.0); pa.cap("SLA", 1.0, 2.0); pa.cap("SLB", 1.0, 2.0); pa.end()
    try: ta = MG.execute(pa, False)
    except SystemExit as e: ta = "ABORT no debug port answer: " + str(e)
    v, w = sleep_verdict(tb, ta, held=held, wall_s=wall)
    return Result(gid, v, w, ["sleep_b", "sleep_a"])


def g_sleep(ctx): return _sleep_gate(ctx, "R07", held=False)
def g_sleep_held(ctx): return _sleep_gate(ctx, "R08", held=True)


def g_final(ctx):
    text = MG.execute(MG.gate_window(ctx.a, "final"), ctx.dry)
    if ctx.dry: return Result("R09", "SKIPPED", ["dry run"], [])
    v, w = mera_verdict(text, "final"); return Result("R09", v, w, ["final"])


def _manual(gid, prompt):
    def run(ctx):
        if ctx.ask is None: return Result(gid, "SKIPPED", ["needs a person: not run with --non-interactive"], [])
        ans = ctx.ask(prompt + " Answer p (pass), f (fail) or s (skip), then optionally a note:").strip().lower()
        note = ans[1:].strip()
        if ans.startswith("p"): return Result(gid, "MANUAL-PASS", [note] if note else [], [])
        if ans.startswith("f"): return Result(gid, "MANUAL-FAIL", [note or "no note"], [])
        return Result(gid, "SKIPPED", [note or "skipped by the tester"], [])
    return run


GATES = [
    Gate("R00", "Preflight: debug port answers", "auto", "ISSP port read and one watch capture", g_preflight),
    Gate("R01", "Baseline window (2 min, 9 counter groups)", "auto", "no hard counter moves; no steady-state under-run; window slots advance", g_baseline),
    Gate("R02", "Seeks inside a track and near the end (gapless / drain)", "auto", "seeks, seek_fail, errors, acct_bad over 10 seek actions and 2 landings", g_seek),
    Gate("R03", "Album walk: next x8, previous x3", "auto", "per-track decode share, resyncs, errors at each start", g_album),
    Gate("R04", "Tempo 1.25x and 1.75x, back to 1.00x", "auto", "tempo_idx matches the menu; decode load stays in budget; no under-run", g_tempo),
    Gate("R05", "Accounting around landings near the end", "auto", "acct_bad stays 0 across 3 boundaries", g_acct),
    Gate("R06", "Soak (60 min)", "auto", "no hard counter, no steady-state under-run, slots keep advancing", g_soak, long=True),
    Gate("R07", "Sleep and wake while playing (exact resume)", "mixed", "same track id; position within the wall clock; applied or skipped rose; rejects 0", g_sleep),
    Gate("R08", "Sleep and wake while held", "mixed", "same track id; position unchanged after the wake; applied or skipped rose", g_sleep_held),
    Gate("R09", "Final window (after everything above)", "auto", "same rules as R01: nothing drifted", g_final),
    Gate("R10", "Audio quality: loopback clicks, dropouts, level", "manual", "tools/lab/cymo_loopback.py track on the recording (Audient EVO 4)", _manual("R10", "Record a track change and a seek on the loopback and run cymo_loopback.py track. Any click or dropout?")),
    Gate("R11", "Screen: seek bar, time, queue, art (look at it)", "manual", "full-height seek bar, time and total correct, art shown, queue order", _manual("R11", "Check the Now Playing screen against docs/guide/QA_PLAN.md.")),
    Gate("R12", "Coverage walk: every supported format, seeks and boundaries (about 45 min)", "auto", "per track: no hard counter, no steady-state under-run, the format on the Pocket is the planned one; resyncs are WARN", g_coverage, long=True),
]
BY_ID = {g.id: g for g in GATES}

# ---------------------------------------------------------------- report


def identify(elf):
    h = ""
    try: h = hashlib.sha256(Path(elf).read_bytes()).hexdigest()
    except OSError: h = "unreadable"
    try: c = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError: c = "?"
    return h, c


def render_report(results, elf_sha, commit, started):
    n = {s: 0 for s in ("PASS", "FAIL", "MANUAL-PASS", "MANUAL-FAIL", "SKIPPED", "INCONCLUSIVE")}
    for r in results: n[r.status] = n.get(r.status, 0) + 1
    ok = not (n["FAIL"] or n["MANUAL-FAIL"])
    lines = [f"# Release suite {started} (UTC)", "", f"Firmware ELF SHA-256 `{elf_sha}`, tree `{commit}`. Evidence label: POCKET (JTAG-driven; manual rows answered by a person).", "",
             f"**Overall: {'NO FAILURES' if ok else 'FAILED'}** ({', '.join(f'{v} {k}' for k, v in n.items() if v)})", "",
             "| Gate | Result | Notes |", "|---|---|---|"]
    for r in results:
        g = BY_ID[r.gate]
        lines.append(f"| {g.id} {g.title} | {r.status} | {'; '.join(r.why) or '-'} |")
    lines += ["", "Logs: " + ", ".join(sorted({x for r in results for x in r.logs})) + " (work/gates/)", "",
              "Rows marked SKIPPED or INCONCLUSIVE were not decided and must not be reported as passed."]
    return "\n".join(lines) + "\n", ok


def reload_cmd(sof, dry):
    sof = Path(sof)
    remote = f"/tmp/{sof.name}"
    steps = [["scp", "-i", D.VM[2], "-P", "2222", str(sof), f"taualpha@127.0.0.1:{remote}"],
             D.VM + [f"export PATH={D.SC_PATH}:$PATH; quartus_pgm -m jtag -o 'p;{remote}'"]]
    for s in steps:
        print("$", " ".join(s))
        if not dry and subprocess.run(s).returncode: raise SystemExit("reload failed")
    print("loaded over JTAG: this does NOT change the firmware on the card, and a Pocket menu reload replaces it (B-190)")


# ---------------------------------------------------------------- main


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run"); r.add_argument("--elf", required=True); r.add_argument("--header", default=str(ROOT / "fw2/transport/mp3play.h"))
    r.add_argument("--gates", default="all"); r.add_argument("--dry-run", action="store_true"); r.add_argument("--non-interactive", action="store_true")
    r.add_argument("--soak-minutes", type=float, default=0.0); r.add_argument("--report-dir", default=str(OUT)); r.add_argument("--stop-on-fail", action="store_true")
    r.add_argument("--coverage", default=None); r.add_argument("--coverage-from", type=int, default=0); r.add_argument("--coverage-to", type=int, default=None)
    rl = sub.add_parser("reload"); rl.add_argument("--sof", required=True); rl.add_argument("--dry-run", action="store_true")
    sv = sub.add_parser("sleep-verdict"); sv.add_argument("--before", required=True); sv.add_argument("--after", required=True); sv.add_argument("--held", action="store_true")
    rp = sub.add_parser("report"); rp.add_argument("--from-log", nargs="+", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for g in GATES: print(f"{g.id}  {g.kind:6s} {g.title}\n       decides: {g.decides}")
        return 0
    if a.cmd == "reload": reload_cmd(a.sof, a.dry_run); return 0
    if a.cmd == "sleep-verdict":
        v, w = sleep_verdict(Path(a.before).read_text(), Path(a.after).read_text(), held=a.held); print(v, *w, sep="\n  "); return 0 if v == "PASS" else 1
    if a.cmd == "report": return MG.main(["report", "--from-log", *a.from_log])
    ids = [g.id for g in GATES if not g.long or (g.id == "R12" and a.coverage) or (g.id != "R12" and a.soak_minutes > 0)] if a.gates == "all" else a.gates.split(",")
    for i in ids:
        if i not in BY_ID: raise SystemExit(f"unknown gate {i}: see 'list'")
    ctx = Ctx(a, None if a.non_interactive else ((lambda m: "") if a.dry_run else (lambda m: input(m + "\n> "))))
    started = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    results = []
    for i in ids:
        g = BY_ID[i]
        print(f"=== {g.id} {g.title}", flush=True)
        try: res = g.run(ctx)
        except SystemExit as e: res = Result(g.id, "FAIL", [f"session failed: {e}"], [])
        print(f"    -> {res.status} {'; '.join(res.why)}", flush=True)
        results.append(res)
        if a.stop_on_fail and res.status in ("FAIL", "MANUAL-FAIL"): print("stopping at the first failure (--stop-on-fail)"); break
    if a.dry_run: return 0
    sha, commit = identify(a.elf)
    text, ok = render_report(results, sha, commit, started)
    Path(a.report_dir).mkdir(parents=True, exist_ok=True)
    p = Path(a.report_dir) / f"release_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.md"
    p.write_text(text); print(text); print("report:", p)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
