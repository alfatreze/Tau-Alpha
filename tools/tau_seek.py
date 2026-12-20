#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 seek table for the library index (spec docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md section 18, option 3 of MP3_SEEK_LANDING_MEASUREMENT.md).

A variable-bitrate MP3 cannot be seeked exactly from its Xing table or its length (B-1382). The PC walks every frame once and writes a coarse table of REAL frames, one per
SEEK_STEP_S seconds: {file byte offset of the frame header, frame index in the firmware's count (the Info/Xing frame is index 0)}. The firmware restarts at the entry at or below its
target and steps over frame headers (no decoding) up to the target. The MP3 file is only read. Pure host code, standard library only."""
import struct

import mp3_landing

SEEK_STEP_S = 4                 # seconds between entries
SEEK_BUDGET = 1 << 20           # bytes the whole section may take; the step is doubled for every file until it fits
SEEK_MAX_STEP_S = 64
MAX_ENTRIES = 262144
MAGIC = 0x4B455354              # 'TSEK'


def walk(data):
    """-> (offsets of every audio frame, samples per frame, rate, is_info). The same walk as mp3_landing.frames (ID3v2 skipped, a false sync skipped), with the offsets kept.
    tag: b"Info" (a CBR file's LAME tag), b"Xing" (VBR), or b"" (no tag frame; the first frame is audio)."""
    i = 0
    if data[:3] == b"ID3" and len(data) >= 10:
        i = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]) + (10 if data[5] & 0x10 else 0)
    end = len(data) - 128 if data[-128:-125] == b"TAG" else len(data)
    offs, kb, rate, spf, tag = [], [], 0, 0, b""
    while i + 4 <= end:
        h = mp3_landing._hdr(data, i)
        nxt = mp3_landing._hdr(data, i + h[0]) if h and i + h[0] + 4 <= len(data) else None
        if h and ((nxt is not None and nxt[2] == h[2]) or i + h[0] >= end):
            if not offs:
                rate = h[2]
                spf = 1152 if (data[i + 1] >> 3) & 3 == 3 else 576
                mono, ver = (data[i + 3] >> 6) == 3, (data[i + 1] >> 3) & 3
                side = (17 if mono else 32) if ver == 3 else (9 if mono else 17)
                tag = bytes(data[i + 4 + side:i + 8 + side]) if bytes(data[i + 4 + side:i + 8 + side]) in (b"Xing", b"Info") else b""
            offs.append(i)
            kb.append(h[1])
            i += h[0]
        else:
            i += 1
    return offs, kb, spf, rate, tag


def analyse(data, step_s=SEEK_STEP_S):
    """-> (table, secs). table: [(byte_off, frame_idx)] at the finest step, or [] when the file needs none: constant bitrate (an Info tag, or no tag and every frame one rate: the firmware's
    estimate is exact; a Xing tag always gets a table, the firmware seeks it by its TOC), no frame found, or too short to have a second entry.
    secs: the exact length in whole seconds of a file with NO tag frame (the builder's own estimate assumes the first frame's bitrate for the whole file and is tens of percent off on a variable
    one, the scrub bar and the seek target use it), else 0 (a tag states the frame count)."""
    offs, kb, spf, rate, tag = walk(data)
    if not offs:
        return [], 0
    secs = int(len(offs) * spf / rate) if not tag and len(set(kb)) > 1 else 0
    if tag == b"Info" or (not tag and len(set(kb)) <= 1):
        return [], secs
    out, n = [], 0
    for k, o in enumerate(offs):
        if k * spf >= n * step_s * rate:
            out.append((o, k))
            n = (k * spf) // (step_s * rate) + 1
    return (out if len(out) > 1 else []), secs


def table_for(data, step_s=SEEK_STEP_S):
    """the table of `analyse` alone"""
    return analyse(data, step_s)[0]


def thin(entries, mult):
    """every `mult`-th entry: the table at a step `mult` times as coarse (the grid is fixed, so this is the same as walking with the larger step)"""
    return entries[::mult]


def budget_mult(counts, n_files, budget=SEEK_BUDGET):
    """the smallest power of two M (step x M) so that the section fits `budget` bytes, or 0 when even the maximum step does not fit. counts: entries per file at the finest step"""
    m = 1
    while SEEK_STEP_S * m <= SEEK_MAX_STEP_S:
        tot = sum(-(-c // m) for c in counts)
        if 16 + 8 * (n_files + tot) <= budget:
            return m
        m *= 2
    return 0


def section(dirs, entries):
    """dirs: [(track id, count, first entry index)] sorted by track id; entries: [(byte_off, frame_idx)] -> the section bytes (not aligned)"""
    out = bytearray(struct.pack("<IHHII", MAGIC, 1, 8, len(dirs), len(entries)))
    for t, n, f in dirs:
        out += struct.pack("<HHI", t, n, f)
    for b, fr in entries:
        out += struct.pack("<II", b, fr)
    return bytes(out)
