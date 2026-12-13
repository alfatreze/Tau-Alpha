#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Reference FLAC decoder in plain Python, written from RFC 9639 (clean-room rewrite; shares no code with the firmware decoders).

Importable API (used by tools/lab/cymo_ab_listen.py and tools/flac_verify.py):
  Bits(data)                bit reader over a bytes object: .bits(n) unsigned, .sbits(n) signed, .unary() zero-run
                            length, .align(), .pos (bit index), .nbits; raises EOFError past the end.
  open_stream(b)            consume the 'fLaC' marker and all metadata blocks (a leading ID3v2 tag is skipped);
                            returns dict {minb, maxb, minf, maxf, rate, ch, bps, total, md5 (16 bytes)} from STREAMINFO
                            and leaves b at the first frame.
  frame_header(b, cap)      parse one frame header; returns (blocksize, m) where m is the raw 4-bit channel assignment
                            (0-7 independent, 8 left/side, 9 side/right, 10 mid/side). Raises EOFError at the end of the
                            data and ValueError on a bad header or a blocksize above cap. Extra fields of the header
                            are left in b.hdr (dict: start, number, rate, bps, strategy, crc8_ok).
  subframe(b, blocksize, out, bps)   decode one subframe into out[0:blocksize] (a list of ints).
  decode_frame(b, si, ch0, ch1)      decode one whole frame (after frame_header's caller supplied buffers); returns
                                     (blocksize, left, right) lists, trimmed to blocksize (right is left for mono).
  crc8(data), crc16(data)            the FLAC checksums.
  decode_file(path)         returns (si, md5_hex_of_decoded_pcm, samples_decoded).

CLI:  python3 tools/flac_ref.py FILE.flac [FILE ...]
  Decodes every frame and compares the MD5 of the PCM (interleaved, signed little-endian, ceil(bps/8) bytes per sample)
  with the one in STREAMINFO. One line per file: "<path>: MD5 OK (<n> samples)" or "<path>: MD5 MISMATCH ..." or
  "<path>: no MD5 in STREAMINFO (decoded <n> samples, md5 <hex>)". Exit 0 when every file matches (or has no MD5), 1 otherwise.
"""
import hashlib
import sys

BLOCKSIZES = {1: 192, 2: 576, 3: 1152, 4: 2304, 5: 4608, 8: 256, 9: 512, 10: 1024, 11: 2048, 12: 4096, 13: 8192,
              14: 16384, 15: 32768}
RATES = {1: 88200, 2: 176400, 3: 192000, 4: 8000, 5: 16000, 6: 22050, 7: 24000, 8: 32000, 9: 44100, 10: 48000,
         11: 96000}
DEPTHS = {1: 8, 2: 12, 4: 16, 5: 20, 6: 24, 7: 32}


def _table8():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        t.append(c)
    return t


def _table16():
    t = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        t.append(c)
    return t


_T8, _T16 = _table8(), _table16()


def crc8(data):
    c = 0
    for x in data:
        c = _T8[c ^ x]
    return c


def crc16(data):
    c = 0
    for x in data:
        c = ((c << 8) & 0xFFFF) ^ _T16[(c >> 8) ^ x]
    return c


class Bits:
    def __init__(self, data):
        self.data = bytes(data)
        self.pos = 0
        self.nbits = len(self.data) * 8
        self.hdr = {}

    def bits(self, n):
        if n <= 0:
            return 0
        end = self.pos + n
        if end > self.nbits:
            raise EOFError("read past end of data")
        s, e = self.pos >> 3, (end + 7) >> 3
        v = int.from_bytes(self.data[s:e], "big") >> ((e << 3) - end)
        self.pos = end
        return v & ((1 << n) - 1)

    def sbits(self, n):
        v = self.bits(n)
        return v - (1 << n) if n and v >> (n - 1) else v

    def unary(self):
        """Count zero bits up to the next one bit (the one bit is consumed)."""
        n = 0
        d, pos, nb = self.data, self.pos, self.nbits
        while True:
            if pos >= nb:
                raise EOFError("read past end of data")
            byte = d[pos >> 3] & (0xFF >> (pos & 7))
            if byte:
                lead = 8 - byte.bit_length() - (pos & 7)
                n += lead
                pos += lead + 1
                break
            step = 8 - (pos & 7)
            n += step
            pos += step
        self.pos = pos
        return n

    def align(self):
        self.pos = (self.pos + 7) & ~7


def open_stream(b):
    if b.data[:3] == b"ID3" and len(b.data) >= 10:
        size = 0
        for x in b.data[6:10]:
            size = (size << 7) | (x & 0x7F)
        b.pos = (10 + size) * 8
    if b.bits(32) != 0x664C6143:
        raise ValueError("not a FLAC stream")
    si = None
    while True:
        h = b.bits(8)
        last, typ = h >> 7, h & 0x7F
        ln = b.bits(24)
        if typ == 0:
            if ln < 34:
                raise ValueError("short STREAMINFO")
            si = {"minb": b.bits(16), "maxb": b.bits(16), "minf": b.bits(24), "maxf": b.bits(24),
                  "rate": b.bits(20), "ch": b.bits(3) + 1, "bps": b.bits(5) + 1, "total": b.bits(36)}
            si["md5"] = bytes(b.bits(8) for _ in range(16))
            b.pos += (ln - 34) * 8
        else:
            if b.pos + ln * 8 > b.nbits:
                raise EOFError("metadata block past end")
            b.pos += ln * 8
        if last:
            break
    if si is None:
        raise ValueError("no STREAMINFO")
    return si


def _utf8_number(b):
    first = b.bits(8)
    if first < 0x80:
        return first
    n = 0
    while n < 7 and first & (0x80 >> n):
        n += 1
    if n < 2 or n > 7:
        raise ValueError("bad coded number")
    v = first & (0x7F >> n)
    for _ in range(n - 1):
        c = b.bits(8)
        if c >> 6 != 2:
            raise ValueError("bad coded number")
        v = (v << 6) | (c & 0x3F)
    return v


def frame_header(b, cap):
    b.align()
    start = b.pos >> 3
    if b.pos >= b.nbits:
        raise EOFError("end of stream")
    if b.bits(14) != 0x3FFE:
        raise ValueError("lost frame sync")
    if b.bits(1):
        raise ValueError("reserved bit set")
    strategy = b.bits(1)
    bscode, rcode, chcode = b.bits(4), b.bits(4), b.bits(4)
    scode = b.bits(3)
    if b.bits(1):
        raise ValueError("reserved bit set")
    number = _utf8_number(b)
    if bscode == 6:
        blocksize = b.bits(8) + 1
    elif bscode == 7:
        blocksize = b.bits(16) + 1
    elif bscode in BLOCKSIZES:
        blocksize = BLOCKSIZES[bscode]
    else:
        raise ValueError("reserved block size code")
    if rcode == 12:
        rate = b.bits(8) * 1000
    elif rcode == 13:
        rate = b.bits(16)
    elif rcode == 14:
        rate = b.bits(16) * 10
    elif rcode == 15:
        raise ValueError("invalid sample rate code")
    else:
        rate = RATES.get(rcode, 0)          # 0: take it from STREAMINFO
    if chcode > 10:
        raise ValueError("reserved channel assignment")
    if scode in (0, 3):
        bps = 0 if scode == 0 else None
        if bps is None:
            raise ValueError("reserved sample size code")
    else:
        bps = DEPTHS[scode]
    hdr_end = b.pos >> 3
    crc_ok = b.bits(8) == crc8(b.data[start:hdr_end])
    if blocksize > cap:
        raise ValueError("block larger than STREAMINFO maximum")
    b.hdr = {"start": start, "number": number, "rate": rate, "bps": bps, "strategy": strategy, "crc8_ok": crc_ok}
    return blocksize, chcode


def _residual(b, out, bs, order):
    method = b.bits(2)
    if method > 1:
        raise ValueError("reserved residual coding method")
    pbits, esc = (4, 15) if method == 0 else (5, 31)
    po = b.bits(4)
    parts = 1 << po
    if bs % parts or (bs >> po) < order:
        raise ValueError("bad partition order")
    per = bs >> po
    i = order
    for p in range(parts):
        n = per - (order if p == 0 else 0)
        k = b.bits(pbits)
        if k == esc:
            raw = b.bits(5)
            for _ in range(n):
                out[i] = b.sbits(raw)
                i += 1
        else:
            for _ in range(n):
                q = b.unary()
                v = (q << k) | b.bits(k)
                out[i] = (v >> 1) ^ -(v & 1)
                i += 1


def subframe(b, blocksize, out, bps):
    if b.bits(1):
        raise ValueError("subframe pad bit set")
    typ = b.bits(6)
    wasted = 0
    if b.bits(1):
        wasted = b.unary() + 1
    bps -= wasted
    if bps <= 0:
        raise ValueError("wasted bits exceed sample size")
    if typ == 0:
        v = b.sbits(bps)
        for i in range(blocksize):
            out[i] = v
    elif typ == 1:
        for i in range(blocksize):
            out[i] = b.sbits(bps)
    elif 8 <= typ <= 12:
        order = typ - 8
        for i in range(order):
            out[i] = b.sbits(bps)
        _residual(b, out, blocksize, order)
        for i in range(order, blocksize):
            r = out[i]
            if order == 0:
                p = 0
            elif order == 1:
                p = out[i - 1]
            elif order == 2:
                p = 2 * out[i - 1] - out[i - 2]
            elif order == 3:
                p = 3 * out[i - 1] - 3 * out[i - 2] + out[i - 3]
            else:
                p = 4 * out[i - 1] - 6 * out[i - 2] + 4 * out[i - 3] - out[i - 4]
            out[i] = r + p
    elif typ >= 32:
        order = typ - 31
        for i in range(order):
            out[i] = b.sbits(bps)
        prec = b.bits(4) + 1
        if prec == 16:
            raise ValueError("reserved coefficient precision")
        shift = b.sbits(5)
        if shift < 0:
            raise ValueError("negative LPC shift")
        coefs = [b.sbits(prec) for _ in range(order)]
        _residual(b, out, blocksize, order)
        for i in range(order, blocksize):
            acc = 0
            for j in range(order):
                acc += coefs[j] * out[i - 1 - j]
            out[i] += acc >> shift
    else:
        raise ValueError("reserved subframe type")
    if wasted:
        for i in range(blocksize):
            out[i] <<= wasted


def decode_frame(b, si, ch0, ch1):
    """Decode the frame at b's position. ch0/ch1 are scratch lists of at least si['maxb'] entries."""
    blocksize, m = frame_header(b, si["maxb"])
    bps = b.hdr["bps"] or si["bps"]
    if m < 8:
        nch = m + 1
        if nch != si["ch"] or nch > 2:
            raise ValueError("unsupported channel count")
    elif si["ch"] != 2:
        raise ValueError("stereo mode in a non-stereo stream")
    else:
        nch = 2
    subframe(b, blocksize, ch0, bps + (1 if m == 9 else 0))
    if nch == 2:
        subframe(b, blocksize, ch1, bps + (1 if m in (8, 10) else 0))
    b.align()
    b.bits(16)
    if nch == 1:
        left = ch0[:blocksize]
        return blocksize, left, left
    a, s = ch0[:blocksize], ch1[:blocksize]
    if m == 8:
        return blocksize, a, [x - y for x, y in zip(a, s)]
    if m == 9:
        return blocksize, [y + x for x, y in zip(a, s)], s
    if m == 10:
        left, right = [], []
        for x, y in zip(a, s):
            mid = (x << 1) | (y & 1)
            left.append((mid + y) >> 1)
            right.append((mid - y) >> 1)
        return blocksize, left, right
    return blocksize, a, s


def pcm_bytes(left, right, nch, bps):
    nb = (bps + 7) // 8
    out = bytearray()
    for i in range(len(left)):
        out += (left[i] & ((1 << (8 * nb)) - 1)).to_bytes(nb, "little")
        if nch == 2:
            out += (right[i] & ((1 << (8 * nb)) - 1)).to_bytes(nb, "little")
    return bytes(out)


def decode_file(path):
    with open(path, "rb") as f:
        data = f.read()
    b = Bits(data)
    si = open_stream(b)
    cap = si["maxb"]
    ch0, ch1 = [0] * cap, [0] * cap
    md5 = hashlib.md5()
    n = 0
    while True:
        try:
            bs, left, right = decode_frame(b, si, ch0, ch1)
        except EOFError:
            break
        md5.update(pcm_bytes(left, right, si["ch"], si["bps"]))
        n += bs
    return si, md5.hexdigest(), n


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    bad = 0
    for path in argv:
        try:
            si, digest, n = decode_file(path)
        except (OSError, ValueError, EOFError) as e:
            print(f"{path}: decode error: {e}")
            bad += 1
            continue
        want = si["md5"].hex()
        if want == "0" * 32:
            print(f"{path}: no MD5 in STREAMINFO (decoded {n} samples, md5 {digest})")
        elif want == digest:
            print(f"{path}: MD5 OK ({n} samples)")
        else:
            print(f"{path}: MD5 MISMATCH (stream {want}, decoded {digest}, {n} samples)")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
