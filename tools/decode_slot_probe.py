#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Read the 128 KiB slot probe file (tau-slot-probe.bin, the test of RTL_BUNDLE_0_9.md section 1a) back on the Mac after a Quit and say what the Pocket did.

  python3 tools/decode_slot_probe.py /Volumes/Pock/Saves/<platform>/<core folder>/tau-slot-probe.bin     (add --json for a machine-readable line)

The core (src/fpga/core/tau_slot_probe.sv) serves 32,768 big-endian words (bridge_endian_little = 0: the first file byte is bits 31:24) at Quit: a 16-word header, then a pattern for the seed in header word 3. The header reports the LOAD of this
boot, so the first Quit after a fresh install (zero file) proves the Pocket delivered 32,768 words (rx_words); the second boot proves the pattern came back unchanged and in full.
Verdict: PASS = a file of 131,072 bytes, boots >= 2, 32,768 words received, last index 32,767, no sequence error, no mismatch, no write past the end, and the pattern in the file is intact.
Exit code 0 = PASS, 1 = a zero file (nothing came back) or boots 1 (run the core once more: the second boot is the one that checks the full round trip), 2 = a failure."""
import json, struct, sys
WORDS, MAGIC, M = 32768, 0x32315354, 0xFFFFFFFF
K = 0x9E3779B1


def pat(seed, i):
    m = (i * K) & M
    return ((m ^ (m >> 13)) ^ seed) & M


def decode(data):
    if len(data) != WORDS * 4:
        return {"status": "bad", "why": f"size {len(data)} instead of {WORDS * 4}"}
    w = struct.unpack(">%dI" % WORDS, data)
    if not any(w):
        return {"status": "zero", "why": "all zero: the file never came back (the core did not serve it, or the Quit write did not happen)"}
    if w[0] != MAGIC or w[1] != 1:
        return {"status": "bad", "why": f"magic {w[0]:08x} version {w[1]}"}
    bad = [i for i in range(16, WORDS) if w[i] != pat(w[3], i)]
    r = {"boots": w[2], "seed": f"{w[3]:08x}", "rx_words": w[4], "rx_max_idx": w[5], "seq_errors": w[6], "first_seq_error_idx": w[7], "mismatches": w[8],
         "first_mismatch_idx": w[9], "writes_past_end": w[10], "previous_magic_ok": w[11], "rx_checksum": f"{w[12]:08x}", "pattern_bad_words_in_file": len(bad)}
    if bad:
        r.update(status="bad", why=f"{len(bad)} words of the served pattern differ in the file (first at word {bad[0]}): the Quit write is damaged")
    elif w[2] < 2:
        r.update(status="first", why="boot 1: the load of the zero file is reported (rx_words), but the round trip of the pattern is checked only on boot 2")
    elif w[4] == WORDS and w[5] == WORDS - 1 and w[6] == 0 and w[8] == 0 and w[10] == 0 and w[11] == 1:
        r.update(status="ok", why="the whole 128 KiB slot arrived at boot and left at Quit, in order and unchanged")
    else:
        r.update(status="bad", why=f"the load of this boot was short or wrong: {w[4]} words, last index {w[5]}, {w[6]} sequence errors, {w[8]} mismatches, {w[10]} past the end")
    return r


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__); return 2
    r = decode(open(args[0], "rb").read())
    if "--json" in argv:
        print(json.dumps(r))
    else:
        for k, v in r.items():
            print(f"{k}: {v}")
    return {"ok": 0, "first": 1, "zero": 1}.get(r["status"], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
