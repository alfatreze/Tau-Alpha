#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-18: driver for the whole decoder (own code, Tau Alpha).

Builds tools/mp3v2/decode_harness.c (fw2/decode/mp3v2/mp3v2_decode.c with front_a/b/c.c, imdct.c, dct32.c, unit_glue.c, the REAL fw2/decode/poly_hw.c over the
register-level unit model of WP-17), runs streams through it, and compares the PCM with the float64 reference: the float oracle's stage dump (minimp3, the spec,
D-C01) through tools/mp3v2/ref_backend.py, frame by frame, in both domains of the review (WIDE = the unit's sums before its rounding; 16-BIT). Also builds
tools/mp3v2/decode_rv32.c for the project's RV32IM simulator (tools/mp3_v2_measure/rvprof.c) and counts instructions per frame call.

  decode_check.py corpus                     every WP-08 corpus stream: accuracy, statuses, hashes
  decode_check.py library [--frames N] [--files K]   the owner's library (read-only; skipped when absent)
  decode_check.py rv32 [--frames N] [--files K]      instructions per frame, whole decoder and back end, stereo and mono (corpus + library)
  decode_check.py golden [--write]           the golden hashes of tools/mp3v2/golden_decode.json
  decode_check.py attrib FILE [--frames N]   a wide-domain excess: against minimp3's float32 spectrum and against the float64 back end fed with our spectrum"""
import hashlib, json, os, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    if str(ROOT / d) not in sys.path: sys.path.insert(0, str(ROOT / d))
DEC = ROOT / "fw2/decode/mp3v2"
STAGES = ["mp3v2_decode.c", "front_a.c", "front_b.c", "front_c.c", "imdct.c", "dct32.c", "unit_glue.c"]
HEADERS = ["mp3v2_api.h", "front_a.h", "front_b.h", "front_c.h", "spectrum.h", "tables.h", "imdct.h", "imdct_tables.h", "dct32.h", "dct32_core.h", "unit_glue.h", "mera_stages.h"]
HERE = Path(__file__).parent
HARN, WALK, REGS = HERE / "decode_harness.c", HERE / "frame_walk.h", HERE / "backend_host_regs.h"
RV32, RV32_REGS = HERE / "decode_rv32.c", HERE / "backend_rv32_regs.h"
POLY_HW = ROOT / "fw2/decode/poly_hw.c"
OUT = ROOT / "build/mp3v2"
CORPUS = ROOT / "tools/mp3_v2/corpus"
GOLDEN = HERE / "golden_decode.json"
FLAGS = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", "-ffp-contract=off"]
LIB = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), ROOT.parent / "test music")
ST = {0: "OK", 1: "WARMUP", 2: "CONCEALED", 3: "DROPPED", -1: "NEED_DATA", -2: "SYNC_BAD", -3: "UNSUPPORTED", -4: "BAD_ARG"}
F_DISCONT, F_CONCEALED, F_WARMUP, F_RATE, F_TAG, F_SILENT, F_SAT, F_PG = 1, 2, 4, 8, 16, 32, 64, 128


def _sdk():
    import oracle
    return oracle._sdk_args()


def tree(src_dir=None):
    """a source tree with fw2/decode/mp3v2 and fw/mp3_poly_hw.h; src_dir overrides files (mutants)"""
    if not src_dir:
        return ROOT
    t = Path(src_dir)
    (t / "fw2/decode/mp3v2").mkdir(parents=True, exist_ok=True); (t / "fw").mkdir(exist_ok=True)
    for n in STAGES + HEADERS:
        dst = t / "fw2/decode/mp3v2" / n
        if not dst.exists(): shutil.copy(DEC / n, dst)
    shutil.copy(ROOT / "fw/mp3_poly_hw.h", t / "fw/mp3_poly_hw.h")
    return t


