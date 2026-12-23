// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/trackkey_core.h -- the TRACK KEY: a 32-bit name for a track that survives a rebuild of the library index (docs/specs/reference/TRACK_KEY.md, format 1).
 * CRC-32 (IEEE) of: the album folder, '/', the file name (no '/' when the folder is empty), exactly the bytes the index holds (code page 437, under the library root) with A-Z
 * lowered; for a cue track also 0x00 and its start sample, u32 little-endian. A result of 0 is stored as 1 (0 means "no key"). Pure, host-tested (sim/test_p2_trackkey.py)
 * against tools/track_key.py, which computes the same key on a computer. */
#ifndef TRACKKEY_CORE_H
#define TRACKKEY_CORE_H
#include <stdint.h>
#include "library_core.h"
static inline uint32_t tk_byte(uint32_t c, uint8_t b) { return bytes_crc32_update_nib(c, &b, 1u); }
static uint32_t tk_str(uint32_t c, const lib_t *l, uint32_t so, uint32_t *n)        /* one string of the pool, with A-Z lowered; *n = its length */
{
    const volatile uint8_t *p = l->img + l->off[LIB_S_STRINGS];
    const uint32_t sl = l->len[LIB_S_STRINGS];
    uint32_t i = 0;
    for (; so < sl && so + i < sl && p[so + i]; i++) {
        uint8_t b = p[so + i];
        if (b >= 'A' && b <= 'Z') b = (uint8_t)(b + 32u);
        c = tk_byte(c, b);
    }
    *n = i;
    return c;
}
/* The key of track `id`; 0 when there is no such track. */
static uint32_t tk_key(const lib_t *l, uint32_t id)
{
    if (id >= l->n_tracks) return 0;
    lib_track_t t; lib_album_t a; lib_cue_t cue;
    lib_track(l, id, &t); lib_album(l, t.album, &a);
    uint32_t n, c = tk_str(BYTES_CRC_INIT, l, a.dir, &n);
    if (n) c = tk_byte(c, '/');
    c = tk_str(c, l, t.file, &n);
    if (lib_cue(l, id, &cue)) {
        c = tk_byte(c, 0);
        for (uint32_t k = 0; k < 32u; k += 8u) c = tk_byte(c, (uint8_t)(cue.start >> k));
    }
    c = BYTES_CRC_DONE(c);
    return c ? c : 1u;
}
#endif
