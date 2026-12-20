#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Measures where an MP3 seek really lands (docs/specs/features/library/MP3_SEEK_LANDING_MEASUREMENT.md, decision D-C21.3).

The question: fw2/cores/mp3_frames_core.h mp3d_plan_seek() turns a target (a cue or chapter start) into a restart byte and a frame index; the driver then labels the first frame it finds
there with the PLANNED index. If the byte holds another frame, the audible landing is wrong by (real frame - planned frame) * samples_per_frame and nothing in the firmware knows it.

Method: the REAL driver (sim/p2_mp3_seek_harness.c, compiled from fw2/cores/mp3_frames_core.h over the Mera decoder) opens the file, so the firmware's own view of it (Xing/Info fields, TOC,
first frame's bitrate, pre-roll, trim) is what plans; the real mp3d_plan_seek runs for each target; the landing is the first frame the driver's own sync search (mp3d_find_sync + mp3d_confirm)
accepts at or after the planned byte. The ground truth is an independent header walk of the file in Python (every frame's byte offset; ID3v2 skipped; MPEG-1, 2, 2.5 layer III).
error (frames) = index of the frame really landed on - planned index; positive = the audio that plays is LATER than the target says. ms = frames * samples_per_frame / rate.

  measure_mp3_seek.py classes [--small] [--dir work/mp3_seek] [--targets N]     generate the synthetic classes and measure each
  measure_mp3_seek.py file FILE.mp3 [--targets N]                                one file (random targets)
  measure_mp3_seek.py albums [--media work/cue_test_media]                       every chapter start of the CUE H1/H2/H3 books
  --table off|on|both (classes, file): `on` measures the plan WITH the index's seek table (tools/tau_seek.py, spec section 18, built from the file exactly as the library builder does) instead
  of the Xing / length plan; `both` prints the baseline row and the table row. --step N: the table's step multiple (1 = 4 s, 2 = 8 s ...). A file that needs no table (constant bitrate) has none.
Needs ffmpeg-free lame, a C compiler and numpy. Nothing here touches a card or the network."""
import argparse
import json
import random
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
BR = {  # (version family, layer III) kbit/s by index; family 1 = MPEG-1, 2 = MPEG-2 and 2.5
    1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0],
    2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]}
SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}      # by the 2-bit version id: 3 = MPEG-1, 2 = MPEG-2, 0 = MPEG-2.5


def parse_hdr(b, i):
    """-> (frame bytes, samples per frame, rate, kbps, channels) or None"""
    if i + 4 > len(b) or b[i] != 0xFF or (b[i + 1] & 0xE0) != 0xE0:
        return None
    v, lay = (b[i + 1] >> 3) & 3, (b[i + 1] >> 1) & 3
    if v == 1 or lay != 1:
        return None
    bri, sri, pad = (b[i + 2] >> 4) & 15, (b[i + 2] >> 2) & 3, (b[i + 2] >> 1) & 1
    if bri in (0, 15) or sri == 3:
        return None
    fam = 1 if v == 3 else 2
    kbps, rate = BR[fam][bri], SR[v][sri]
    spf = 1152 if fam == 1 else 576
    return (144 if fam == 1 else 72) * kbps * 1000 // rate + pad, spf, rate, kbps, 1 if (b[i + 3] >> 6) == 3 else 2


def walk(data):
    """ground truth: the file offset of every MPEG frame (the Info/Xing frame is frame 0 when there is one, as the driver counts it). -> dict(offs, spf, rate, first_off, id3)"""
    i = 0
    if data[:3] == b"ID3":
        i = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]) + (10 if data[5] & 0x10 else 0)
    end = len(data) - 128 if data[-128:-125] == b"TAG" else len(data)
    offs, first, spf, rate, kb = [], None, 0, 0, []
    while i + 4 <= end:
        h = parse_hdr(data, i)
        if h and i + h[0] + 4 <= len(data) and parse_hdr(data, i + h[0]) is not None and parse_hdr(data, i + h[0])[2] == h[2]:
            if first is None:
                first, spf, rate = i, h[1], h[2]
            offs.append(i)
            kb.append(h[3])
            i += h[0]
        elif h and i + h[0] >= end and first is not None:
            offs.append(i)                                                # the last frame
            kb.append(h[3])
            i += h[0]
        else:
            i += 1
    return dict(offs=np.array(offs, dtype=np.int64), kbps=np.array(kb), spf=spf, rate=rate, first_off=first, id3=data[:3] == b"ID3")


# ---------------------------------------------------------------- the harness
def build_harness(out=None):
    out = Path(out or ROOT / "build" / "mp3seek" / "p2_mp3_seek_harness")
    srcs = [ROOT / "sim/p2_mp3_seek_harness.c", ROOT / "sim/mp3v2_unit_regs.c", ROOT / "fw2/decode/poly_hw.c", ROOT / "fw2/cores/mp3_frames_core.h"] + \
           [ROOT / "fw2/decode/mp3v2" / n for n in ("mp3v2_decode.c", "front_a.c", "front_b.c", "front_c.c", "imdct.c", "dct32.c", "unit_glue.c")]
    if out.exists() and all(s.stat().st_mtime <= out.stat().st_mtime for s in srcs):
        return out
    for d in ("sim", "tools/mp3_v2", "tools/mp3v2"):
        if str(ROOT / d) not in sys.path:
            sys.path.insert(0, str(ROOT / d))
    import backend_check as BC
    import decode_check as DC
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["cc", *DC._sdk(), "-std=gnu11", "-O2", "-w", "-DP2_HOST", "-include", str(ROOT / "tools/mp3v2/backend_host_regs.h"), '-DTABLES_H="tables.h"', "-I", str(BC.poly_tables()),
           "-I", str(ROOT / "sim"), "-I", str(ROOT), "-I", str(ROOT / "fw2/cores"), "-o", str(out)] + [str(s) for s in srcs if s.suffix == ".c"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("harness build failed:\n" + r.stderr[-3000:])
    return out


def run_harness(path, targets, exe=None, table=None):
    """-> (header dict, [(target, plan_ok, byte_off, frame_idx, skip_before, land_off)]). table: a seek table file (8-byte little-endian entries) handed to the plan, or None"""
    exe = exe or build_harness()
    r = subprocess.run([str(exe), str(path)] + ([str(table)] if table else []), input="\n".join(str(t) for t in targets) + "\n", capture_output=True, text=True, timeout=300)
    hdr, rows = {}, []
    for ln in r.stdout.splitlines():
        if ln.startswith("H "):
            hdr = {k: int(v) for k, v in (kv.split("=") for kv in ln[2:].split())}
        elif ln.startswith("T "):
            rows.append(tuple(int(x) for x in ln[2:].split()))
    if not hdr or "open_failed" in hdr:
        raise RuntimeError(f"the driver could not open {path}: {r.stdout[:200]} {r.stderr[:200]}")
    return hdr, rows


# ---------------------------------------------------------------- measuring
def seek_table_file(data, mult, dst):
    """the seek table the library builder writes for this file (finest step x `mult`) as raw entries in `dst`; None when the file needs none"""
    import tau_seek
    tab = tau_seek.thin(tau_seek.table_for(data), mult)
    if not tab:
        return None
    Path(dst).write_bytes(b"".join(struct.pack("<II", b, f) for b, f in tab))
    return dst


def measure_file(path, targets=None, n=400, seed=1, exe=None, table=False, mult=1):
    """one file: ground truth walk, the real plan and the simulated landing for `targets` (track pair indices; default n random ones over the file). table: plan with the seek table. -> dict"""
    data = Path(path).read_bytes()
    tfile = None
    if table:
        import tempfile
        tfile = seek_table_file(data, mult, Path(tempfile.mkdtemp()) / "seek.bin")
    gt = walk(data)
    offs, spf, rate = gt["offs"], gt["spf"], gt["rate"]
    # a probe target fixes the header (trim, spf) so the random targets can span the track
    hdr, _ = run_harness(path, [0], exe, tfile)
    total_pairs = hdr["trim_P"] if hdr["trimmed"] else max(0, (len(offs) - (1 if hdr["xing_frames"] else 0)) * spf)
    if targets is None:
        rnd = random.Random(seed)
        lo, hi = 0, max(1, total_pairs - 4 * spf)
        targets = sorted(rnd.randrange(lo, hi) for _ in range(n))
    hdr, rows = run_harness(path, targets, exe, tfile)
    errs, bad, no_plan, past_end, false_sync = [], 0, 0, 0, 0
    for tg, ok, boff, fidx, skip, land in rows:
        if not ok:
            bad += 1
            no_plan += 1
            continue
        if land < 0:                                                        # the planned byte is past the last frame: the driver finds nothing and the track ends
            bad += 1
            past_end += 1
            continue
        k = int(np.searchsorted(offs, land))
        if k >= len(offs) or offs[k] != land:                               # accepted a position that is not a real frame start (a false sync)
            bad += 1
            false_sync += 1
            continue
        errs.append((k - fidx, tg))
    e = np.array([x[0] for x in errs], dtype=np.int64) if errs else np.zeros(0, dtype=np.int64)
    ms = e * spf * 1000.0 / rate
    cls = classify(hdr, len(data)) + (", CBR" if len(set(gt["kbps"][1:].tolist())) == 1 else ", VBR")
    out = dict(file=str(path), cls=cls + (", table" if tfile else ""), table_entries=(Path(tfile).stat().st_size // 8 if tfile else 0), hdr=hdr, size=len(data), frames=int(len(offs)), spf=spf, rate=rate, seconds=len(offs) * spf / rate, targets=len(rows), no_landing=bad, no_plan=no_plan, past_end=past_end, false_sync=false_sync, rows=rows,
               errs=errs)
    if len(e):
        out.update(max_abs_frames=int(np.abs(e).max()), max_abs_ms=float(np.abs(ms).max()), p99_ms=float(np.percentile(np.abs(ms), 99)), mean_ms=float(ms.mean()),
                   signed_min_ms=float(ms.min()), signed_max_ms=float(ms.max()), within1=float((np.abs(e) <= 1).mean()))
    return out


def classify(h, size):
    tag = "no tag" if not h["xing_frames"] else ("Xing+TOC" if h["vbr"] and h["has_toc"] else ("Xing" if h["vbr"] else "Info"))
    return tag


# ---------------------------------------------------------------- the builder's length estimate
def builder_estimate(path, table=False):
    """what tools/tau_library.py reads for the length (whole seconds) against the true length of the file. table: with the seek table feature the builder writes the true length of an
    untagged variable file (tau_seek.analyse)"""
    import tau_library as L
    import tau_seek
    gt = walk(Path(path).read_bytes())
    true = len(gt["offs"]) * gt["spf"] / gt["rate"]
    _, secs, _ = L.read_tags(Path(path))
    if table:
        secs = tau_seek.analyse(Path(path).read_bytes())[1] or secs
    return secs, true


# ---------------------------------------------------------------- synthetic classes
def synth_chunks(dur, rate, ch, seed=7, silent_start=0.0, loud_start=True):
    """int16 interleaved chunks of 20 s: segments of 2-9 s alternating a chord, loud noise, quiet noise, silence (so a VBR encoder's bitrate moves a lot; a CBR one does not care)."""
    rnd = np.random.RandomState(seed)
    done, kinds = 0, []
    t_total = int(dur * rate)
    kind, left = (0 if silent_start else 1), int(silent_start * rate) if silent_start else int(rnd.randint(3, 8) * rate)
    if silent_start:
        kind = 3
    while done < t_total:
        n = min(t_total - done, rate * 20)
        x = np.zeros(n)
        i = 0
        while i < n:
            m = min(left, n - i)
            t = (done + i + np.arange(m)) / rate
            if kind == 0:
                x[i:i + m] = 0.2 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 277 * t) + np.sin(2 * np.pi * 330 * t))
            elif kind == 1:
                x[i:i + m] = rnd.uniform(-0.6, 0.6, m)
            elif kind == 2:
                v = rnd.uniform(-1, 1, m)
                x[i:i + m] = 0.08 * np.convolve(v, np.ones(8) / 8, "same")
            i += m
            left -= m
            if left == 0:
                kind = int(rnd.choice([0, 1, 2, 3]))
                left = int(rnd.randint(2, 10) * rate)
        s = (np.clip(x, -1, 1) * 30000).astype("<i2")
        yield (s if ch == 1 else np.stack([s, s], axis=1)).tobytes()
        done += n


