# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Deep-reservoir test streams (pre-roll stress) for the Mera tests (own code, Tau Alpha). The WP-08 builder (tools/mp3_v2/stream_builder.py) with the main_data_begin of
every frame forced to its maximum, so a concealment is followed by WARMUP frames and a seek needs the full pre-roll. Moved here from sim/test_mp3_driver_edge.py (WP-11)
when that Helix-based driver test was retired (B-1265); sim/test_mp3v2_decode.py uses it."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))


def deep_stream(ri, mode, br_idx, nframes=34, seed=900):
    import stream_builder as SB
    rng = SB.Rng(seed); ver = SB.VERSION_OF[ri]; nch = 1 if mode == 3 else 2; ngr = 2 if ver == 1 else 1; cap = 511 if ver == 1 else 255
    C = SB.frame_len(ver, br_idx, ri, 0) - 4 - SB.si_size(ver, nch)
    frames, cur = [], 0
    for f in range(nframes):
        grans = [[SB.gen_granule(rng, ri, ver, 0, 0, nbig=1, nq=0, sfc=0, preflag=0, tabs=[1, 1, 1]) for _ in range(nch)] for _ in range(ngr)]
        L = 0
        for gi, row in enumerate(grans):
            for c in range(nch): L += SB.encode_granule(row[c], ri, ver, 0, 0)[0].n()
        L = (L + 7) // 8; area = f * C
        mdb = min(cap, area - cur) if f else 0
        frames.append(dict(grans=grans, mdb=mdb)); cur = area - mdb + L
    return SB.build_frames(ri, mode, frames, br_idx)[0]