def build(src_dir=None, defines=(), sanitize=False, name="decode_harness", werror=True):
    import backend_check as B
    OUT.mkdir(parents=True, exist_ok=True)
    t = tree(src_dir); d = t / "fw2/decode/mp3v2"
    pt = B.poly_tables()
    extra = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g"] if sanitize else []
    if not werror: extra.append("-Wno-error")
    srcs = [HARN] + [d / n for n in STAGES] + [POLY_HW]
    key = hashlib.sha256(b"".join(p.read_bytes() for p in srcs + [d / n for n in HEADERS] + [WALK, REGS, pt / "tables.h", ROOT / "sim/mp3_poly_model_core.h"])
                         + " ".join(FLAGS + list(defines) + extra).encode()).hexdigest()
    exe = OUT / (name + "_" + key[:12])
    if not exe.exists():
        cmd = [os.environ.get("CC", "cc"), *_sdk(), *FLAGS, "-Wno-unused-function", *extra, *["-D" + x for x in defines], "-DP2_HOST", "-DMP3V2_DEC_TRACE",
               "-include", str(REGS), '-DTABLES_H="tables.h"', "-I", str(pt), "-I", str(ROOT / "sim"), "-I", str(t), "-I", str(d), "-I", str(HERE),
               "-o", str(exe), *map(str, srcs)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("harness build failed: " + r.stderr[-2000:])
    return exe


def run(exe, stream, args=(), outputs=("pcm", "rec"), td=None):
    """stream: a path or bytes. Returns the JSON dict plus arrays: pcm (int16, flat), rec (n, 8), wide (n_go, 2, 32), trace (bytes)"""
    own = td is None
    td = Path(tempfile.mkdtemp() if own else td)
    try:
        if isinstance(stream, (bytes, bytearray)):
            sp = td / "in.mp3"; sp.write_bytes(stream)
        else:
            sp = Path(stream)
        a = [str(exe), str(sp)]
        for o in outputs:
            a += ["--" + o, str(td / ("out." + o))]
        a += [str(x) for x in args]
        r = subprocess.run(a, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("harness failed (%d): %s" % (r.returncode, r.stderr.strip()[-1500:]))
        res = json.loads(r.stdout.strip().splitlines()[-1])
        if "pcm" in outputs: res["pcm"] = np.fromfile(td / "out.pcm", dtype="<i2")
        if "rec" in outputs: res["rec"] = np.fromfile(td / "out.rec", dtype="<i4").reshape(-1, 8)
        if "wide" in outputs: res["wide"] = np.fromfile(td / "out.wide", dtype="<f8").reshape(-1, 2, 32)
        if "trace" in outputs: res["trace"] = (td / "out.trace").read_bytes()
        if "calls" in outputs: res["calls"] = (td / "out.calls").read_text()
        return res
    finally:
        if own: shutil.rmtree(td, ignore_errors=True)


def sha(b):
    return hashlib.sha256(bytes(b)).hexdigest()


# ------------------------------------------------------------------ the float64 reference, frame-aligned
def oracle_frames(mp3, frames=None):
    """the stage dump (granules of decoded frames) and the oracle's per-frame decode flags (samples > 0)"""
    import oracle, ref_backend as R
    exe = oracle.build_stage()
    with tempfile.TemporaryDirectory() as td:
        st = Path(td) / "s.stage"
        cmd = [str(exe), str(mp3), "--stage", str(st), "--verbose"] + (["--frames", str(frames)] if frames is not None else [])
        r = subprocess.run(cmd, capture_output=True, text=True, check=True)
        dec = [int(l.split()[-1]) > 0 for l in r.stderr.splitlines() if l.startswith("frame ")]
        info = json.loads(r.stdout.strip().splitlines()[-1])
        gr = R.read_stage(st)
    return gr, dec, info


def reference_pcm(gr):
    """float64 PCM per granule (list of (576, nch) arrays, standard units) from the stage granules (tools/mp3v2/backend_check.py reference(), per granule)"""
    import ref_backend as R
    b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT)
    out = []
    for g in gr:
        if g["qmf_zero"]: b.hist[:] = 0
        cols = []
        for c, ch in enumerate(g["ch"]):
            if ch["ovz"]: b.overlap[c] = 0
            sub = b.imdct_granule(c, ch["bt"], ch["nlb"], ch["spec"], ch["sfb"], ch["nls"], ch["nss"])
            cols.append(b.synth(c, sub))
        out.append(np.stack(cols, axis=1))
    return out


def compare_stream(exe, mp3, frames=None, args=()):
    """our decoder against the reference on the frames both decoded. Returns a dict with the two domains and the alignment facts."""
    import ref_backend as R
    gr, dec, info = oracle_frames(mp3, frames)
    res = run(exe, mp3, args=list(args) + (["--max", str(frames)] if frames is not None else []), outputs=("pcm", "rec", "wide"))
    rec, pcm, wide = res["rec"], res["pcm"], res["wide"]
    out = dict(frames=len(rec), oracle_frames=len(dec), statuses={ST[s]: int(np.sum(rec[:, 1] == s)) for s in set(rec[:, 1].tolist())} if len(rec) else {})
    if len(dec) != len(rec):
        out["alignment"] = "frame count differs (oracle %d, ours %d)" % (len(dec), len(rec)); return out
    ref = reference_pcm(gr)
    gi, pos, slot = 0, 0, 0
    pre_a, q_a, ref_a = [], [], []
    skipped_ok = 0
    for f in range(len(rec)):
        st_, ch, spf = rec[f, 1], rec[f, 6], rec[f, 7]
        ngr = spf // 576
        n = spf * ch if st_ in (0, 1, 2) else 0
        fp = pcm[pos:pos + n].reshape(-1, ch) if n else None
        fw = wide[slot:slot + 18 * ngr] if n else None
        pos += n; slot += 18 * ngr if n else 0
        if not dec[f]:
            continue
        rg = ref[gi:gi + ngr]; gi += ngr
        if st_ != 0 or (rec[f, 2] & F_TAG):
            skipped_ok += st_ != 0
            continue
        r = np.concatenate(rg, axis=0)
        if r.shape[1] != ch: out["alignment"] = "channel count differs at frame %d" % f; return out
        pre = np.transpose(fw, (0, 2, 1)).reshape(-1, 2)[:, :ch]
        pre_a.append(pre); q_a.append(fp); ref_a.append(r)
    out["compared_frames"] = len(ref_a)
    out["ours_not_ok_where_oracle_decoded"] = skipped_ok
    if ref_a:
        refc, prec, qc = np.concatenate(ref_a), np.concatenate(pre_a), np.concatenate(q_a)
        out["domains"] = R.compare_domains(refc, pre=prec, q16=qc)
        out["s16_equals_unit_of_wide"] = bool(np.array_equal(qc, np.clip(np.floor(prec + 0.5), -32768, 32767)))
    out["run"] = {k: v for k, v in res.items() if k not in ("pcm", "rec", "wide")}
    return out


def corpus_files():
    return sorted(CORPUS.glob("*.l3"))


def aggregate(results):
    agg = dict(files=0, frames=0, compared=0, wide_max=0.0, s16_one=0, s16_more=0, n=0, worst="", aligned=True, s16_from_wide=True)
    for name, r in results.items():
        agg["files"] += 1; agg["frames"] += r.get("frames", 0)
        if "alignment" in r: agg["aligned"] = False; continue
        agg["compared"] += r.get("compared_frames", 0)
        if "domains" not in r: continue
        w, s = r["domains"]["wide"], r["domains"]["s16"]
        if w["max"] > agg["wide_max"]: agg["wide_max"] = w["max"]; agg["worst"] = name
        agg["s16_one"] += s["one_lsb"]; agg["s16_more"] += s["more"]; agg["n"] += s["n"]
        agg["s16_from_wide"] &= r["s16_equals_unit_of_wide"]
    return agg


def library_files(files=None):
    mp3s = sorted(LIB.rglob("*.mp3")) if LIB.is_dir() else []
    return mp3s[:files] if files else mp3s


def library(frames=60, files=None, exe=None, verbose=False):
    exe = exe or build()
    out = {}
    for f in library_files(files):
        try:
            out[f.name] = compare_stream(exe, f, frames)
        except Exception as e:                                   # a file the oracle cannot read
            out[f.name] = dict(alignment="error: %s" % str(e)[-200:])
        if verbose:
            r = out[f.name]
            d = r.get("domains")
            print("%-60s %s" % (f.name[:60], ("wide %.4f 1 LSB %d more %d" % (d["wide"]["max"], d["s16"]["one_lsb"], d["s16"]["more"])) if d else r.get("alignment", "")), flush=True)
    return out


# ------------------------------------------------------------------ golden hashes (M-1006)
def golden_of(exe, f):
    r = run(exe, f, outputs=("pcm", "rec", "trace"))
    rec = r["rec"]
    return dict(pcm=sha(r["pcm"].astype("<i2").tobytes()), spectrum=sha(r["trace"]), statuses=sha(rec[:, 1:6].astype("<i4").tobytes()),
                words=r["push_checksum"], frames=int(len(rec)), pairs=int(r["pairs"]))


def golden_all(exe=None):
    exe = exe or build()
    return {f.name: golden_of(exe, f) for f in corpus_files()}


# ------------------------------------------------------------------ rv32 instruction counts (M-207, the plan's gates)
def rv32_build(defines=(), src_dir=None, checksum=False, link=None, profile=True, harness=None, cores=None):
    """harness: another main (tools/mp3v2/stream_rv32.c, B-1214: the player's mp3d_step); cores: the fw2/cores directory it includes (default the tree's); link: a linker script (default tools/mp3_v2_measure/link.ld); profile=False leaves out MP3V2_DEC_PROFILE (no back-end timer calls: the cycle model's build)"""
    tc = subprocess.check_output([sys.executable, str(ROOT / "tools/toolchain.py"), "bin"], text=True).strip().splitlines()[-1]
    M = ROOT / "tools/mp3_v2_measure"
    t = tree(src_dir); d = t / "fw2/decode/mp3v2"
    OUT.mkdir(parents=True, exist_ok=True)
    defs = list(defines) + (["MP3V2_DEC_PROFILE"] if profile else []) + (["MERA_RV32_CHECKSUM"] if checksum else [])
    ld = Path(link) if link else M / "link.ld"
    cores = Path(cores) if cores else t / "fw2/cores"
    cx = [cores / n for n in ("mp3_frames_core.h", "stream_core.h", "mp3_trim.h", "lame_tag.h")] if harness else []
    srcs = [Path(harness) if harness else RV32] + [d / n for n in STAGES] + [POLY_HW, M / "crt0.S"]
    key = hashlib.sha256(b"".join(p.read_bytes() for p in srcs + cx + [d / n for n in HEADERS] + [WALK, RV32_REGS, ld]) + " ".join(defs).encode() + str(src_dir).encode()).hexdigest()[:12]
    elf = OUT / ("decode_rv32_" + key + ".elf")
    if not elf.exists():
        r = subprocess.run([str(Path(tc) / "riscv-none-elf-gcc"), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-Wno-unused-function", "-ffreestanding", "-nostartfiles", "-nostdlib", "-ffunction-sections", "-fdata-sections", *["-D" + x for x in defs],
                            "-DP2_HOST", "-include", str(RV32_REGS), "-I", str(t), "-I", str(d), "-I", str(HERE), "-I", str(cores), "-Wl,--gc-sections", "-T", str(ld),
                            "-o", str(elf), *map(str, srcs), "-lgcc"], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("rv32 build failed: " + r.stderr[-2000:])
    return elf


def rv32_run(elf, data):
    import backend_check as B
    o = B.rv32_run(elf, data)
    for k in ("T", "B", "S", "C", "P", "K"):
        o[k] = [int(x) for x in o.get(k, "").split(",") if x]
    o["S"] = [s - 8 for s in o["S"]]
    for k in ("X", "H", "Z", "Y"):
        if k in o: o[k] = int(o[k])
    return o


def rv32_frames(elf, data):
    """per frame call: (instructions of the whole call, of the back end inside it, status, ch, spf)"""
    o = rv32_run(elf, data)
    keys = ("T", "B", "S", "C", "P")
    return list(zip(*[o.get(k, []) for k in keys])), o


def truncate_frames(path, frames):
    """the first `frames` frames' bytes of a file (container stripped as the walker does), so the simulator gets a small input"""
    import stream_builder as SB
    d = Path(path).read_bytes()
    a, b = SB.skip_container(d)
    p, n = a, 0
    while p + 4 <= b and n < frames:
        h = SB.parse_header(d[p:p + 4])
        if not h: p += 1; continue
        p += SB.frame_len(h["ver"], h["br_idx"], h["ri"], h["padding"]); n += 1
    return d[a:min(p, b)]


def summarise(rows):
    """rows of rv32_frames -> stereo / mono stats of the decoded (OK) frames, per MPEG-1-equivalent frame (an LSF frame is one granule: counted as it is)"""
    out = {}
    for key, nch in (("stereo", 2), ("mono", 1)):
        t = np.array([r[0] for r in rows if r[3] == nch and r[2] == 0 and r[4] == 1152], dtype=np.int64)
        b = np.array([r[1] for r in rows if r[3] == nch and r[2] == 0 and r[4] == 1152], dtype=np.int64)
        if not len(t): out[key] = None; continue
        out[key] = dict(frames=int(len(t)), whole_mean=float(t.mean()), whole_p99=float(np.percentile(t, 99)), whole_max=int(t.max()),
                        back_mean=float(b.mean()), back_p99=float(np.percentile(b, 99)), back_max=int(b.max()),
                        front_mean=float((t - b).mean()))
    return out


def rv32_library(frames=150, files=None, elf=None):
    elf = elf or rv32_build()
    rows = []
    for f in library_files(files):
        r, _ = rv32_frames(elf, truncate_frames(f, frames))
        rows += r
    return summarise(rows), rows


# ------------------------------------------------------------------ attribution of a wide-domain excess: the reference's float32 spectrum or our arithmetic
def attribute(mp3, frames=60):
    """per decoded granule: the wide max against the usual reference (minimp3's float32 spectrum through the float64 back end) and against the float64 back end
    fed with OUR Q4.28 spectrum (the MP3V2_DEC_TRACE dump; long-block granules only, a short block's interface order is not the dump's coded order).
    Returns rows (frame, granule, block types, wide vs minimp3 spectrum, wide vs our spectrum or None), worst first."""
    import ref_backend as R
    exe = build()
    gr, dec, _ = oracle_frames(mp3, frames)
    res = run(exe, mp3, args=["--max", frames], outputs=("rec", "wide", "trace"))
    tr, p, ours = res["trace"], 0, []
    while p < len(tr):
        n = struct.unpack_from("<i", tr, p)[0]; p += 4; chs = []
        for _c in range(n):
            p += 8; chs.append(np.frombuffer(tr, dtype="<i4", count=576, offset=p).astype(float) / 2 ** 28); p += 2304
        ours.append(chs)
    rec, wide = res["rec"], res["wide"]
    gi = ti = 0; m = {}
    for k in range(len(rec)):
        if not dec[k]: continue
        for _g in range(rec[k, 7] // 576):
            tag = bool(rec[k, 2] & F_TAG)
            m[gi] = None if tag else ti; ti += 0 if tag else 1; gi += 1
    def refs(use):
        b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT); out = []
        for i, G in enumerate(gr[:gi]):
            if G["qmf_zero"]: b.hist[:] = 0
            cols = []
            for c, chd in enumerate(G["ch"]):
                if chd["ovz"]: b.overlap[c] = 0
                spec = ours[m[i]][c] * R.MINIMP3_SPEC_UNIT if (use and chd["bt"] != 2 and m[i] is not None) else chd["spec"]
                cols.append(b.synth(c, b.imdct_granule(c, chd["bt"], chd["nlb"], spec, chd["sfb"], chd["nls"], chd["nss"])))
            out.append(np.stack(cols, axis=1))
        return out
    r0, r1 = refs(False), refs(True)
    gi = slot = 0; rows = []
    for k in range(len(rec)):
        ngr, ch = rec[k, 7] // 576, rec[k, 6]
        if not dec[k]: slot += 18 * ngr; continue
        for g in range(ngr):
            pre = np.transpose(wide[slot:slot + 18], (0, 2, 1)).reshape(-1, 2)[:, :ch]; slot += 18
            bts = [c["bt"] for c in gr[gi]["ch"]]
            if not (rec[k, 2] & F_TAG):
                rows.append((k, g, bts, R.compare_domains(r0[gi], pre=pre)["wide"]["max"], R.compare_domains(r1[gi], pre=pre)["wide"]["max"] if 2 not in bts else None))
            gi += 1
    return sorted(rows, key=lambda r: -r[3])


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "corpus"
    kw = {k[2:]: int(argv[argv.index(k) + 1]) for k in ("--frames", "--files") if k in argv}
    if cmd == "corpus":
        exe = build()
        r = {f.name: compare_stream(exe, f) for f in corpus_files()}
        for n, d in r.items(): print(n, json.dumps({k: v for k, v in d.items() if k in ("statuses", "alignment", "compared_frames", "domains")}))
        print(json.dumps(aggregate(r)))
    elif cmd == "library":
        if not LIB.is_dir(): print("library folder absent: skipped"); return 0
        print(json.dumps(aggregate(library(frames=kw.get("frames", 60), files=kw.get("files"), verbose=True))))
    elif cmd == "rv32":
        s, _ = rv32_library(frames=kw.get("frames", 150), files=kw.get("files"))
        print(json.dumps(s))
    elif cmd == "attrib":
        rows = attribute(Path(argv[2]), kw.get("frames", 60))
        lg = [r for r in rows if r[4] is not None]
        for r in rows[:5]: print(r)
        if lg: print(json.dumps(dict(long_granules=len(lg), wide_vs_minimp3_spectrum=max(r[3] for r in lg), wide_vs_our_spectrum=max(r[4] for r in lg))))
    elif cmd == "golden":
        g = golden_all()
        if "--write" in argv: GOLDEN.write_text(json.dumps(g, indent=1, sort_keys=True) + "\n"); print("written", GOLDEN)
        else: print(json.dumps(g, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
