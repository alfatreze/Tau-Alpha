#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Generate small FLAC test files (clean-room rewrite, RFC 9639). One frame per block, every subframe VERBATIM, so the
files exercise the container, the frame header, the channel modes and the sample-depth handling, not Rice or LPC.

CLI:  python3 tools/flac_make_test.py OUTDIR
  Creates OUTDIR if needed and writes six playable files (about 4 s each; the name starts t1..t6 so a sorted listing
  gives this order):
    t1_stereo_16_44100_blk4096.flac   16-bit stereo, 44.1 kHz, 4096-sample blocks, independent channels
    t2_midside_16_44100_blk4096.flac  16-bit stereo, mid/side coded
    t3_mono_16_44100_blk4096.flac     16-bit mono
    t4_stereo_8_44100_blk4096.flac    8-bit stereo
    t5_stereo_20_44100_blk4096.flac   20-bit stereo
    t6_stereo_24_44100_blk1152.flac   24-bit stereo, 1152-sample blocks
  Prints one line per file written. Exit 0. All files carry the correct STREAMINFO MD5, so tools/flac_verify.py reports
  them BIT-EXACT.

Importable API (used by tools/lab/cymo_loopback.py and tools/lab/cymo_script_files.py):
  BitWriter()          .write(value, nbits), .align(), .nbits, .bytes() (pads to a byte with zeros)
  make_frame(index, samples, bps, rate, block, chcode)
                       one complete frame (header, CRC-8, verbatim subframes, CRC-16). samples is a list of (left,
                       right) tuples for stereo codes, or of ints (or 1-tuples) for mono. chcode is the FLAC channel
                       assignment: 0 mono, 1 stereo independent, 8 left/side, 9 side/right, 10 mid/side. len(samples)
                       must be block, except for the last frame of a stream where block is the actual length.
  pcm_md5(samples, bps, nch)   16-byte MD5 of the interleaved little-endian signed PCM (ceil(bps/8) bytes a sample)
  streaminfo(block, rate, nch, bps, total, md5)  the 34-byte STREAMINFO body
  write_flac(path, samples, rate, bps, nch, block, chcode)   whole file: fLaC + STREAMINFO + frames
  crc8(data), crc16(data)
