#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for tools/mp3_landing.py, the builder's landing gate for MP3 cue tracks and chapters (MP3_SEEK_LANDING_MEASUREMENT.md option A, D-C21.3).

  1. fabricated byte streams: constant bitrate passes (with and without an Info frame, ID3v2 in front, an ID3v1 tag behind), a mixed bitrate, a free-format header and junk are refused.
  2. against the measurement: on real lame files of every synthetic class the gate agrees with the REAL mp3d_plan_seek result (sim/p2_mp3_seek_harness.c): it passes exactly the
     files that land within one frame at every target, and refuses every file that does not. Skipped (part 1 only) when lame or numpy is missing."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import mp3_landing as G

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


def frame(b2, n=1):
    """MPEG-1 Layer III 44.1 kHz stereo frames: header byte 2 picks the bitrate (0x90 = 128, 0xA0 = 160, 0x50 = 64 kb/s); padding 0 so the sizes are 417, 522, 208"""
    size = {0x90: 417, 0xA0: 522, 0x50: 208}[b2]
    return (bytes([0xFF, 0xFB, b2, 0x64]) + bytes(size - 4)) * n


def info_frame(b2=0x90):
    f = bytearray(frame(b2))
    f[36:40] = b"Info"
    return bytes(f)


def syncsafe(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def main():
    d = Path(tempfile.mkdtemp())
    p = d / "a.mp3"

    def ok(data):
        p.write_bytes(data)
        return G.landing_ok(p)
    check("constant 128 kb/s with no tag passes", ok(frame(0x90, 200))[0])
    check("constant 128 kb/s behind an Info frame passes (the tag frame is not an audio frame)", ok(info_frame() + frame(0x90, 200))[0])
    check("an Info frame with another bitrate than the audio does not count as audio", ok(info_frame(0xA0) + frame(0x90, 200))[0])
    id3 = b"ID3\x03\x00\x00" + syncsafe(500) + bytes(500)
    check("an ID3v2 tag in front and an ID3v1 tag behind are skipped", ok(id3 + frame(0x90, 200) + b"TAG" + bytes(125))[0])
    ok_, why = ok(frame(0x90, 100) + frame(0xA0, 100))
    check("a bitrate that changes is refused, and says so", not ok_ and "variable bitrate (128 to 160 kb/s" in why, why)
    check("alternating bitrates (an ABR/VBR file) are refused", not ok(frame(0x90) + frame(0xA0) + frame(0x90) + frame(0x50) + frame(0x90, 50))[0])
    check("a single stray frame of another bitrate refuses the file (a seek past it lands off)", not ok(frame(0x90, 300) + frame(0x50) + frame(0x90, 300))[0])
    check("no frame at all is refused", not ok(b"not an mp3 file at all" * 50)[0])
    check("an unreadable file is refused", not G.landing_ok(d / "missing.mp3")[0])
    check("a free-format header (bitrate index 0) is not a frame, so the file is refused", not ok(bytes([0xFF, 0xFB, 0x00, 0x64]) + bytes(500) * 10)[0])
    check("a one-frame file (the test fixtures') passes", ok(frame(0x90))[0])

    # ---- the builder must not offer what the firmware refuses (B-1342: the first gate emitted MP3 cue tracks that cue_open() refuses to play)
    import tau_library as L
    glue = (ROOT / "fw2/transport/cue_glue.c").read_text()
    refuses_mp3_cue = "library_codec(id) == 2u)) { cs.cue = 0;" in glue
    check("interlock: the builder offers MP3 cue tracks only if the firmware (cue_glue.c cue_open) does not refuse them", not (L.CUE_MP3 and refuses_mp3_cue), (L.CUE_MP3, refuses_mp3_cue))

    # ---- against the real plan
    import shutil
    try:
        import numpy  # noqa: F401
    except ImportError:
        print("skip: numpy not installed, the comparison with the real mp3d_plan_seek was not run")
        numpy = None
    if numpy is None or not shutil.which("lame"):
        print("skip: lame or numpy missing, the comparison with the real mp3d_plan_seek was not run")
    else:
        import measure_mp3_seek as M
        M.build_harness()
        agree, rows = True, []
        for name in ("cbr128_info", "cbr128_notag", "cbr320_notag", "mono_lsf_cbr32_info", "cover500k_cbr128_info", "vbr_xing_toc", "vbr_notag", "abr96_xing", "abr96_notag",
                     "mono_lsf_vbr_xing", "mono_lsf_vbr_notag", "cover500k_vbr_notag"):
            args, rate, ch, rs, sil, cov = M.CLASSES[name]
            f = M.make_synth(d / f"{name}.mp3", 45, args, rate, ch, sil, cov, rs)
            r = M.measure_file(f, n=120)
            lands = r["max_abs_frames"] <= 1 and r["no_landing"] == 0
            gate, why = G.landing_ok(f)
            rows.append((name, lands, gate))
            check(f"{name}: the gate says {'pass' if lands else 'refuse'} like the real plan (max {r['max_abs_frames']} frames)", gate == lands, why)
        check("the gate passes every CBR class and refuses every VBR/ABR class", all(g == ("cbr" in n and "vbr" not in n) for n, _, g in rows), rows)
    shutil.rmtree(d, ignore_errors=True)
    print("FAILED" if fails else "PASSED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
