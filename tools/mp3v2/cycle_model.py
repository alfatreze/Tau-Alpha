#!/usr/bin/env python3
"""Mera WP-20: the dec_pct cycle model (own code, Tau Alpha). HOST MODEL ONLY: nothing here ran on a Pocket.

What is modelled. The whole decoder (tools/mp3v2/decode_rv32.c: one mp3v2_decode_frame call per frame, the window unit stubbed with RAM registers as in WP-17)
built for rv32im -O2 as fw2/build.sh builds it, with MP3V2_COLD_SECTION, linked by tools/mp3v2/model_link.ld so the cold image is a separate range; run on
tools/mp3_v2_measure/rvprof.c with:
  * the review's VexRiscv-like instruction cycle model (load-use, mul latency, branches, jumps);
  * the CPU's 4 KiB direct-mapped I$ and D$ (32 B lines, write-through, no write-allocate), miss penalty 12 cycles (the review's 10-15);
  * the cold image's PSRAM cost: an I$ miss in .cold_text costs 253 cycles (a line fill, B-047's RTL measurement, 31.6 cycles per instruction word), a load from
    .cold_data 32 cycles (uncached data window, KB-040).
Calibration (not invented here; plan section 2.1, the expert review's MEASURED ratio against B-591): Pocket cycles = cache-model cycles x 1.15, or cacheless-model
cycles x 1.3, each +/-10 %. dec_pct = Pocket cycles per frame / cycles per frame period (CLK 66.67 MHz x spf / rate) x 100; 1 % = 17.4 k cycles at 44.1 kHz.
The same simulator and factors applied to Helix as Player 2 ships it (tools/mp3_v2_measure/measure.py, mode p2, the shipped stub) on the same files give Helix's
modelled dec_pct, which must land near the plan's "about 24 %": that is the check that the calibration transfers. A third estimate scales the plan's Helix 24 %
by the Mera/Helix ratio of the cache-model cycles on the same files (the ratio method: the factor cancels).
Not modelled (stated): cache pollution by the main loop, audio ISR and UI between frames (inside the review's x1.15 factor), PSRAM contention with the data window.
The unit's BUSY time (--busy; off by default, so the WP-20 numbers stay reproducible): tau_mp3_poly.sv's sequencer is busy UNIT_BUSY_CLK = 4,691 clocks per slot
(2 x (97 + 73 + 15 x 145) + 1; ABI doc section 7; sim/test_mp3v2_unit_busy.py re-derives it from the RTL) and 1,025 after a clear, on the SoC clock, which is the CPU's
clock (tau_soc.v). The unit is stereo-only: a mono slot costs the same 4,691. rvprof stalls a poll of ST until the unit is done; the busy time is given in MODEL cycles,
unit_busy(F) = 4,691 / F, because the model's cycles are multiplied by F (1.15 cache, 1.3 cacheless) afterwards while the unit's clocks are real clocks. Both decoders use
the same model on the same register layout (Mera's backend_rv32_regs.h, Helix's poly_stub.c).

  cycle_model.py report [--frames N] [--files K] [--json OUT] [--busy]   Mera on the library + Helix and Mera on the review's five files; dec_pct vs the 20 % gate

  cycle_model.py track PATH [--frames N] [--bus] [--miss N]       Mera and Helix on one file (cache model, x1.0 and x1.15); --bus applies the B-1213 measured bus costs

  cycle_model.py paths  [--frames N] [--files K]                  per-frame calls of the IMDCT paths (long_sb, short_sb, long_fast, short_fast, zero_sb)
  cycle_model.py coldpaths [--frames N] [--files K]               cost of long_sb/short_sb in the cold image: library as is, and forced worst case
  cycle_model.py slowpaths [--frames N] [--files K]               B-1215: DCT32 rescales and IMDCT exact-path subbands per frame and their cycles (--bus, miss 20)
Library: mera_elf(), run_mera(elf, path, frames) -> dict, helix(files, frames) -> dict."""
import bisect, hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for d in ("tools", "tools/mp3_v2", "tools/mp3v2", "tools/mp3_v2_measure"):
    if str(ROOT / d) not in sys.path: sys.path.insert(0, str(ROOT / d))
