// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Reader of a language file (tools/gen_strings.py). Pure and host-testable: sim/test_p2_lang.py. A string with no translation is shown in English. */
#ifndef TAU_LANG_CORE_H
#define TAU_LANG_CORE_H
#include <stdint.h>
#include "glyphpack_core.h"

#define LG_HEAD 16u

typedef struct { const uint8_t *p; uint32_t n, pack, pack_len; } lg_t;

/* 1 and *g filled for a well-formed file; 0 and an empty table (everything in English) for anything else. */
static inline uint32_t lg_open(lg_t *g, const uint8_t *p, uint32_t len)
{
    g->p = p; g->n = 0; g->pack = 0; g->pack_len = 0;
    if (len < LG_HEAD || gp_le32(p) != 0x474E4C54u || p[4] != 1u || p[5] != 0u) return 0;      /* "TLNG", version 1 */
    const uint32_t n = (uint32_t)p[6] | (uint32_t)p[7] << 8, pack = gp_le32(p + 12), strings = LG_HEAD + 8u * n;
    if (pack < strings || pack > len || (n && (pack == strings || p[pack - 1u]))) return 0;     /* the strings end with a NUL before the pack */
    if (gp_crc(p + LG_HEAD, len - LG_HEAD) != gp_le32(p + 8)) return 0;
    for (uint32_t i = 0; i < n; i++) { const uint32_t at = gp_le32(p + LG_HEAD + 8u * i + 4u); if (at < strings || at >= pack) return 0; }
    g->n = n; g->pack = pack; g->pack_len = len - pack;
    return 1;
}

/* the whole file's length from its 16-byte header and the glyph pack's 16-byte header (at lg_pack_at); 0 = not a language file */
static inline uint32_t lg_pack_at(const uint8_t *head) { return gp_le32(head) == 0x474E4C54u ? gp_le32(head + 12) : 0u; }
static inline uint32_t lg_length(uint32_t pack_at, const uint8_t *pack_head)
{
    const uint32_t n = gp_le32(pack_head + 8), bpp = pack_head[6];
    return gp_le32(pack_head) == 0x504C4754u && bpp <= 4u && n <= 0x8000u ? pack_at + 16u + n * (8u + 32u * bpp) : 0u;
}
static inline const char *lg_tr(const lg_t *g, const char *en)
{
    uint32_t h = 0x811C9DC5u;
    for (const char *s = en; *s; s++) h = (h ^ (uint8_t)*s) * 0x01000193u;
    uint32_t lo = 0, hi = g->n;
    while (lo < hi) {
        const uint32_t mid = (lo + hi) / 2u, k = gp_le32(g->p + LG_HEAD + 8u * mid);
        if (k == h) return (const char *)(g->p + gp_le32(g->p + LG_HEAD + 8u * mid + 4u));
        if (k < h) lo = mid + 1u; else hi = mid;
    }
    return en;
}
#endif