def make_synth(dst, dur, lame_args, rate=44100, ch=1 + 1, silent_start=0.0, cover=0, resample=None):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp.mp3")
    cmd = ["lame", "--quiet", "-q", "9", "-r", "-s", str(rate / 1000), "--signed", "--little-endian", "-m", "s" if ch == 2 else "m"] + list(lame_args) + ["-", str(tmp)]
    if resample:
        cmd[cmd.index("-")] = "--resample"
        cmd.insert(cmd.index("--resample") + 1, str(resample))
        cmd.insert(cmd.index("--resample") + 2, "-")
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for c in synth_chunks(dur, rate, ch, silent_start=silent_start):
        p.stdin.write(c)
    p.stdin.close()
    if p.wait():
        raise SystemExit("lame failed: " + " ".join(cmd))
    body = tmp.read_bytes()
    tmp.unlink()
    if cover:
        import cue_fixtures as F
        body = F.id3v2_chapters([], [], ver=3, apic=cover, tail=b"") + body
    dst.write_bytes(body)
    return dst


# name: (lame args, rate, channels, resample, silent start, cover bytes)
CLASSES = {
    "cbr128_info": (["-b", "128"], 44100, 2, None, 0, 0),
    "cbr128_notag": (["-b", "128", "-t"], 44100, 2, None, 0, 0),
    "cbr320_notag": (["-b", "320", "-t"], 44100, 2, None, 0, 0),
    "vbr_xing_toc": (["-V", "4"], 44100, 2, None, 0, 0),
    "vbr_notag": (["-V", "4", "-t"], 44100, 2, None, 0, 0),
    "vbr_notag_silent_start": (["-V", "4", "-t"], 44100, 2, None, 3.0, 0),
    "abr96_xing": (["--abr", "96"], 44100, 2, None, 0, 0),
    "abr96_notag": (["--abr", "96", "-t"], 44100, 2, None, 0, 0),
    "mono_lsf_cbr32_info": (["-b", "32"], 22050, 1, 22.05, 0, 0),
    "mono_lsf_cbr32_notag": (["-b", "32", "-t"], 22050, 1, 22.05, 0, 0),
    "mono_lsf_vbr_xing": (["-V", "6"], 22050, 1, 22.05, 0, 0),
    "mono_lsf_vbr_notag": (["-V", "6", "-t"], 22050, 1, 22.05, 0, 0),
    "mpeg25_cbr16_info": (["-b", "16"], 11025, 1, 11.025, 0, 0),
    "cover500k_cbr128_info": (["-b", "128"], 44100, 2, None, 0, 500000),
    "cover500k_vbr_notag": (["-V", "4", "-t"], 44100, 2, None, 0, 500000),
}
LONG = {   # name: (class, seconds)
    "long15_cbr128_info": ("cbr128_info", 900), "long15_vbr_xing_toc": ("vbr_xing_toc", 900), "long15_vbr_notag": ("vbr_notag", 900), "long15_abr96_notag": ("abr96_notag", 900),
    "long60_cbr128_info": ("cbr128_info", 3600), "long60_vbr_xing_toc": ("vbr_xing_toc", 3600), "long60_vbr_notag": ("vbr_notag", 3600), "long60_cbr128_notag": ("cbr128_notag", 3600),
}


