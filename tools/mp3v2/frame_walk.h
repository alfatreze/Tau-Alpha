// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-18 test drivers (own code, Tau Alpha): a minimal frame walker shared by the host harness (decode_harness.c) and the rv32 counter (decode_rv32.c).
 * It stands in for the firmware frame driver (fw2/cores/mp3_frames_core.h, WP-19) only as far as the decoder tests need: the container is stripped as the float
 * oracle does (tools/mp3_v2/oracle.c: ID3v2 by its size, a trailing ID3v1 and APEv2), a frame is accepted when its header parses and the next header (or the end
 * of the data) follows where it ends (the driver's two-header confirmation, mp3d_confirm, without the 400-byte end rule), otherwise the search moves one byte; the
 * FIRST accepted frame is a tag frame when it holds "Xing"/"Info" after its side information or "VBRI" 36 bytes in (mp3d_parse_info + M-708). Header only. */
#ifndef MERA_FRAME_WALK_H
#define MERA_FRAME_WALK_H
#include <stdint.h>
#include "mp3v2_api.h"

static inline uint32_t fw_le32(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

/* the audio part [*a, *b) of a file */
static inline void fw_container(const uint8_t *d, uint32_t n, uint32_t *a, uint32_t *b)
{
    uint32_t p = 0, left = n;
    if (left >= 10 && d[0] == 'I' && d[1] == 'D' && d[2] == '3') {
        uint32_t sz = 10u + (((uint32_t)d[6] << 21) | ((uint32_t)d[7] << 14) | ((uint32_t)d[8] << 7) | d[9]) + ((d[5] & 0x10) ? 10u : 0u);
        if (sz > left) sz = left;
        p = sz; left -= sz;
    }
    if (left >= 128 && d[p + left - 128] == 'T' && d[p + left - 127] == 'A' && d[p + left - 126] == 'G') left -= 128;
    if (left >= 32) {
        const uint8_t *f = d + p + left - 32;
        if (f[0] == 'A' && f[1] == 'P' && f[2] == 'E' && f[3] == 'T' && f[4] == 'A' && f[5] == 'G' && f[6] == 'E' && f[7] == 'X') {
            uint32_t cut = fw_le32(f + 12) + ((fw_le32(f + 20) & 0x80000000u) ? 32u : 0u);
            left = cut <= left ? left - cut : 0;
        }
    }
    *a = p; *b = p + left;
}

/* the next accepted frame at or after *p (< b): returns its length and moves *p to it, or 0 at the end; *skipped counts the bytes passed by the search */
static inline uint32_t fw_next(const uint8_t *d, uint32_t *p, uint32_t b, uint32_t *skipped)
{
    mp3v2_hdr_t h, h2;
    for (; *p + 4u <= b; (*p)++, (*skipped)++) {
        if (mp3v2_hdr_parse(d + *p, &h) != MP3V2_ST_OK || *p + h.frame_bytes > b) continue;
        if (*p + h.frame_bytes == b) return h.frame_bytes;
        if (*p + h.frame_bytes + 4u <= b && mp3v2_hdr_parse(d + *p + h.frame_bytes, &h2) == MP3V2_ST_OK && mp3v2_hdr_same_stream(d + *p, d + *p + h.frame_bytes))
            return h.frame_bytes;
        if (*p + h.frame_bytes + 4u > b) return h.frame_bytes;     /* fewer than 4 bytes follow: the end of the data */
    }
    return 0;
}

static inline int fw_is_tag(const uint8_t *f, uint32_t len)
{
    mp3v2_hdr_t h;
    if (mp3v2_hdr_parse(f, &h) != MP3V2_ST_OK) return 0;
    uint32_t o = MP3V2_HDR_BYTES + (h.crc ? 2u : 0u) + h.side_bytes;
    if (o + 4u <= len && ((f[o] == 'X' && f[o + 1] == 'i' && f[o + 2] == 'n' && f[o + 3] == 'g') || (f[o] == 'I' && f[o + 1] == 'n' && f[o + 2] == 'f' && f[o + 3] == 'o'))) return 1;
    if (40u <= len && f[36] == 'V' && f[37] == 'B' && f[38] == 'R' && f[39] == 'I') return 1;
    return 0;
}
#endif
