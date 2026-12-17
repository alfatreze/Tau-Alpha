#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Where a seek into an MP3 lands, decided on the PC (option A of docs/specs/features/library/MP3_SEEK_LANDING_MEASUREMENT.md, decision D-C21.3).

The firmware plans a seek from the length of the file and the first frame's bitrate (an Info frame, a Xing TOC, or neither). That is exact for a constant bitrate file
and wrong for a variable one (measured: up to 2 s on a 3 to 6 minute Xing file, tens of percent with no tag). The builder therefore offers cue tracks and chapter marks
only on a file that passes `landing_ok`, and keeps every other file plain with a warning, so the failure is "no marks", never a wrong boundary.

Pure host code, standard library only. The walk is a copy of the ground truth in tools/measure_mp3_seek.py (which needs numpy and lame), without those."""

_BR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
       2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _hdr(b, i):
    """-> (frame bytes, kbps, rate) of an MPEG Layer III frame header at `i`, else None"""
    if i + 4 > len(b) or b[i] != 0xFF or (b[i + 1] & 0xE0) != 0xE0:
        return None
    v, lay = (b[i + 1] >> 3) & 3, (b[i + 1] >> 1) & 3
    if v == 1 or lay != 1:
        return None
    bri, sri, pad = (b[i + 2] >> 4) & 15, (b[i + 2] >> 2) & 3, (b[i + 2] >> 1) & 1
    if bri in (0, 15) or sri == 3:
        return None
    fam = 1 if v == 3 else 2
    kbps, rate = _BR[fam][bri], _SR[v][sri]
    return (144 if fam == 1 else 72) * kbps * 1000 // rate + pad, kbps, rate


def _is_info_frame(b, i, mono, ver):
    side = (17 if mono else 32) if ver == 3 else (9 if mono else 17)
    return b[i + 4 + side:i + 8 + side] in (b"Xing", b"Info")


def frames(data):
    """-> (kbps per frame, rate, the first frame is an Info/Xing tag frame). Only frames that are followed by another valid frame of the same rate count (as the
    ground truth does), so junk and a trailing ID3v1/APE tag are skipped."""
    i = 0
    if data[:3] == b"ID3" and len(data) >= 10:
        i = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]) + (10 if data[5] & 0x10 else 0)
    end = len(data) - 128 if data[-128:-125] == b"TAG" else len(data)
    kb, rate, tag = [], 0, False
    while i + 4 <= end:
        h = _hdr(data, i)
        nxt = _hdr(data, i + h[0]) if h and i + h[0] + 4 <= len(data) else None
        if h and ((nxt is not None and nxt[2] == h[2]) or i + h[0] >= end):
            if not kb:
                rate = h[2]
                tag = _is_info_frame(data, i, (data[i + 3] >> 6) == 3, (data[i + 1] >> 3) & 3)
            kb.append(h[1])
            i += h[0]
        else:
            i += 1
    return kb, rate, tag


def landing_ok(path):
    """-> (ok, reason). ok when every audio frame has the same bitrate (a true CBR file: the firmware's estimate then lands exactly, measured 0 frames at every target, with an
    Info frame or with no tag). The Info/Xing tag frame itself is not an audio frame. A variable or free-format bitrate, an unreadable file or one with no frame is refused."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return False, f"unreadable ({e})"
    kb, rate, tag = frames(data)
    audio = kb[1:] if tag else kb
    if not audio:
        return False, "no MP3 frame found"
    rates = sorted(set(audio))
    if len(rates) == 1:
        return True, f"constant {rates[0]} kb/s"
    lo, hi = rates[0], rates[-1]
    return False, f"variable bitrate ({lo} to {hi} kb/s over {len(audio)} frames): a seek into it would land off"