def gen_classes(d, small=False, long=True):
    d = Path(d)
    out = {}
    for name, (args, rate, ch, rs, sil, cov) in CLASSES.items():
        p = d / f"{name}.mp3"
        if not p.exists():
            make_synth(p, 60 if small else 300, args, rate, ch, sil, cov, rs)
        out[name] = p
    if long and not small:
        for name, (cls, dur) in LONG.items():
            p = d / f"{name}.mp3"
            if not p.exists():
                args, rate, ch, rs, sil, cov = CLASSES[cls]
                make_synth(p, dur, args, rate, ch, sil, cov, rs)
            out[name] = p
    return out


def strip_tag(src, dst):
    """a copy of an MP3 without its Xing/Info/VBRI frame (the file as an encoder that writes no tag leaves it); False when there was none"""
    data = Path(src).read_bytes()
    gt = walk(data)
    if len(gt["offs"]) < 2:
        return False
    o = int(gt["offs"][0])
    n = int(gt["offs"][1]) - o
    frame = data[o:o + n]
    if not (b"Xing" in frame[:60] or b"Info" in frame[:60] or b"VBRI" in frame[:60]):
        return False
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_bytes(data[:o] + data[o + n:])
    return True


def real_cmd(ar):
    """every MP3 under a folder (read only), and a copy of each tagged one with the tag frame cut out"""
    files = sorted(Path(ar.dir).rglob("*.mp3"))[:ar.max_files]
    print(HEAD)
    agg = {}
    def one(path):
        for tb in ((False, True) if ar.table == "both" else (ar.table == "on",)):
            r = measure_file(path, n=ar.targets, table=tb)
            est = builder_estimate(path, tb)
            print(fmt_row(path.name[:40] + (" +table" if tb else ""), r, est), flush=True)
            if "max_abs_ms" in r:
                agg.setdefault(r["cls"], []).append((r["max_abs_ms"] / 1000, r["seconds"], est[0] - est[1]))
    for p in files:
        one(p)
        q = Path(ar.work) / (p.stem[:60] + ".notag.mp3")
        if strip_tag(p, q):
            one(q)
    print("\n| class | files | median of the worst landing error | worst of all | worst error / file length (median, max) | builder length error (median, worst) |\n|---|---|---|---|---|---|")
    for k, v in sorted(agg.items()):
        w = sorted(x[0] for x in v)
        ratio = sorted(100 * x[0] / x[1] for x in v)
        be = sorted(abs(x[2]) for x in v)
        print(f"| {k} | {len(v)} | {w[len(w) // 2]:.1f} s | {w[-1]:.1f} s | {ratio[len(ratio) // 2]:.2f}%, {ratio[-1]:.2f}% | {be[len(be) // 2]:.0f} s, {be[-1]:.0f} s |")


