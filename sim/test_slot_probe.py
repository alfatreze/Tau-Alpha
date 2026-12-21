#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The 128 KiB slot probe: the RTL bench (sim/tb_tau_slot_probe.v), then tools/decode_slot_probe.py on the file the bench's boot 2 produced (must say ok), on a damaged copy (bad) and a zero file."""
import os, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import decode_slot_probe as d
root = os.path.join(os.path.dirname(__file__), "..")
with tempfile.TemporaryDirectory() as t:
    vvp, out = os.path.join(t, "t.vvp"), os.path.join(t, "file.hex")
    srcs = [os.path.join(root, "sim/tb_tau_slot_probe.v"), os.path.join(root, "src/fpga/core/tau_slot_probe.sv")]
    subprocess.check_call(["iverilog", "-g2012", "-o", vvp] + srcs)
    log = subprocess.run(["vvp", vvp, "+OUT=" + out], capture_output=True, text=True).stdout
    sys.stdout.write(log)
    if "PASSED: tb_tau_slot_probe" not in log:
        sys.exit("FAILED: the RTL bench")
    words = [int(x, 16) for x in open(out).read().split()]
    data = struct.pack(">%dI" % d.WORDS, *words)
    r = d.decode(data)
    if r["status"] != "ok" or r["boots"] != 2:
        sys.exit(f"FAILED: decoder on the boot-2 file: {r}")
    w2 = list(words); w2[20000] ^= 1
    if d.decode(struct.pack(">%dI" % d.WORDS, *w2))["status"] != "bad":
        sys.exit("FAILED: decoder accepted a damaged file")
    if d.decode(bytes(d.WORDS * 4))["status"] != "zero" or d.decode(data[:65536])["status"] != "bad":
        sys.exit("FAILED: decoder on a zero or short file")
    print("PASSED: test_slot_probe (RTL bench, decoder ok/bad/zero/short)")