"""
import hashlib
import math
import os
import sys

_BLOCK_CODES = {192: 1, 576: 2, 1152: 3, 2304: 4, 4608: 5, 256: 8, 512: 9, 1024: 10, 2048: 11, 4096: 12, 8192: 13,
                16384: 14, 32768: 15}
_RATE_CODES = {88200: 1, 176400: 2, 192000: 3, 8000: 4, 16000: 5, 22050: 6, 24000: 7, 32000: 8, 44100: 9, 48000: 10,
               96000: 11}
_DEPTH_CODES = {8: 1, 12: 2, 16: 4, 20: 5, 24: 6}


def crc8(data):
    c = 0
    for x in data:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def crc16(data):
    c = 0
    for x in data:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


class BitWriter:
    def __init__(self):
        self.acc = 0
        self.nbits = 0

    def write(self, value, nbits):
        if nbits:
            self.acc = (self.acc << nbits) | (value & ((1 << nbits) - 1))
            self.nbits += nbits

    def align(self):
        pad = -self.nbits % 8
        self.write(0, pad)

    def bytes(self):
        self.align()
        return self.acc.to_bytes(self.nbits // 8, "big")


def _coded_number(v):
    if v < 0x80:
        return bytes([v])
    for n in range(2, 8):
        if v < (1 << (5 * n + 1)):
            out = []
            for _ in range(n - 1):
                out.append(0x80 | (v & 0x3F))
                v >>= 6
            lead = (0xFF << (8 - n)) & 0xFF
            return bytes([lead | v]) + bytes(reversed(out))
    raise ValueError("frame number too large")


def _channels(samples, nch):
    if nch == 1:
        return [[s[0] if isinstance(s, (tuple, list)) else s for s in samples]]
    return [[s[0] for s in samples], [s[1] for s in samples]]


def make_frame(index, samples, bps, rate, block, chcode):
    n = len(samples)
    nch = 1 if chcode == 0 else 2
    if chcode not in (0, 1, 8, 9, 10):
        raise ValueError("unsupported channel assignment")
    if bps not in _DEPTH_CODES:
        raise ValueError("unsupported bit depth")
    chans = _channels(samples, nch)
    widths = [bps] * nch
    if chcode == 8:
        chans = [chans[0], [a - b for a, b in zip(*chans)]]
        widths[1] = bps + 1
    elif chcode == 9:
        chans = [[a - b for a, b in zip(*chans)], chans[1]]
        widths[0] = bps + 1
    elif chcode == 10:
        chans = [[(a + b) >> 1 for a, b in zip(*chans)], [a - b for a, b in zip(*chans)]]
        widths[1] = bps + 1
    w = BitWriter()
    w.write(0x3FFE, 14)
    w.write(0, 1)
    w.write(0, 1)                                   # fixed-blocksize numbering
    if n in _BLOCK_CODES and n == block:
        bsc, bs_ext = _BLOCK_CODES[n], None
    elif n <= 256:
        bsc, bs_ext = 6, (n - 1, 8)
    else:
        bsc, bs_ext = 7, (n - 1, 16)
    if rate in _RATE_CODES:
        rc, r_ext = _RATE_CODES[rate], None
    elif rate % 1000 == 0 and rate // 1000 < 256:
        rc, r_ext = 12, (rate // 1000, 8)
    elif rate < 65536:
        rc, r_ext = 13, (rate, 16)
    else:
        rc, r_ext = 0, None
    w.write(bsc, 4)
    w.write(rc, 4)
    w.write(chcode, 4)
    w.write(_DEPTH_CODES[bps], 3)
    w.write(0, 1)
    for byte in _coded_number(index):
        w.write(byte, 8)
    if bs_ext:
        w.write(*bs_ext)
    if r_ext:
        w.write(*r_ext)
    head = w.bytes()
    w = BitWriter()
    for byte in head + bytes([crc8(head)]):
        w.write(byte, 8)
    for ch, width in zip(chans, widths):
        w.write(0, 1)
        w.write(1, 6)                               # type 000001: VERBATIM
        w.write(0, 1)                               # no wasted bits
        for v in ch:
            w.write(v, width)
    body = w.bytes()
    return body + crc16(body).to_bytes(2, "big")


def pcm_md5(samples, bps, nch):
    nb = (bps + 7) // 8
    mask = (1 << (8 * nb)) - 1
    h = hashlib.md5()
    for s in samples:
        vals = (s if isinstance(s, (tuple, list)) else (s,))[:nch]
        for v in vals:
            h.update((v & mask).to_bytes(nb, "little"))
    return h.digest()


def streaminfo(block, rate, nch, bps, total, md5):
    w = BitWriter()
    w.write(block, 16)
    w.write(block, 16)
    w.write(0, 24)
    w.write(0, 24)
    w.write(rate, 20)
    w.write(nch - 1, 3)
    w.write(bps - 1, 5)
    w.write(total, 36)
    for x in md5:
        w.write(x, 8)
    return w.bytes()


def write_flac(path, samples, rate, bps, nch, block, chcode):
    frames = b""
    for i, start in enumerate(range(0, len(samples), block)):
        part = samples[start:start + block]
        frames += make_frame(i, part, bps, rate, block, chcode)
    si = streaminfo(block, rate, nch, bps, len(samples), pcm_md5(samples, bps, nch))
    with open(path, "wb") as f:
        f.write(b"fLaC" + bytes([0x80]) + len(si).to_bytes(3, "big") + si + frames)


def _signal(n, rate, bps, nch, seed):
    amp = (1 << (bps - 1)) - 1
    out = []
    state = seed * 2654435761 & 0xFFFFFFFF
    for i in range(n):
        t = i / rate
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        noise = ((state >> 16) & 0xFFFF) / 65535.0 - 0.5
        left = 0.5 * math.sin(2 * math.pi * 440 * t) + 0.2 * math.sin(2 * math.pi * 1250 * t) + 0.01 * noise
        right = 0.5 * math.sin(2 * math.pi * 523.25 * t) + 0.2 * math.sin(2 * math.pi * 880 * t) - 0.01 * noise
        l, r = int(round(left * amp)), int(round(right * amp))
        out.append((l, r) if nch == 2 else l)
    return out


CASES = [
    ("t1_stereo_16_44100_blk4096", 16, 2, 4096, 1),
    ("t2_midside_16_44100_blk4096", 16, 2, 4096, 10),
    ("t3_mono_16_44100_blk4096", 16, 1, 4096, 0),
    ("t4_stereo_8_44100_blk4096", 8, 2, 4096, 1),
    ("t5_stereo_20_44100_blk4096", 20, 2, 4096, 1),
    ("t6_stereo_24_44100_blk1152", 24, 2, 1152, 1),
]


def main(argv):
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    outdir = argv[0]
    os.makedirs(outdir, exist_ok=True)
    rate = 44100
    for k, (name, bps, nch, block, chcode) in enumerate(CASES):
        samples = _signal(rate * 4, rate, bps, nch, k + 1)
        path = os.path.join(outdir, name + ".flac")
        write_flac(path, samples, rate, bps, nch, block, chcode)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
