#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-21 (host only): fuzz, mutation and soak of the whole decoder (fw2/decode/mp3v2) under ASan + UBSan.

Driver: tools/mp3v2/fuzz_harness.c (deterministic seeded mutation fuzzer; libFuzzer is not available in this toolchain), seeds = the checked-in WP-08 corpus
tools/mp3_v2/corpus/*.l3 (27 streams, about 50 KB: every block type, table, MPEG-1 / 2 / 2.5, stereo / joint / dual / mono, container tags). Four modes, each its own
decoder state and seed set: m1st (MPEG-1 stereo), m1mono, m2st (MPEG-2 and 2.5 stereo), m2mono. Mutations: bit flips, byte runs, zero/0xFF runs, splices, header edits,
random payload, truncation, trailing garbage; restarts (reset, init), pre-gain changes, the window unit switched off and on, tag and unconfirmed flags. Every call gets a
malloc'd copy of exactly `avail` bytes (ASan sees a read past avail), guard words around the pcm buffer, and the invariants listed in fuzz_harness.c (status valid, consumed,
pair count in range, no write outside the pcm, window-unit protocol, bounded work: at most 52 window-unit go operations per frame (36 slots + the 16-slot self-test of a format-change restart), counters consistent).

  python3 sim/test_mp3v2_fuzz.py                 short run: MERA_FUZZ_CALLS calls per mode (default 20000), about 30 s
  MERA_FUZZ_CALLS=100000 python3 sim/test_mp3v2_fuzz.py     the long soak (the WP-21 gate: 10^5 calls per mode, clean)
Environment: MERA_FUZZ_CALLS, MERA_FUZZ_SEED (default 1), MERA_FUZZ_JOBS (parallel modes, default 4), MERA_FUZZ_NO_RED=1 skips the red check.
The red check builds a mutant decoder (the NEED_DATA length check loosened by 8 bytes) and requires the fuzzer to catch it. Exit 1 on any failure.
Host only: nothing here ran on a Pocket."""
import json, os, subprocess, sys, tempfile, hashlib, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    sys.path.insert(0, str(ROOT / d))
os.environ.setdefault("SDKROOT", "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
import decode_check as D

FUZZ = D.HERE / "fuzz_harness.c"
MODES = ("m1st", "m1mono", "m2st", "m2mono")
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:900]))
    if not ok: fails += 1
    return ok


def build(src_dir=None, name="fuzz_harness"):
    import backend_check as B
    D.OUT.mkdir(parents=True, exist_ok=True)
    t = D.tree(src_dir); d = t / "fw2/decode/mp3v2"
    pt = B.poly_tables()
    extra = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g", "-fno-omit-frame-pointer"]
    srcs = [FUZZ] + [d / n for n in D.STAGES] + [D.POLY_HW]
    deps = [D.HARN, D.WALK, D.REGS, pt / "tables.h", ROOT / "sim/mp3_poly_model_core.h"] + [d / n for n in D.HEADERS]
    key = hashlib.sha256(b"".join(p.read_bytes() for p in srcs + deps) + " ".join(D.FLAGS + extra).encode()).hexdigest()
    exe = D.OUT / (name + "_" + key[:12])
    if not exe.exists():
        cmd = [os.environ.get("CC", "cc"), *D._sdk(), *D.FLAGS, "-Wno-unused-function", *extra, "-DP2_HOST", "-DMP3V2_DEC_TRACE",
               "-include", str(D.REGS), '-DTABLES_H="tables.h"', "-I", str(pt), "-I", str(ROOT / "sim"), "-I", str(t), "-I", str(d), "-I", str(D.HERE),
               "-o", str(exe), *map(str, srcs)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode: raise RuntimeError("fuzz build failed: " + r.stderr[-2500:])
    return exe


def run_modes(exe, calls, seed, jobs):
    """run every mode (up to `jobs` at once); returns {mode: (returncode, json or None, stderr)}"""
    out, pending, running = {}, list(MODES), {}
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0:abort_on_error=0", UBSAN_OPTIONS="print_stacktrace=1")
    while pending or running:
        while pending and len(running) < jobs:
            m = pending.pop(0)
            running[m] = subprocess.Popen([str(exe), str(D.CORPUS), "--mode", m, "--calls", str(calls), "--seed", str(seed)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        for m, p in list(running.items()):
            try: so, se = p.communicate(timeout=0.2)
            except subprocess.TimeoutExpired: continue
            js = None
            if p.returncode == 0:
                try: js = json.loads(so.strip().splitlines()[-1])
                except Exception: pass
            out[m] = (p.returncode, js, se); del running[m]
    return out


def main():
    calls = int(os.environ.get("MERA_FUZZ_CALLS", "20000"))
    seed = int(os.environ.get("MERA_FUZZ_SEED", "1"))
    jobs = int(os.environ.get("MERA_FUZZ_JOBS", "4"))
    check("seed corpus present and small", D.CORPUS.is_dir() and 0 < sum(f.stat().st_size for f in D.CORPUS.glob("*.l3")) < 200_000)
    exe = build()
    res = run_modes(exe, calls, seed, jobs)
    for m in MODES:
        rc, js, se = res[m]
        if not check("fuzz %s: %d calls clean under ASan/UBSan, invariants hold" % (m, calls), rc == 0 and js is not None, "rc=%s %s" % (rc, se[-700:])): continue
        s = js["statuses"]
        check("fuzz %s: every call counted and the run exercised decode, warm-up/concealment and the length/header guards" % m,
              js["calls"] == calls and sum(s.values()) == calls and s["ok"] > 0 and (s["concealed"] + s["warmup"]) > 0 and s["need_data"] > 0 and s["sync_bad"] + s["unsupported"] > 0 and s["bad_arg"] == 0, js)
        check("fuzz %s: restarts and re-inits happened (calls>=2000 only)" % m, calls < 2000 or (js["restarts"] > 0 and js["inits"] > 0), js)
        check("fuzz %s: bounded work (max window-unit go per frame <= 52)" % m, js["max_go_per_frame"] <= 52, js)
        print("     %s: ok %d warmup %d concealed %d dropped %d need_data %d sync_bad %d unsupported %d | sound calls %d | mutations %s | restarts %d inits %d | max go/frame %d | slowest call %d us"
              % (m, s["ok"], s["warmup"], s["concealed"], s["dropped"], s["need_data"], s["sync_bad"], s["unsupported"], js["sound_calls"], js["mutations"], js["restarts"], js["inits"], js["max_go_per_frame"], js["max_call_us"]))
    if not os.environ.get("MERA_FUZZ_NO_RED"):
        td = tempfile.mkdtemp()
        try:
            t = Path(td) / "tree"; (t / "fw2/decode/mp3v2").mkdir(parents=True); (t / "fw").mkdir()
            src = (D.DEC / "mp3v2_decode.c").read_text()
            old = "if (avail < h.frame_bytes) return MP3V2_ST_NEED_DATA;"
            assert old in src
            (t / "fw2/decode/mp3v2/mp3v2_decode.c").write_text(src.replace(old, "if (avail + 8u < h.frame_bytes) return MP3V2_ST_NEED_DATA;"))
            mexe = build(t, "fuzz_mutant")
            r = run_modes(mexe, 3000, seed, 4)
            check("red: a decoder that reads up to 8 bytes past avail is caught by the fuzzer in every mode", all(r[m][0] != 0 for m in MODES), {m: r[m][0] for m in MODES})
        finally:
            shutil.rmtree(td, ignore_errors=True)
    print("FAILURES: %d" % fails if fails else "ALL PASS (fuzz %d calls per mode, seed %d)" % (calls, seed))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