def fmt_row(name, r, est=None):
    if "max_abs_ms" not in r:
        return f"| {name} | {r['cls']} | - | - | - | - | - | - | {100 * r['no_landing'] / r['targets']:.0f}% | - |"
    e = f"{est[0] - est[1]:+.0f} s" if est else "-"
    return (f"| {name} | {r['cls']} | {r['seconds'] / 60:.1f} min | {r['max_abs_frames']} | {r['max_abs_ms']:.0f} | {r['p99_ms']:.0f} | {r['mean_ms']:+.0f} | {r['within1'] * 100:.0f}% | {100 * r['no_landing'] / r['targets']:.0f}% | {e} |")


HEAD = "| file | class | length | max frames | max ms | p99 ms | mean ms (signed) | within 1 frame | plan points past the end | builder length error |\n|---|---|---|---|---|---|---|---|---|---|"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classes")
    c.add_argument("--dir", default=str(ROOT / "work" / "mp3_seek"))
    c.add_argument("--small", action="store_true")
    c.add_argument("--no-long", action="store_true")
    c.add_argument("--targets", type=int, default=400)
    c.add_argument("--json")
    c.add_argument("--table", choices=("off", "on", "both"), default="off")
    c.add_argument("--step", type=int, default=1)
    f = sub.add_parser("file")
    f.add_argument("path")
    f.add_argument("--targets", type=int, default=400)
    f.add_argument("--table", choices=("off", "on", "both"), default="off")
    f.add_argument("--step", type=int, default=1)
    rl = sub.add_parser("real")
    rl.add_argument("dir")
    rl.add_argument("--max-files", type=int, default=40)
    rl.add_argument("--table", choices=("off", "on", "both"), default="off")
    rl.add_argument("--targets", type=int, default=200)
    rl.add_argument("--work", default=str(ROOT / "work" / "mp3_seek" / "real_stripped"))
    a = sub.add_parser("albums")
    a.add_argument("--media", default=str(ROOT / "work" / "cue_test_media"))
    a.add_argument("--table", choices=("off", "on", "both"), default="off")
    ar = ap.parse_args()
    if ar.cmd == "classes":
        files = gen_classes(ar.dir, ar.small, not ar.no_long)
        print(HEAD)
        res = {}
        for name, p in files.items():
            for tb in ((False, True) if ar.table == "both" else (ar.table == "on",)):
                r = measure_file(p, n=ar.targets, table=tb, mult=ar.step)
                res[name + (" +table" if tb else "")] = {k: v for k, v in r.items() if k not in ("rows", "errs", "hdr")}
                print(fmt_row(name + (" +table" if tb else ""), r, builder_estimate(p, tb)), flush=True)
        if ar.json:
            Path(ar.json).write_text(json.dumps(res, indent=1))
    elif ar.cmd == "real":
        real_cmd(ar)
    elif ar.cmd == "file":
        print(HEAD)
        for tb in ((False, True) if ar.table == "both" else (ar.table == "on",)):
            r = measure_file(ar.path, n=ar.targets, table=tb, mult=ar.step)
            print(fmt_row(Path(ar.path).name + (" +table" if tb else ""), r, builder_estimate(ar.path, tb)))
    else:
        media = Path(ar.media)
        exp = json.loads((media / "expected.json").read_text())
        print(HEAD)
        for name, e in sorted(exp.items()):
            if not name.startswith("CUE H"):
                continue
            p = next((media / "Assets/tau/common" / name).glob("*.mp3"))
            hdr, _ = run_harness(p, [0])
            ch_ms = e.get("chapter_ms") or next(v["chapter_ms"] for v in exp.values() if isinstance(v, dict) and v.get("chapter_ms"))      # H2 has the same chapters as H1
            tg = [ms * hdr["rate"] // 1000 for ms in ch_ms]
            for tb in ((False, True) if ar.table == "both" else (ar.table == "on",)):
                r = measure_file(p, targets=tg, table=tb)
                print(fmt_row(name + (" +table" if tb else ""), r, builder_estimate(p, tb)))
                spf, rate = r["spf"], r["rate"]
                print("    chapter start errors (ms): " + ", ".join(f"{k * spf * 1000 / rate:+.0f}" for k, _ in r["errs"]) + (f"   [{r['no_landing']} planned past the end of the file]" if r["no_landing"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
