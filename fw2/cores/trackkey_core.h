// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/trackkey_core.h -- the TRACK KEY: a 48-bit name for a track that survives a rebuild of the library index (docs/specs/reference/TRACK_KEY.md, format 1).
 * FNV-1a 64 of: the album folder, '/', the file name (no '/' when the folder is empty), exactly the bytes the index holds (code page 437, under the library root) with A-Z
 * lowered, for a cue track also 0x00 and its start sample, u32 little-endian; folded to 48 bits. A result of 0 is stored as 1 (0 means "no key"). tk_resolve turns keys
 * back into track ids and never picks between two tracks. Pure, host-tested (sim/test_p2_trackkey.py) against tools/track_key.py, the same key on a computer. */
#ifndef TRACKKEY_CORE_H
#define TRACKKEY_CORE_H
#include <stdint.h>
#include "library_core.h"
#ifndef TK_MASK
#define TK_MASK 0xFFFFFFFFFFFFull      /* (a test narrows it to force two tracks onto one key) */
#endif
#define TK_BYTES 6u                    /* a stored key: little-endian */
#define TK_MISSING 0xFFFFu             /* no track has the key */
#define TK_AMBIGUOUS 0xFFFEu           /* more than one has it: the player does not guess */
#ifndef TK_FN
#define TK_FN static __attribute__((unused))
#endif
static inline uint64_t tk_byte(uint64_t h, uint8_t b) { return (h ^ b) * 0x100000001B3ull; }
TK_FN uint64_t tk_str(uint64_t h, const lib_t *l, uint32_t so, uint32_t *n)        /* one string of the pool, with A-Z lowered; *n = its length */
{
    const volatile uint8_t *p = l->img + l->off[LIB_S_STRINGS];
    const uint32_t sl = l->len[LIB_S_STRINGS];
    uint32_t i = 0;
    for (; so < sl && so + i < sl && p[so + i]; i++) {
        uint8_t b = p[so + i];
        if (b >= 'A' && b <= 'Z') b = (uint8_t)(b + 32u);
        h = tk_byte(h, b);
    }
    *n = i;
    return h;
}
/* The key of track `id`; 0 when there is no such track. */
TK_FN uint64_t tk_key(const lib_t *l, uint32_t id)
{
    if (id >= l->n_tracks) return 0;
    lib_track_t t; lib_album_t a; lib_cue_t cue;
    lib_track(l, id, &t); lib_album(l, t.album, &a);
    uint32_t n;
    uint64_t h = tk_str(0xCBF29CE484222325ull, l, a.dir, &n);
    if (n) h = tk_byte(h, '/');
    h = tk_str(h, l, t.file, &n);
    if (lib_cue(l, id, &cue)) {
        h = tk_byte(h, 0);
        for (uint32_t k = 0; k < 32u; k += 8u) h = tk_byte(h, (uint8_t)(cue.start >> k));
    }
    h = (h ^ (h >> 48)) & TK_MASK;
    return h ? h : 1u;
}
/* ids[i] = the track whose key is want[i], TK_MISSING or TK_AMBIGUOUS. One pass over the library: n_tracks keys and n_tracks x n compares. */
TK_FN void tk_resolve(const lib_t *l, const uint64_t *want, uint32_t n, uint16_t *ids)
{
    for (uint32_t i = 0; i < n; i++) ids[i] = TK_MISSING;
    for (uint32_t t = 0; t < l->n_tracks; t++) {
        const uint64_t k = tk_key(l, t);
        for (uint32_t i = 0; i < n; i++)
            if (want[i] == k) ids[i] = (uint16_t)(ids[i] == TK_MISSING ? t : TK_AMBIGUOUS);
    }
}
#endif
