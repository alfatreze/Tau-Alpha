# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Builders for the metadata a cue-capable library reads, written without any FLAC or MP3 tool: a FLAC CUESHEET block (type 5), a Vorbis comment block, an
ID3v2 tag with CHAP/CTOC chapters, and a stub FLAC (STREAMINFO only). One implementation for sim/test_cue.py and tools/make_cue_test_media.py (docs/specs/features/library/CUE_POCKET_TEST_PLAN.md).
Nothing here touches the card or the network."""
import struct

RATE = 44100


def flac_cuesheet_block(tracks, lead_out, cd=True, rate=RATE):
    """tracks: [(offset samples, number, audio?, [(index offset, index number)])] -> the CUESHEET metadata block body. `lead_out`: the lead-out offset (the file's length)."""
    b = bytearray(128) + struct.pack(">Q", 2 * rate) + bytes([0x80 if cd else 0]) + bytes(258) + bytes([len(tracks) + 1])
    for off, num, audio, idx in list(tracks) + [(lead_out, 170 if cd else 255, True, [])]:
        b += struct.pack(">QB", off, num) + b"GBAAA9900001" + bytes([0 if audio else 0x80]) + bytes(13) + bytes([len(idx)])
        for io, inum in idx:
            b += struct.pack(">QB", io, inum) + bytes(3)
    return bytes(b)


def vorbis_comment_block(comments, vendor=b"tau"):
    vc = struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments))
    for kv in comments:
        kb = kv.encode("utf-8")
        vc += struct.pack("<I", len(kb)) + kb
    return vc


def streaminfo(total, rate=RATE, channels=2, bits=16, block=4096):
    return (struct.pack(">HH", block, block) + b"\x00" * 6 + bytes([(rate >> 12) & 255, (rate >> 4) & 255, ((rate & 15) << 4) | ((channels - 1) << 1) | (((bits - 1) >> 4) & 1),
            (((bits - 1) & 15) << 4) | ((total >> 32) & 15)]) + struct.pack(">I", total & 0xFFFFFFFF) + b"\x00" * 16)


def flac_blocks(blocks):
    """[(type, body)] -> the 'fLaC' marker and the metadata blocks, the last one flagged."""
    out = b"fLaC"
    for i, (typ, body) in enumerate(blocks):
        out += bytes([(0x80 if i == len(blocks) - 1 else 0) | typ]) + len(body).to_bytes(3, "big") + body
    return out


def flac_stub(total, comments=(), cuesheet=None, rate=RATE):
    """a FLAC with the metadata only (no audio frames): enough for the library builder, which reads STREAMINFO and the comment and cuesheet blocks."""
    blocks = [(0, streaminfo(total, rate)), (4, vorbis_comment_block(list(comments)))] + ([(5, cuesheet)] if cuesheet else [])
    return flac_blocks(blocks) + b"\x00" * 64


def flac_rewrite(data, comments=None, cuesheet=None):
    """A real FLAC file (bytes) with its VORBIS_COMMENT block (type 4) replaced by `comments` (a list of KEY=value; None keeps the file's) and a CUESHEET block (type 5) added or
    replaced (None keeps the file's). Every other block (STREAMINFO, SEEKTABLE, PADDING, PICTURE) and the audio frames are kept byte for byte."""
    if data[:4] != b"fLaC":
        raise ValueError("not a FLAC file")
    pos, blocks = 4, []
    while True:
        h = data[pos:pos + 4]
        last, typ, ln = h[0] >> 7, h[0] & 0x7F, int.from_bytes(h[1:4], "big")
        blocks.append((typ, data[pos + 4:pos + 4 + ln]))
        pos += 4 + ln
        if last:
            break
    kept = [(t, b) for t, b in blocks if not (t == 4 and comments is not None) and not (t == 5 and cuesheet is not None)]
    if comments is not None:
        kept.insert(1, (4, vorbis_comment_block(comments)))
    if cuesheet is not None:
        kept.append((5, cuesheet))
    return flac_blocks(kept) + data[pos:]


def _syncsafe(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def id3v2_chapters(chaps, tocs=(), ver=3, sub="TIT2", apic=3000, tail=b"\xff\xfb\x90\x64" + b"\x00" * 413, extra=b""):
    """An ID3v2.3 or 2.4 tag with CHAP frames (id, start ms, end ms, title or None) and CTOC frames (id, flags, [child ids]), an APIC of `apic` bytes (0 = none), then `tail`
    (an MP3 frame by default; pass b"" to prepend the tag to a real MP3). `extra`: more frames, already encoded."""
    def fr(fid, body):
        if ver == 4:
            return fid.encode() + _syncsafe(len(body)) + b"\x00\x00" + body
        return fid.encode() + struct.pack(">I", len(body)) + b"\x00\x00" + body
    body = b""
    for eid, s, e, title in chaps:
        sub_b = fr(sub, b"\x03" + title.encode("utf-8")) if title is not None else b""
        body += fr("CHAP", eid.encode() + b"\x00" + struct.pack(">IIII", s, e, 0xFFFFFFFF, 0xFFFFFFFF) + sub_b)
    for eid, flags, kids in tocs:
        body += fr("CTOC", eid.encode() + b"\x00" + bytes([flags, len(kids)]) + b"".join(k.encode() + b"\x00" for k in kids))
    if apic:
        body += fr("APIC", b"\x00image/jpeg\x00\x03\x00" + b"\xAA" * apic)
    body += extra
    return b"ID3" + bytes([ver, 0, 0]) + _syncsafe(len(body)) + body + tail
