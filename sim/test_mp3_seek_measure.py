#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for tools/measure_mp3_seek.py (docs/specs/features/library/MP3_SEEK_LANDING_MEASUREMENT.md, D-C21.3): the REAL mp3d_plan_seek (sim/p2_mp3_seek_harness.c, compiled from
fw2/cores/mp3_frames_core.h) against a ground truth from an independent header walk, on small synthetic files of each class. It asserts the bounds the document states:
  PASS classes (the landing is exact to within one frame): CBR with an Info frame, CBR with no tag (first-frame bitrate), covers, low-rate and mono/LSF CBR.
  KNOWN WEAKNESS (asserted as weaknesses, so a later fix flips the assertion on purpose): VBR with a Xing TOC (error of the order of 1% of the file), VBR/ABR with no tag (tens of percent),
  and the builder's length estimate for a file without a header. No firmware behaviour is changed by this test or by the tool."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import measure_mp3_seek as M
import numpy as np

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


DUR = 45


def main():
    import shutil
    if not shutil.which("lame"):
        print("skip: lame not installed")
        sys.exit(0)
    M.build_harness()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        res = {}
        for name in ("cbr128_info", "cbr128_notag", "cbr320_notag", "vbr_xing_toc", "vbr_notag", "vbr_notag_silent_start", "abr96_xing", "abr96_notag", "mono_lsf_cbr32_info",
                     "mono_lsf_vbr_xing", "mono_lsf_vbr_notag", "cover500k_cbr128_info", "cover500k_vbr_notag"):
            args, rate, ch, rs, sil, cov = M.CLASSES[name]
            p = M.make_synth(td / f"{name}.mp3", DUR, args, rate, ch, sil, cov, rs)
            res[name] = (M.measure_file(p, n=120), M.builder_estimate(p), p)
        r = res
        # the ground truth itself: the walk finds every frame of a file whose Info frame states the count
        r0, _, p0 = r["cbr128_info"]
        check("ground truth: the header walk counts the frames the Info frame states (+ the Info frame)", r0["frames"] == r0["hdr"]["xing_frames"] + 1, (r0["frames"], r0["hdr"]["xing_frames"]))
        check("the driver read an Info frame, a trim and a 3-frame pre-roll from the real file", r0["hdr"]["xing_frames"] > 0 and r0["hdr"]["trimmed"] == 1 and r0["hdr"]["warm"] >= 3)
        for name, v in r.items():
            if "_notag" in name and ("vbr" in name or "abr" in name):
                continue
            check(f"{name}: every planned byte is inside the file and lands on a real frame start", v[0]["no_landing"] == 0, (v[0]["no_plan"], v[0]["past_end"], v[0]["false_sync"]))
        for name in ("vbr_notag", "abr96_notag", "mono_lsf_vbr_notag", "cover500k_vbr_notag"):
            v = r[name][0]
            check(f"KNOWN WEAKNESS {name}: for many targets the plan points past the end of the file (the seek finds no frame)", v["past_end"] > 0.2 * v["targets"], (v["past_end"], v["targets"]))
        check("no plan is ever refused for a file that opened (the plan is always produced, just wrong)", all(v[0]["no_plan"] == 0 for v in r.values()))
        check("a false sync is never accepted as a landing", all(v[0]["false_sync"] == 0 for v in r.values()))
        # PASS classes: within one frame
        for name in ("cbr128_info", "cbr128_notag", "cbr320_notag", "mono_lsf_cbr32_info", "cover500k_cbr128_info"):
            check(f"{name}: lands within 1 frame ({M.classify(r[name][0]['hdr'], 0)})", r[name][0]["max_abs_frames"] <= 1, r[name][0]["max_abs_frames"])
        check("CBR with an Info frame is exact (0 frames) at every target", r["cbr128_info"][0]["max_abs_frames"] == 0)
        # KNOWN WEAKNESSES
        for name in ("vbr_xing_toc", "abr96_xing", "mono_lsf_vbr_xing"):
            e = r[name][0]
            check(f"KNOWN WEAKNESS {name}: the Xing TOC lands off by more than 1 frame, within 2% of the file", 1 < e["max_abs_frames"] and e["max_abs_ms"] <= 0.02 * e["seconds"] * 1000,
                  (e["max_abs_frames"], e["max_abs_ms"], e["seconds"]))
        for name in ("vbr_notag", "vbr_notag_silent_start", "abr96_notag", "mono_lsf_vbr_notag", "cover500k_vbr_notag"):
            e = r[name][0]
            check(f"KNOWN WEAKNESS {name}: no tag and a variable bitrate lands off by more than 10% of the file", e["max_abs_ms"] > 0.10 * e["seconds"] * 1000, (e["max_abs_ms"], e["seconds"]))
        # the builder's length estimate (tools/tau_library.py)
        for name in ("cbr128_info", "cbr128_notag", "vbr_xing_toc", "abr96_xing"):
            secs, true = r[name][1]
            check(f"builder length estimate {name}: within 1 s", abs(secs - true) <= 1.0, (secs, true))
        for name in ("vbr_notag", "vbr_notag_silent_start", "mono_lsf_vbr_notag"):
            secs, true = r[name][1]
            check(f"KNOWN WEAKNESS builder length estimate {name}: off by more than 20%", abs(secs - true) > 0.20 * true, (secs, true))
        # the harness is sensitive: a file with its Info frame cut out is a different class and its result changes
        pt = td / "cut.mp3"
        ok = M.strip_tag(r["vbr_xing_toc"][2], pt)
        rc = M.measure_file(pt, n=60)
        check("sensitivity: the same VBR audio with its Xing frame cut out lands far worse than with it", ok and rc["max_abs_ms"] > 5 * r["vbr_xing_toc"][0]["max_abs_ms"], (rc.get("max_abs_ms"), r["vbr_xing_toc"][0]["max_abs_ms"]))
    print("FAILED" if fails else "PASSED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
