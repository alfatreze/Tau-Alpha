#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The PSRAM-backed user-state slot test (tau_user_slot.sv, TAU_USERSLOT; RTL_BUNDLE_0_9.md R5): make the seed file and check the file the Pocket wrote back.

  python3 tools/decode_userslot_probe.py --make FILE        the 131,072-byte seed (a fixed pattern, never zero)
  python3 tools/decode_userslot_probe.py FILE [--json]       compare the file on the card with the pattern

The release firmware ignores the slot, so the whole test is the round trip: at boot the Pocket writes the seed into PSRAM through the slot, at Quit the slot reads it back out of PSRAM
(prefetch cache, one-word-late bridge reads) and the Pocket writes it over the file. The file must come back identical. A cache miss shows as 0xBADBAD01, a skipped or repeated word as
a shifted run, a wrong word as itself. The report gives the count, the first and last word, and the runs, so the reading order of the Pocket can be seen: a short run of BADBAD01 at one
place means one jump, a long run from word 0 means block 0 was not ready at the first read.
Exit code 0 = identical to the seed pattern, 2 = anything else (differences, a zero file, a wrong size)."""
import json, struct, sys
WORDS = 32768
M = 0xFFFFFFFF


def pat(i):
    x = (i * 0x9E3779B1 + 0x1F2E3D4C) & M
    x ^= x >> 15; x = (x * 0x2C1B3C6D) & M; x ^= x >> 12; x = (x * 0x297A2D39) & M; x ^= x >> 15
    return x or 1


def seed():
    return struct.pack(">%dI" % WORDS, *[pat(i) for i in range(WORDS)])


def runs(bad):
    out, start, prev = [], None, None
    for i in bad:
        if start is None: start = prev = i
        elif i == prev + 1: prev = i
        else: out.append((start, prev)); start = prev = i
    if start is not None: out.append((start, prev))
    return out


def decode(data):
    if len(data) != WORDS * 4:
        return {"status": "bad", "why": f"size {len(data)} instead of {WORDS * 4}"}
    w = struct.unpack(">%dI" % WORDS, data)
    if not any(w):
        return {"status": "zero", "why": "all zero: the slot gave back nothing (or the file was never written)"}
    bad = [i for i in range(WORDS) if w[i] != pat(i)]
    badbad = [i for i in bad if w[i] == 0xBADBAD01]
    r = {"words": WORDS, "different": len(bad), "cache_misses_in_file": len(badbad), "runs": [f"{a}-{b}" for a, b in runs(bad)][:12]}
    if not bad:
        r.update(status="ok", why="the whole 128 KiB came back identical through PSRAM and the prefetch cache")
    else:
        r.update(status="bad", first_word=bad[0], last_word=bad[-1], why=f"{len(bad)} words differ ({len(badbad)} of them 0xBADBAD01 = a read that missed the cache)")
    return r


def main(argv):
    if len(argv) == 3 and argv[1] == "--make":
        open(argv[2], "wb").write(seed()); print(f"wrote {argv[2]}: {WORDS * 4} bytes"); return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__); return 2
    r = decode(open(args[0], "rb").read())
    if "--json" in argv: print(json.dumps(r))
    else:
        for k, v in r.items(): print(f"{k}: {v}")
    return 0 if r["status"] == "ok" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