import decode_check as D
import toolchain
NM = str(toolchain.riscv_bin() / "riscv-none-elf-nm")
CLK = 66.67e6
F_CACHE, F_NOCACHE = 1.15, 1.30          # plan 2.1: model to Pocket, MEASURED vs B-591 (+/-10 %)
IMISS = DMISS = 12
COLD_IMISS, COLD_LOAD = 253, 32
HELIX_PLAN_PCT = 24.0                    # plan section 1: Helix about 24 % modelled for stereo
GATE_PCT = 20.0
UNIT_BUSY_CLK = 2 * (97 + 73 + 15 * 145) + 1   # 4,691: tau_mp3_poly.sv sequencer per slot (ABI doc section 7; measured 4,691 busy states in iverilog)
UNIT_CLEAR_CLK = 1025                         # clear: 1,024 zeroing states + 1 (ABI doc section 6)


def unit_busy(factor, clk=UNIT_BUSY_CLK):
    """the unit's busy time in MODEL cycles for a run whose cycles are later multiplied by factor (real clocks / factor)"""
    return int(round(clk / factor))


def unit_base(elf):
    """address of the stub's RAM register array (Mera: mera_rv32_regs, Helix: poly_regs), or None"""
    for l in subprocess.run([NM, "-S", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4 and p[3] in ("mera_rv32_regs", "poly_regs"): return int(p[0], 16)
    return None


def unit_args(elf, factor):
    return ["--unit-base", hex(unit_base(elf)), "--unit-busy", str(unit_busy(factor)), "--unit-clear", str(unit_busy(factor, UNIT_CLEAR_CLK))]


# B-1213 (sim/run_soc_cycles.py, the real VexRiscv + tau_soc in simulation): load-use stall 2, a store right after a store +1, a load of the same word within 2 instructions of a store +5,
# an uncached-alias load 4 (the stream: FILEBUF, 0x400000 up, is read through 0xC0000000 in Player 2), a window-unit (MMIO) load 4 and store 1, an uncached/MMIO load right after a store +1.
BUS_MEASURED = ["--loaduse", "2", "--store-after-store", "1", "--st-ld-same", "5", "--st-ld-bus", "1", "--uc-ld", "4", "--mmio-ld", "4", "--mmio-st", "1"]
# the stream's RAM in both harnesses (decode_rv32.c, harness.c, stream_rv32.c's ring at 0x500000). B-1221: the range ends at the cold image (0x800000); it used to run to
# 0x1000000 and so took in the model's stack (model_link.ld, _stack_top 0xD00000), charging every stack load as an uncached 4-cycle read that skips the D$, while the
# firmware's stack is in cached BRAM
FILEBUF_LO, FILEBUF_HI = 0x00400000, 0x00800000


def unit_regs(elf):
    """(address, size) of the stub's register array: the window unit's registers, MMIO on the real SoC"""
    for l in subprocess.run([NM, "-S", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4 and p[3] in ("mera_rv32_regs", "poly_regs"): return int(p[0], 16), int(p[1], 16)
    return None


def bus_args(elf):
    """rvprof options that give the stream the uncached-alias cost and the window unit's registers the MMIO cost, with the measured bus costs (BUS_MEASURED)"""
    a = ["--uc", hex(FILEBUF_LO), hex(FILEBUF_HI)] + BUS_MEASURED
    u = unit_regs(elf)
    if u: a += ["--mmio", hex(u[0]), hex(u[0] + max(u[1], 4))]
    return a


UNIT_RE = re.compile(r"\[unit gos (\d+) clears (\d+) wait (\d+) clear_wait (\d+) idle (\d+) busy_pushes (\d+)\]")
UNIT_KEYS = ("gos", "clears", "wait", "clear_wait", "idle", "busy_pushes")
PATHS = ("long_sb", "short_sb", "long_fast", "short_fast", "zero_sb", "alias", "finish", "fc_intensity")


def rvprof_bin():
    src = ROOT / "tools/mp3_v2_measure/rvprof.c"
    exe = D.OUT / ("rvprof_" + hashlib.sha256(src.read_bytes()).hexdigest()[:12])
    if not exe.exists():
        D.OUT.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cc", *D._sdk(), "-O2", "-o", str(exe), str(src)], check=True, capture_output=True)
    return exe


STREAM_HARNESS = HERE / "stream_rv32.c"


def mera_elf(src_dir=None, defines=(), stream=False, cores=None):
    """stream=True: the player's timed region (B-1214, tools/mp3v2/stream_rv32.c: mp3d_step over a 24 KB ring in the uncached alias range); cores: its fw2/cores dir"""
    return D.rv32_build(defines=["MP3V2_COLD_SECTION", *defines], src_dir=src_dir, link=HERE / "model_link.ld", profile=False,
                        harness=STREAM_HARNESS if stream else None, cores=cores)


def symbols(elf):
    syms, marks = [], {}
    for l in subprocess.run([NM, "-S", "-n", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4 and p[2] in "tTwW": syms.append((int(p[0], 16), int(p[1], 16), re.sub(r"\.(constprop|isra|part)\.\d+", "", p[3])))
        elif len(p) == 3: marks[p[2]] = int(p[0], 16)
    return sorted(syms), marks


def file_rate(path):
    import stream_builder as SB
    d = Path(path).read_bytes(); a, b = SB.skip_container(d)
    for p in range(a, min(b, a + 65536) - 4):
        h = SB.parse_header(d[p:p + 4])
        if h: return SB.RATES[h["ri"]]
    return 44100


def run_mera(elf, path, frames=150, cache=True, data=None, busy=False, extra=(), miss=None):
    """-> {'rows': [(instr, cycles, status, ch, spf)], 'per': {fn: {n, c, calls, im, dm}}, 'tot': {...}, 'rate'}"""
    syms, marks = symbols(elf); starts = [s[0] for s in syms]
    data = data if data is not None else D.truncate_frames(path, frames)
    cold = ["--cold-text", hex(marks["_cold_text_lo"]), hex(marks["_cold_text_hi"]), "--cold-data", hex(marks["_cold_data_lo"]), hex(marks["_cold_data_hi"]),
            "--cold-imiss", str(COLD_IMISS), "--cold-load", str(COLD_LOAD)]
    with tempfile.TemporaryDirectory() as td:
        inp = Path(td) / "in.bin"; inp.write_bytes(data); prof = Path(td) / "prof.txt"
        cmd = [str(rvprof_bin()), str(elf), str(inp), str(prof)] + (["--cache", "--imiss", str(miss or IMISS), "--dmiss", str(miss or DMISS)] if cache else []) + cold + list(extra)
        if busy: cmd += unit_args(elf, F_CACHE if cache else F_NOCACHE)
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode: raise RuntimeError("rvprof: " + r.stderr[-400:])
        per = {}
        for l in prof.read_text().splitlines():
            f = l.split(); pc = int(f[0], 16); n, c, im, dm = int(f[2]), int(f[3]), int(f[5]), int(f[6])
            i = bisect.bisect_right(starts, pc) - 1
            name = syms[i][2] if i >= 0 and pc < syms[i][0] + max(syms[i][1], 4) else "?"
            e = per.setdefault(name, dict(n=0, c=0, calls=0, im=0, dm=0, cold=pc >= marks["_cold_text_lo"], pcs=[]))
            e["pcs"].append((n, c))
            e["n"] += n; e["c"] += c; e["im"] += im; e["dm"] += dm
            if i >= 0 and pc == syms[i][0]: e["calls"] += n
    o = {}
    for tok in r.stdout.split():
        if "=" in tok:
            k, v = tok.split("=", 1); o[k] = [int(x) for x in v.split(",") if x]
    m = re.search(r"imiss (\d+) dmiss (\d+)", r.stderr); mc = re.search(r"cold fills (\d+) cold loads (\d+)", r.stderr)
    tot = dict(imiss=int(m.group(1)), dmiss=int(m.group(2)), cold_fills=int(mc.group(1)) if mc else 0, cold_loads=int(mc.group(2)) if mc else 0)
    mu = UNIT_RE.search(r.stderr)
    if mu: tot["unit"] = dict(zip(UNIT_KEYS, map(int, mu.groups())))
    rows = list(zip(o["T"], o["K"], [s - 8 for s in o["S"]], o["C"], o["P"]))
    return dict(rows=rows, per=per, tot=tot, rate=file_rate(path) if path else 44100, keys=o)


def pct(cyc, rate, spf, factor):
    return 100.0 * cyc * factor / (CLK * spf / rate)


def summarise(runs):
    """runs: list of (run_mera result with cache, cacheless result) -> stereo / mono statistics of the OK MPEG-1 frames"""
    out = {}
    for key, nch in (("stereo", 2), ("mono", 1)):
        ins, cyc, cyc0, pc, pc0 = [], [], [], [], []
        for rc, r0 in runs:
            for (t, k, s, c, p), (_, k0, _, _, _) in zip(rc["rows"], r0["rows"]):
                if s == 0 and c == nch and p == 1152:
                    ins.append(t); cyc.append(k); cyc0.append(k0)
                    pc.append(pct(k, rc["rate"], p, F_CACHE)); pc0.append(pct(k0, rc["rate"], p, F_NOCACHE))
        if not ins: out[key] = None; continue
        A = lambda v: np.array(v, dtype=np.float64)
        ins, cyc, cyc0, pc, pc0 = map(A, (ins, cyc, cyc0, pc, pc0))
        out[key] = dict(frames=int(len(ins)), instr_mean=ins.mean(), cyc_mean=cyc.mean(), cyc_p99=float(np.percentile(cyc, 99)), cyc_max=cyc.max(),
                        cyc_nocache_mean=cyc0.mean(), pct_cache_mean=pc.mean(), pct_cache_p99=float(np.percentile(pc, 99)), pct_cache_max=pc.max(),
                        pct_nocache_mean=pc0.mean(), pct_nocache_p99=float(np.percentile(pc0, 99)))
    return out


def misses(runs, nch):
    """I$/D$ misses and cold fills per OK frame of one channel count (whole run totals divided by the run's frames: init and the first cold frame included)"""
    im = dm = cf = fr = 0
    for rc, _ in runs:
        n = sum(1 for (_, _, s, c, p) in rc["rows"] if c == nch)
        if not n or n < len(rc["rows"]) // 2: continue
        im += rc["tot"]["imiss"]; dm += rc["tot"]["dmiss"]; cf += rc["tot"]["cold_fills"] + rc["tot"]["cold_loads"]; fr += len(rc["rows"])
    return dict(imiss=im / fr, dmiss=dm / fr, cold=cf / fr) if fr else None


def slack(runs, nch):
    """the unit's per-slot balance over the runs whose frames are mostly nch channels (cache runs): CPU wait and unit idle per slot, in POCKET clocks (model x F_CACHE)"""
    g = w = i = 0
    for rc, _ in runs:
        u = rc["tot"].get("unit")
        n = sum(1 for (_, _, s, c, p) in rc["rows"] if c == nch)
        if not u or not n or n < len(rc["rows"]) // 2: continue
        g += u["gos"]; w += u["wait"]; i += u["idle"]
    return dict(slots=g, wait=w * F_CACHE / g, idle=i * F_CACHE / g) if g else None


def helix(files, frames, busy=False, bus=False, miss=None):
    """Helix as Player 2 ships it (measure.py mode p2, the shipped stub) on the same files: per file {instr, cyc (cache), cyc0 (cacheless), imiss, dmiss, rate, ch}.
    busy: the unit's busy time modelled (rvprof --unit-*); the cacheless figure is then a run of its own (the wait depends on the timing, so it cannot be derived
    from the cache run by removing the miss penalties)."""
    import measure as MS
    out_dir = D.OUT / "helix_model"
    elf = MS.build(out_dir, frames, "p2", "shipped")
    res = {}
    for f in files:
        r = MS.run(out_dir, elf, f, True, miss or IMISS, miss or DMISS, rvprof=rvprof_bin(), extra=(unit_args(elf, F_CACHE) if busy else []) + (bus_args(elf) if bus else []))
        nf = r["frames"]
        cyc0 = (r["cycles"] - (miss or IMISS) * r["imiss"] - (miss or DMISS) * r["dmiss"]) / nf
        if busy: cyc0 = MS.run(out_dir, elf, f, False, rvprof=rvprof_bin(), extra=unit_args(elf, F_NOCACHE))["cycles"] / nf
        res[str(f)] = dict(instr=r["instr"] / nf, cyc=r["cycles"] / nf, cyc0=cyc0, imiss=r["imiss"] / nf,
                           dmiss=r["dmiss"] / nf, rate=file_rate(f), info=r["info"], unit=r.get("unit"), frames=nf)
    return res


def review_files():
    import measure as MS
    return [(row[0], MS.library_file(row[1])) for row in MS.REVIEW_ROWS]


def paths(files, frames, elf=None):
    """per OK frame: calls of the IMDCT paths and their instructions, stereo and mono, plus the worst frame's long_sb + short_sb instructions"""
    elf = elf or mera_elf()
    agg = {}; worst = 0; nfr = 0; frames_with = 0
    for f in files:
        data = D.truncate_frames(f, frames)
        # per-frame worst case: run frame by frame would be slow; instead the run's totals per frame and, for the worst case, the per-frame cycle list of a build
        r = run_mera(elf, f, frames, cache=False, data=data)
        nfr += len(r["rows"])
        for fn in PATHS:
            e = r["per"].get(fn)
            if e:
                a = agg.setdefault(fn, dict(calls=0, n=0)); a["calls"] += e["calls"]; a["n"] += e["n"]
    return dict(frames=nfr, per_frame={fn: dict(calls=a["calls"] / nfr, instr=a["n"] / nfr) for fn, a in agg.items()})


FAST_CALLS = ("if (s == 0 && !((st->wide >> sb) & 1)) long_fast", "else if (s == 0 && !((st->wide >> sb) & 1)) short_fast")


def variant(cold_fns=(), force_exact=False):
    """a scratch tree whose imdct.c puts cold_fns in .cold_text and, with force_exact, sends EVERY nonzero subband to long_sb/short_sb (a timing model of a loud
    master where every block scale is s > 0: the output differs, the cost is the worst case of the exact paths)"""
    td = Path(tempfile.mkdtemp(prefix="mera_wp20_")); D.tree(td)
    p = td / "fw2/decode/mp3v2/imdct.c"; s = p.read_text()
    for fn in cold_fns:
        a = "__attribute__((noinline)) static void %s(" % fn
        assert a in s, fn
        s = s.replace(a, "__attribute__((noinline, section(\".cold_text\"))) static void %s(" % fn)
    if force_exact:
        for c in FAST_CALLS:
            assert c in s
            s = s.replace(c, c.split("(s == 0")[0] + "(0) " + c.split(") ")[-1])
    p.write_text(s)
    return td


def coldpaths(files, frames=150):
    """the cost of moving long_sb and short_sb to the cold image: per-frame cycle difference (cache model) cold minus hot, on the library as it is and with every
    nonzero subband forced through the exact paths (the worst case)"""
    out = {}
    for force in (False, True):
        hot, cold = mera_elf(src_dir=variant((), force)), mera_elf(src_dir=variant(("long_sb", "short_sb"), force))
        d, calls, nfr = [], 0, 0
        for f in files:
            a, b = run_mera(hot, f, frames, True), run_mera(cold, f, frames, True)
            d += [kb - ka for (_, ka, *_), (_, kb, *_) in list(zip(a["rows"], b["rows"]))[1:]]
            calls += sum(b["per"].get(fn, {}).get("calls", 0) for fn in ("long_sb", "short_sb")); nfr += len(b["rows"])
        d = np.array(d, dtype=np.float64)
        out["forced" if force else "library"] = dict(frames=int(len(d)), calls_per_frame=calls / max(1, nfr), delta_mean=d.mean(), delta_p99=float(np.percentile(d, 99)),
                                                     delta_max=d.max(), frames_over_1k=int((d > 1000).sum()))
    return out


def report(frames=150, nfiles=None, js=None, busy=False):
    elf = mera_elf()
    lib = D.library_files(nfiles)
    runs = [(run_mera(elf, f, frames, True, busy=busy), run_mera(elf, f, frames, False, busy=busy)) for f in lib]
    S = summarise(runs)
    rev = review_files()
    H = helix([f for _, f in rev if f], frames, busy=busy)
    rows = []
    for label, f in rev:
        if not f: continue
        rc, r0 = run_mera(elf, f, frames, True, busy=busy), run_mera(elf, f, frames, False, busy=busy)
        ok = [(t, k, k0) for (t, k, s, c, p), (_, k0, _, _, _) in zip(rc["rows"], r0["rows"]) if s == 0 and p == 1152]
        m = dict(instr=np.mean([x[0] for x in ok]), cyc=np.mean([x[1] for x in ok]), cyc0=np.mean([x[2] for x in ok]), imiss=rc["tot"]["imiss"] / len(rc["rows"]),
                 dmiss=rc["tot"]["dmiss"] / len(rc["rows"]), unit=rc["tot"].get("unit"))
        h = H[str(f)]; rate = rc["rate"]
        rows.append(dict(label=label, rate=rate, mera=m, helix=h,
                         mera_pct=pct(m["cyc"], rate, 1152, F_CACHE), mera_pct0=pct(m["cyc0"], rate, 1152, F_NOCACHE),
                         helix_pct=pct(h["cyc"], rate, 1152, F_CACHE), helix_pct0=pct(h["cyc0"], rate, 1152, F_NOCACHE),
                         ratio=m["cyc"] / h["cyc"], ratio_pct=HELIX_PLAN_PCT * m["cyc"] / h["cyc"]))
    res = dict(library=S, misses=dict(stereo=misses(runs, 2), mono=misses(runs, 1)), review=rows, files=len(lib), frames=frames, busy=busy,
               slack=dict(stereo=slack(runs, 2), mono=slack(runs, 1)))
    if js: Path(js).write_text(json.dumps(res, indent=1, default=float))
    return res


def track_stream(path, frames=300, miss=20, cores=None):
    """B-1214: Mera's whole timed region (mp3d_step: window, stream_take from the uncached ring, sync, confirm, decode) on one file, cache model, measured bus costs.
    -> cycles per OK frame, microseconds per block at 66.67 MHz, share of the block budget (1152 samples at the file's rate). No x1.15 factor."""
    elf = mera_elf(stream=True, cores=cores)
    rc = run_mera(elf, path, frames, True, extra=bus_args(elf), miss=miss)
    ok = [k for (t, k, s, c, p) in rc["rows"] if s == 0 and p == 1152]
    m = float(np.mean(ok)); rate = rc["rate"]
    return dict(cycles=m, frames=len(ok), us=m / (CLK / 1e6), budget_us=1152 * 1e6 / rate, pct=pct(m, rate, 1152, 1.0))


def track(path, frames=300, bus=False, miss=None):
    """Mera and Helix on one file, cache model: cycles per frame (Mera: mean over the OK 1152-sample frames, Helix: whole run / frames, as report() does) and the load at x1.0 and x F_CACHE"""
    elf = mera_elf()
    rc = run_mera(elf, path, frames, True, extra=bus_args(elf) if bus else (), miss=miss)
    ok = [k for (t, k, s, c, p) in rc["rows"] if s == 0 and p == 1152]
    m = float(np.mean(ok)); h = helix([path], frames, bus=bus, miss=miss)[str(path)]["cyc"]; rate = rc["rate"]
    return dict(mera=m, helix=h, rate=rate, mera_pct1=pct(m, rate, 1152, 1.0), helix_pct1=pct(h, rate, 1152, 1.0), mera_pct=pct(m, rate, 1152, F_CACHE), helix_pct=pct(h, rate, 1152, F_CACHE))


def slowpaths(files, frames=4000, miss=20):
    """B-1215: the loud-input slow paths per frame, cache model with the B-1213 bus costs (--bus, miss 20): DCT32 slots that rescale (dct32_scaled calls) and the
    cycles of the core run that failed its range check before it (per PC: executions beyond one per mp3v2_dct32 call); IMDCT subbands on the exact paths
    (long_sb + short_sb) against the fast ones, and their extra cycles over the fast path (calls x (exact - fast) per call, plus finish)"""
    elf = mera_elf(); out = {}
    for f in files:
        r = run_mera(elf, f, frames, True, extra=bus_args(elf), miss=miss); p = r["per"]; nf = len(r["rows"])
        g = lambda k, x: p.get(k, {}).get(x, 0)
        per_call = lambda k: g(k, "c") / max(1, g(k, "calls"))
        nd = g("mp3v2_dct32", "calls")
        waste = sum(c * (n - nd) / n for n, c in p.get("mp3v2_dct32_core", {}).get("pcs", []) if n > nd)
        ok = [k for (t, k, s, c, q) in r["rows"] if s == 0 and q == 1152]
        extra = g("long_sb", "calls") * (per_call("long_sb") - per_call("long_fast")) + g("short_sb", "calls") * (per_call("short_sb") - per_call("short_fast")) + g("finish", "c")
        out[str(f)] = dict(frames=nf, cyc=float(np.mean(ok)) if ok else 0.0, fp=CLK * 1152 / r["rate"], rescale=g("dct32_scaled", "calls") / nf, waste=waste / nf,
                           scaled=g("dct32_scaled", "c") / nf, fast=(g("long_fast", "calls") + g("short_fast", "calls")) / nf,
                           slow=(g("long_sb", "calls") + g("short_sb", "calls")) / nf, slow_extra=extra / nf)
    return out


def main(argv):
    kw = {}
    for k in ("--frames", "--files"):
        if k in argv: kw[k[2:]] = int(argv[argv.index(k) + 1])
    if not D.LIB.is_dir(): print("library folder absent: skipped"); return 0
    if argv and argv[0] == "stream":       # stream PATH [--frames N] [--miss N] [--cores DIR]
        r = track_stream(argv[1], kw.get("frames", 300), int(argv[argv.index("--miss") + 1]) if "--miss" in argv else 20, argv[argv.index("--cores") + 1] if "--cores" in argv else None)
        print("Mera mp3d_step %9.0f cycles/frame (%d frames) = %.0f us/block of %.0f us = %.2f %% of the budget (miss 20, measured bus costs, x1.0)" % (r["cycles"], r["frames"], r["us"], r["budget_us"], r["pct"]))
        return 0
    if argv and argv[0] == "track":
        r = track(argv[1], kw.get("frames", 300), "--bus" in argv, int(argv[argv.index("--miss") + 1]) if "--miss" in argv else None)
        print("Mera %9.0f cycles/frame = %.1f %% (x1.0) %.1f %% (x%.2f) | Helix %9.0f = %.1f %% (x1.0) %.1f %% (x%.2f) | ratio %.3f" % (
            r["mera"], r["mera_pct1"], r["mera_pct"], F_CACHE, r["helix"], r["helix_pct1"], r["helix_pct"], F_CACHE, r["mera"] / r["helix"]))
        return 0
    if argv and argv[0] == "paths":
        r = paths(D.library_files(kw.get("files")), kw.get("frames", 150))
        print("frames %d" % r["frames"])
        for fn, v in sorted(r["per_frame"].items()): print("  %-14s calls/frame %8.3f  instr/frame %9.1f" % (fn, v["calls"], v["instr"]))
        return 0
    if argv and argv[0] == "slowpaths":
        r = slowpaths(D.library_files(kw.get("files")), kw.get("frames", 4000))
        print("%-42s %5s %7s %5s | %7s %7s %5s %7s | %6s %6s %7s %5s" % ("file", "fr", "cyc/fr", "%", "rescale", "wasted", "w %", "scaled", "fast", "exact", "x cyc", "x %"))
        for f, v in sorted(r.items(), key=lambda kv: -(kv[1]["waste"] + kv[1]["slow_extra"])):
            print("%-42s %5d %7.0f %5.1f | %7.2f %7.0f %5.2f %7.0f | %6.1f %6.2f %7.0f %5.2f" % (Path(f).name[:42], v["frames"], v["cyc"], 100 * v["cyc"] / v["fp"], v["rescale"],
                  v["waste"], 100 * v["waste"] / v["fp"], v["scaled"], v["fast"], v["slow"], v["slow_extra"], 100 * v["slow_extra"] / v["fp"]))
        return 0
    if argv and argv[0] == "coldpaths":
        for k, v in coldpaths(D.library_files(kw.get("files")), kw.get("frames", 150)).items():
            print("%-8s frames %5d  exact-path calls/frame %7.3f  cold-minus-hot cycles/frame: mean %8.0f p99 %8.0f max %8.0f (%.1f %% of a 44.1 kHz frame)  frames > 1k: %d" % (
                k, v["frames"], v["calls_per_frame"], v["delta_mean"], v["delta_p99"], v["delta_max"], 100 * v["delta_max"] / (CLK * 1152 / 44100), v["frames_over_1k"]))
        return 0
    js = argv[argv.index("--json") + 1] if "--json" in argv else None
    busy = "--busy" in argv
    r = report(kw.get("frames", 150), kw.get("files"), js, busy)
    if busy: print("unit busy modelled: %d clocks per slot = %d model cycles (cache x%.2f) / %d (cacheless x%.2f)" % (UNIT_BUSY_CLK, unit_busy(F_CACHE), F_CACHE,
                                                                                                                 unit_busy(F_NOCACHE), F_NOCACHE))
    for key in ("stereo", "mono"):
        s = r["library"][key]
        if not s: continue
        print("Mera library %-6s frames %5d  instr %7.0f  cycles(cache) mean %7.0f p99 %7.0f max %7.0f  cacheless %7.0f  dec_pct cache x%.2f: mean %5.1f p99 %5.1f max %5.1f | "
              "cacheless x%.2f: mean %5.1f p99 %5.1f" % (key, s["frames"], s["instr_mean"], s["cyc_mean"], s["cyc_p99"], s["cyc_max"], s["cyc_nocache_mean"], F_CACHE,
                                                         s["pct_cache_mean"], s["pct_cache_p99"], s["pct_cache_max"], F_NOCACHE, s["pct_nocache_mean"], s["pct_nocache_p99"]))
        mm = r["misses"][key]
        if mm: print("   per frame: I$ miss %.0f  D$ miss %.0f  cold fills+loads %.2f" % (mm["imiss"], mm["dmiss"], mm["cold"]))
        sl = r["slack"][key]
        if sl: print("   unit per slot (Pocket clocks, x%.2f): CPU waits %.0f, unit idle before the poll %.0f (%d slots)" % (F_CACHE, sl["wait"], sl["idle"], sl["slots"]))
    print("%-34s %8s %8s %8s %8s %6s %6s | %8s %8s %8s %8s %6s %6s | %6s %6s" % ("review file", "M instr", "M cyc", "M cyc0", "M I$/D$", "M %", "M %0", "H instr", "H cyc", "H cyc0", "H I$/D$",
                                                                                 "H %", "H %0", "ratio", "r x24"))
    for x in r["review"]:
        m, h = x["mera"], x["helix"]
        print("%-34s %8.0f %8.0f %8.0f %4.0f/%-4.0f %6.1f %6.1f | %8.0f %8.0f %8.0f %4.0f/%-4.0f %6.1f %6.1f | %6.3f %6.1f" % (
            x["label"][:34], m["instr"], m["cyc"], m["cyc0"], m["imiss"], m["dmiss"], x["mera_pct"], x["mera_pct0"], h["instr"], h["cyc"], h["cyc0"], h["imiss"], h["dmiss"],
            x["helix_pct"], x["helix_pct0"], x["ratio"], x["ratio_pct"]))
        for who, u in (("Mera", m.get("unit")), ("Helix", h.get("unit"))):
            if u and u["gos"]: print("     %-5s unit per slot (Pocket clocks): CPU waits %.0f, unit idle %.0f; wait per frame %.0f" % (
                who, u["wait"] * F_CACHE / u["gos"], u["idle"] * F_CACHE / u["gos"], u["wait"] * F_CACHE * 36 / u["gos"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
