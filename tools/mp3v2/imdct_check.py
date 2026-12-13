#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-16: driver for the back end's first stage, fw2/decode/mp3v2/imdct.c (own code, Tau Alpha).

Builds the host harness tools/mp3v2/imdct_harness.c (the fixed code plus an independent float64 direct-form reference), writes granule-channel records from
(1) the WP-08 corpus (tools/mp3_v2/corpus/*.l3) through the float oracle's stage dump, converted to the interface order of spectrum.h exactly as WP-12's
model does, and (2) random stress spectra (all block types in legal window-switching sequences, mixed blocks, RESET and ZERO flags, loose nz_lines bounds),
and measures the stage error. Also builds the rv32 harness (tools/mp3v2/imdct_rv32.c) and counts instructions per granule-channel on the project's RV32IM
simulator (tools/mp3_v2_measure/rvprof.c).

  imdct_check.py corpus | random [--seed S] [--granules N] [--peak A] | rv32 [--seed S] [--granules N] | library [--granules FRAMES] [--exact]
Library use: build(), corpus_records(), random_records(), run(), rv32_counts()."""
import hashlib, json, os, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    sys.path.insert(0, str(ROOT / d))
DEC = ROOT / "fw2/decode/mp3v2"
SRC = [DEC / "imdct.c", DEC / "imdct.h", DEC / "imdct_tables.h", DEC / "spectrum.h", DEC / "mera_stages.h"]
HARN = Path(__file__).with_name("imdct_harness.c")
RV32 = Path(__file__).with_name("imdct_rv32.c")
OUT = ROOT / "build/mp3v2"
FLAGS = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", "-ffp-contract=off"]
QMAX = 2 ** 31 - 1
GRF_MIXED, GRF_RESET, GRF_ZERO = 1, 2, 4


def _sdk():
    import oracle
    return oracle._sdk_args()


def build(src_dir=None, defines=(), sanitize=False, name="imdct_harness"):
    """host harness; src_dir: a directory holding (a mutant of) imdct.c and its headers instead of the tree's"""
    OUT.mkdir(parents=True, exist_ok=True)
    d = Path(src_dir) if src_dir else DEC
    extra = ["-fsanitize=undefined", "-fno-sanitize-recover=all"] if sanitize else []
    key = hashlib.sha256(b"".join((d / p.name).read_bytes() for p in SRC) + HARN.read_bytes() + " ".join(FLAGS + list(defines) + extra).encode()).hexdigest()
    exe = OUT / (name + "_" + key[:12])
    if not exe.exists():
        subprocess.run([os.environ.get("CC", "cc"), *_sdk(), *FLAGS, *extra, *["-D" + x for x in defines], "-I", str(d), "-o", str(exe), str(HARN), "-lm"],
                       check=True, capture_output=True, text=True)
    return exe


def run(exe, rec, sub_out=None, ref_out=None):
    args = [str(exe), str(rec)]
    if sub_out: args += ["--sub-out", str(sub_out)]
    if ref_out: args += ["--ref-out", str(ref_out)]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("imdct harness failed: %s" % (r.stderr.strip()[-400:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def pack(recs):
    b = bytearray()
    for ch, bt, fl, nl, nz, xr in recs:
        b += struct.pack("<8i", ch, bt, fl, nl, nz, 0, 0, 0) + np.asarray(xr, dtype="<i4").tobytes()
    return bytes(b)


def q28(x):
    return np.clip(np.floor(np.asarray(x) * 2.0 ** 28 + 0.5), -QMAX, QMAX).astype(np.int64)


def nz_of(xr):
    nzi = np.nonzero(xr)[0]
    return int(nzi[-1]) + 1 if len(nzi) else 0


# ------------------------------------------------------------------ corpus (oracle stage dumps -> interface order, as WP-12's cmd_chain)
def iface_map(bt, nlb, sfb, nls, nss):
    """dump index -> interface index (None: dropped), the reorder of spectrum.h"""
    m = list(range(576))
    if bt != 2:
        return m
    m = [None] * 576
    for i in range(min(18 * nlb, 576)): m[i] = i
    p, fl = 18 * nlb, 6 * nlb
    for j in range(nss // 3):
        wd = sfb[nls + 3 * j]
        for w in range(3):
            if p + wd > 576: break
            for i in range(wd):
                if 3 * (fl + i) + w < 576: m[p + i] = 3 * (fl + i) + w
            p += wd
        fl += wd
    return m


def corpus_records(files=None, frames=None):
    """-> (records, stage granules, maps) for every corpus stream"""
    import oracle, ref_backend as R
    exe = oracle.build_stage()
    files = files or sorted((ROOT / "tools/mp3_v2/corpus").glob("*.l3"))
    out = []
    with tempfile.TemporaryDirectory() as td:
        for f in files:
            st = Path(td) / "s.stage"
            oracle.decode(exe, f, stage=st, frames=frames)
            gr = R.read_stage(st)
            recs, maps = [], []
            for g in gr:
                for c, d in enumerate(g["ch"]):
                    mp = iface_map(d["bt"], d["nlb"], d["sfb"], d["nls"], d["nss"])
                    x = np.zeros(576)
                    for p, i in enumerate(mp):
                        if i is not None: x[i] = 2.0 * d["spec"][p]        # minimp3's half scale -> the standard's
                    xr = q28(x)
                    nl = d["nlb"] if d["bt"] == 2 else 32
                    fl = (GRF_RESET if d["ovz"] else 0) | (GRF_MIXED if d["bt"] == 2 and nl else 0)
                    recs.append((c, d["bt"], fl, nl, nz_of(xr), xr)); maps.append((mp, d))
            out.append((f.name, recs, maps))
    return out


# ------------------------------------------------------------------ random stress spectra
NEXT = {0: (0, 1), 1: (2, 3), 2: (2, 3), 3: (0, 1)}


def random_records(seed=1, granules=1500, peak=1.6, zero_prob=0.03, reset_prob=0.03):
    """legal window-switching sequences per channel, mixed blocks (n_long_sb 2 or 4), log-weighted loudness up to `peak` full scale per line,
    a zero top of random length, nz_lines a loose upper bound, ZERO granules with garbage in xr, RESET granules"""
    rng = np.random.default_rng(seed)
    recs, bt = [], [0, 0]
    for g in range(granules):
        for c in range(2):
            bt[c] = 0 if rng.random() < 0.1 else NEXT[bt[c]][rng.integers(2)]
            nl = 32 if bt[c] != 2 else (0 if rng.random() < 0.6 else (2 if rng.random() < 0.8 else 4))
            A = peak * 2.0 ** (-12 * rng.random() * rng.random())
            r = rng.random(576) ** 3 * A * np.where(rng.random(576) < 0.5, -1, 1)
            r[rng.random(576) < 0.15] = 0
            top = 576 - int(rng.integers(0, 560)) if rng.random() < 0.8 else 576
            r[top:] = 0
            xr = q28(r)
            nz = nz_of(xr)
            if rng.random() < 0.5: nz = min(576, nz + int(rng.integers(0, 40)))     # an upper bound, not always tight
            fl = (GRF_MIXED if bt[c] == 2 and nl else 0)
            if rng.random() < reset_prob or g == 0: fl |= GRF_RESET
            if rng.random() < zero_prob:
                fl |= GRF_ZERO; nz = 0
                xr = rng.integers(-2 ** 31 + 1, 2 ** 31 - 1, 576)                   # garbage: must not be read
            recs.append((c, bt[c], fl, nl, nz, xr))
    return recs


def dense_records(seed=7, granules=300, amp=0.3):
    """every line nonzero (long blocks of all three windows): the bias check's data, no zero subbands to dilute the mean"""
    rng = np.random.default_rng(seed)
    out = []
    for g in range(granules):
        bt = (0, 1, 3)[g % 3] if g % 6 < 3 else 0
        x = (rng.random(576) * 2 - 1) * amp
        x[x == 0] = 1e-3
        out.append((0, bt, C_RESET if g == 0 else 0, 32, 576, q28(x)))
    return out


def sparse_records(seed=8, granules=600, amp=0.3, zero_frac=0.6):
    """sparse spectra (the library's case, D-C11 follow-up): each line zero with probability zero_frac, every subband keeps a nonzero line (a zero subband is
    exact and would dilute the mean); long blocks of all three windows and short blocks, where every third short subband has one window all zero"""
    rng = np.random.default_rng(seed)
    out = []
    for g in range(granules):
        bt = (0, 1, 3, 2)[g % 4] if g % 8 < 4 else 0
        x = (rng.random(576) * 2 - 1) * amp
        x[x == 0] = 1e-3
        x[rng.random(576) < zero_frac] = 0.0
        for sb in range(32):
            if not np.any(x[18 * sb:18 * sb + 18]): x[18 * sb + int(rng.integers(18))] = amp / 2
            if bt == 2 and sb % 3 == 0:
                w = int(rng.integers(3)); x[18 * sb + w:18 * sb + 18:3] = 0.0
                if not np.any(x[18 * sb:18 * sb + 18]): x[18 * sb + (w + 1) % 3] = amp / 2
        out.append((0, bt, C_RESET if g == 0 else 0, 0 if bt == 2 else 32, 576, q28(x)))
    return out


C_RESET = GRF_RESET


# ------------------------------------------------------------------ rv32 instruction counts
def rv32_counts(recs, src_dir=None, defines=()):
    """-> dict: per granule-channel instructions (list), and the harness's totals; uses rdinstret around each call"""
    import importlib.util
    tc = subprocess.check_output([sys.executable, str(ROOT / "tools/toolchain.py"), "bin"], text=True).strip().splitlines()[-1]
    M = ROOT / "tools/mp3_v2_measure"
    d = Path(src_dir) if src_dir else DEC
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        elf = td / "imdct.elf"
        subprocess.run([str(Path(tc) / "riscv-none-elf-gcc"), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-ffreestanding", "-nostartfiles", "-nostdlib", "-ffunction-sections", "-fdata-sections", *["-D" + x for x in defines], "-I", str(d), "-Wl,--gc-sections",
                        "-T", str(M / "link.ld"), "-o", str(elf), str(RV32), str(M / "crt0.S"), "-lgcc"], check=True, capture_output=True, text=True)
        sz = subprocess.run([str(Path(tc) / "riscv-none-elf-nm"), "-S", "--size-sort", str(elf)], capture_output=True, text=True).stdout
        sizes = {p[3]: int(p[1], 16) for p in (l.split() for l in sz.splitlines()) if len(p) == 4}
        rvp = td / "rvprof"
        sdk = os.environ.get("SDKROOT", "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
        subprocess.run(["cc", "-isysroot", sdk, "-O2", "-o", str(rvp), str(M / "rvprof.c")], check=True, capture_output=True)
        data = td / "in.rec"; data.write_bytes(pack(recs))
        r = subprocess.run([str(rvp), str(elf), str(data), str(td / "prof.txt"), "--cache"], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("rv32 run failed: %s %s" % (r.stdout[-300:], r.stderr[-300:]))
        counts = [int(v) for v in r.stdout.split("C=")[1].split()[0].split(",") if v] if "C=" in r.stdout else []
        misc = dict(kv.split("=") for kv in r.stdout.split() if "=" in kv and not kv.startswith("C="))
        libgcc = sorted(n for n in sizes if n.startswith("__") and n not in ("__bss_start", "__bss_end"))
        return dict(counts=counts, sizes=sizes, misc=misc, libgcc=libgcc, sim=r.stderr.strip())


LIB = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), ROOT.parent / "test music")   # the owner's library (read-only)


def frame_counts(recs, counts, lsf=False):
    """instructions per frame from per-call counts: a frame is 2 granules (MPEG-1) or 1 (LSF); a granule ends where the channel index returns to 0"""
    gr, cur = [], 0
    for (ch, *_), c in zip(recs, counts):
        if ch == 0 and cur: gr.append(cur); cur = 0
        cur += c
    if cur: gr.append(cur)
    k = 1 if lsf else 2
    return [sum(gr[i:i + k]) for i in range(0, len(gr) - k + 1, k)]


def library(root=None, frames=100, files=None, exe=None, defines=()):
    """every .mp3 below the library root (first `frames` frames): stage error (host) and instructions per frame (rv32), stereo and mono separately"""
    import oracle
    root = Path(root) if root else LIB
    mp3s = sorted(root.rglob("*.mp3"))[:files] if files else sorted(root.rglob("*.mp3"))
    exe = exe or build(defines=defines)
    res = dict(files=0, worst=-999.0, rms2=0.0, n=0, stereo=[], mono=[], sat=0, types=[0] * 5)
    with tempfile.TemporaryDirectory() as td:
        rec = Path(td) / "lib.rec"
        for f in mp3s:
            try:
                (name, recs, maps), = corpus_records([f], frames=frames)
            except Exception:
                continue
            if not recs: continue
            info = oracle.decode(oracle.build(), f, frames=1)
            rec.write_bytes(pack(recs))
            r = run(exe, rec)
            res["files"] += 1; res["worst"] = max(res["worst"], r["log2_max_err"]); res["sat"] += r["sat"]
            res["rms2"] += r["rms_err"] ** 2 * r["records"]; res["n"] += r["records"]
            res["types"] = [a + b for a, b in zip(res["types"], r["types"])]
            c = rv32_counts(recs, defines=defines)
            fc = frame_counts(recs, c["counts"], lsf=info.get("hz", 44100) < 32000)
            res["mono" if max(x[0] for x in recs) == 0 else "stereo"] += fc
    res["rms"] = (res.pop("rms2") / res["n"]) ** 0.5 if res["n"] else 0.0
    for k in ("stereo", "mono"):
        v = res.pop(k)
        res[k] = dict(frames=len(v), mean=float(np.mean(v)) if v else 0, p99=float(np.percentile(v, 99)) if v else 0, max=max(v) if v else 0)
    return res


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "random"
    kw = {}
    for k in ("--seed", "--granules"):
        if k in argv: kw[k[2:]] = int(argv[argv.index(k) + 1])
    if "--peak" in argv: kw["peak"] = float(argv[argv.index("--peak") + 1])
    exe = build()
    with tempfile.TemporaryDirectory() as td:
        rec = Path(td) / "in.rec"
        if cmd == "corpus":
            for name, recs, _ in corpus_records():
                rec.write_bytes(pack(recs)); print(name, json.dumps(run(exe, rec)))
        elif cmd == "random":
            rec.write_bytes(pack(random_records(**kw))); print(json.dumps(run(exe, rec)))
        elif cmd == "library":
            print(json.dumps(library(frames=kw.get("granules", 100), defines=["MP3V2_IMDCT_EXACT=1"] if "--exact" in argv else ())))
        elif cmd == "rv32":
            c = rv32_counts(random_records(**{k: v for k, v in kw.items() if k != "peak"}))
            print(json.dumps({k: v for k, v in c.items() if k != "counts"}), "mean per granule-channel", np.mean(c["counts"]))


if __name__ == "__main__":
    main(sys.argv)
