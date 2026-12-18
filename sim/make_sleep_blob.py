#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The blob that sim/tb_sleep_soc.v plays as the Pocket's wake: two generations (sequence 20 and 19) of the sleep record, CPU-order words, one hex word per line, made with an independent model (struct + zlib CRC-32).
usage: make_sleep_blob.py OUT.hex"""
import struct, sys, zlib
CV, BID = 0x4D50331B, 0x5B106DFD


def model(seq, **kw):
    r = dict(started=1, playing=0, held=1, repeat=1, shuffle=0, keep=0, exact=1, kind=2, parent=7, qpos=33, qn=300, seed=0, anchor=0xFFFF, id=1234, pos=4000000, volume=42, rg_mode=1, rate_mode=0, sel_pitch=0, sel_stretch=0)
    r.update(kw)
    w = [0] * 32
    w[0] = 0x54534C50; w[1] = 1 | (32 << 8); w[2] = seq; w[3] = CV; w[4] = BID
    w[5] = r["started"] | r["playing"] * 2 | r["held"] * 4 | r["shuffle"] * 8 | r["keep"] * 16 | r["exact"] * 32 | (r["repeat"] & 3) << 8
    w[6] = r["kind"] | r["parent"] << 8; w[7] = r["qpos"] | r["qn"] << 16; w[8] = r["seed"]; w[9] = r["anchor"]; w[10] = r["id"]; w[11] = r["pos"]
    w[12] = r["volume"] | r["rg_mode"] << 8 | r["rate_mode"] << 12 | r["sel_pitch"] << 16 | r["sel_stretch"] << 20
    w[31] = zlib.crc32(struct.pack("<31I", *w[:31])) & 0xFFFFFFFF
    return w


blob = model(20) + model(19, id=1233, pos=3900000)
open(sys.argv[1], "w").write("".join("%08x\n" % x for x in blob))
