#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/decode_userslot_probe.py: the seed decodes as ok; a file with a run of 0xBADBAD01 misses, a single wrong word, a zero file and a short file do not, and the report names the runs."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import decode_userslot_probe as d
s = d.seed()
assert len(s) == d.WORDS * 4 and s != bytes(len(s))
assert d.decode(s)["status"] == "ok"
assert len(set(struct.unpack(">%dI" % d.WORDS, s))) == d.WORDS, "the pattern repeats a word: a shifted run could go unseen"
w = list(struct.unpack(">%dI" % d.WORDS, s)); w[100:104] = [0xBADBAD01] * 4; w[5000] ^= 1
r = d.decode(struct.pack(">%dI" % d.WORDS, *w))
assert r["status"] == "bad" and r["different"] == 5 and r["cache_misses_in_file"] == 4 and r["runs"] == ["100-103", "5000-5000"], r
assert d.decode(bytes(d.WORDS * 4))["status"] == "zero" and d.decode(s[:1000])["status"] == "bad"
shifted = struct.pack(">%dI" % d.WORDS, *([d.pat(0)] + list(struct.unpack(">%dI" % d.WORDS, s))[:-1]))   # every word one late (the buffered-read mistake of B-1123)
assert d.decode(shifted)["different"] >= d.WORDS - 1
print("PASSED: test_userslot_probe")
