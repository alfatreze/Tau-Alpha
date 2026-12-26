// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/lyrics_core.h -- the lyrics file tau-lyrics.bin (docs/specs/reference/LYRICS_FILE.md, version 1): find a track's words by its key and tell which line a moment falls on.
 * PURE: the file is read through a callback, nothing is allocated. Host-tested (sim/test_p2_lyrics.py) against tools/tau_lyrics.py. */
#ifndef LYRICS_CORE_H
#define LYRICS_CORE_H
#include <stdint.h>
#ifndef LY_FN
#define LY_FN static __attribute__((unused))
#endif
#define LY_VERSION 1u
#define LY_HDR 16u
#define LY_ENT 16u
#define LY_MAX_ENTRIES 16384u
#define LY_MAX_BLOB 16384u
#define LY_MAX_LINES 400u
#define LY_TIMED 1u
typedef int (*ly_read_t)(void *ctx, uint32_t off, uint8_t *dst, uint32_t len);          /* 1 = read; len <= 16 for the header and the index */
typedef struct { uint32_t off, len, flags; } ly_ent_t;
static inline uint32_t ly_le32(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }
/* 1 = the file has words for `key` (e filled); 0 = none, or not a sound file */
LY_FN int ly_find(ly_read_t rd, void *ctx, uint64_t key, ly_ent_t *e)
{
    uint8_t b[LY_ENT];
    if (!key || !rd(ctx, 0, b, LY_HDR) || b[0] != 'T' || b[1] != 'L' || b[2] != 'Y' || b[3] != 'R' || b[4] != LY_VERSION) return 0;
    const uint32_t n = ly_le32(b + 8), size = ly_le32(b + 12);
    if (n > LY_MAX_ENTRIES || LY_HDR + LY_ENT * n > size) return 0;
    for (uint32_t lo = 0, hi = n; lo < hi; ) {
        const uint32_t mid = (lo + hi) / 2u;
        if (!rd(ctx, LY_HDR + LY_ENT * mid, b, LY_ENT)) return 0;
        const uint64_t k = (uint64_t)ly_le32(b) | ((uint64_t)((uint32_t)b[4] | ((uint32_t)b[5] << 8)) << 32);
        if (k < key) lo = mid + 1u;
        else if (k > key) hi = mid;
        else {
            e->flags = (uint32_t)b[6] | ((uint32_t)b[7] << 8); e->off = ly_le32(b + 8); e->len = ly_le32(b + 12);
            return e->len && e->len <= LY_MAX_BLOB && e->off >= LY_HDR + LY_ENT * n && e->off <= size && e->len <= size - e->off;
        }
    }
    return 0;
}
/* A track's words in memory: records of { u32 ms, u8 length, bytes }. Writes where each line starts; -> how many whole lines there are */
LY_FN uint32_t ly_lines(const uint8_t *p, uint32_t len, uint16_t *at, uint32_t cap)
{
    uint32_t n = 0;
    for (uint32_t o = 0; o + 5u <= len && n < cap; n++) {
        if (p[o + 4u] > len - o - 5u) break;
        at[n] = (uint16_t)o; o += 5u + p[o + 4u];
    }
    return n;
}
static inline uint32_t ly_ms(const uint8_t *p, const uint16_t *at, uint32_t i) { return ly_le32(p + at[i]); }
/* the line's words (not NUL-terminated) copied to out, -> the length */
LY_FN uint32_t ly_text(const uint8_t *p, const uint16_t *at, uint32_t i, char *out, uint32_t cap)
{
    const uint8_t *r = p + at[i];
    uint32_t n = r[4];
    if (n + 1u > cap) n = cap - 1u;
    for (uint32_t k = 0; k < n; k++) out[k] = (char)r[5u + k];
    out[n] = 0;
    return n;
}
/* timed: the last line that has started at `ms`, -1 before the first */
LY_FN int32_t ly_at(const uint8_t *p, const uint16_t *at, uint32_t n, uint32_t ms)
{
    uint32_t lo = 0, hi = n;
    while (lo < hi) { const uint32_t mid = (lo + hi) / 2u; if (ly_ms(p, at, mid) <= ms) lo = mid + 1u; else hi = mid; }
    return (int32_t)lo - 1;
}
/* ---- wrapping for the screen ---- */
typedef uint32_t (*ly_width_t)(const char *s);
/* Cuts s into screen rows no wider than maxw (at a space where there is one) and writes row `want`; -> how many rows s takes (an empty line takes one) */
LY_FN uint32_t ly_part(const char *s, ly_width_t width, uint32_t maxw, int32_t want, char *out, uint32_t cap)
{
    uint32_t parts = 0;
    do {
        char t[128]; uint32_t n = 0, space = 0, take;
        while (s[n] && n + 1u < sizeof t) {
            t[n] = s[n]; t[n + 1u] = 0;
            if (n && width(t) > maxw) break;
            if (s[n] == ' ') space = n;
            n++;
        }
        take = s[n] ? (s[n] == ' ' || !space ? n : space) : n;
        if (!take && s[0]) take = 1u;
        if ((int32_t)parts == want) { uint32_t i = 0; for (; i < take && i + 1u < cap; i++) out[i] = s[i]; out[i] = 0; }
        parts++; s += take; while (*s == ' ') s++;
    } while (*s);
    return parts;
}
/* Screen row `row`, counted from the first row of line `base`: its words in out; -> the line it belongs to, -1 past either end */
LY_FN int32_t ly_row(const uint8_t *p, const uint16_t *at, uint32_t n, int32_t base, int32_t row, ly_width_t width, uint32_t maxw, char *out, uint32_t cap)
{
    char s[128]; out[0] = 0;
    for (int32_t i = base; row >= 0 && i < (int32_t)n; i++) {
        (void)ly_text(p, at, (uint32_t)i, s, sizeof s);
        const int32_t k = (int32_t)ly_part(s, width, maxw, row, out, cap);
        if (row < k) return i;
        row -= k;
    }
    for (int32_t i = base - 1; row < 0 && i >= 0; i--) {
        (void)ly_text(p, at, (uint32_t)i, s, sizeof s);
        const int32_t k = (int32_t)ly_part(s, width, maxw, -1, out, cap);
        if (-row <= k) { (void)ly_part(s, width, maxw, k + row, out, cap); return i; }
        row += k;
    }
    return -1;
}
/* plain: the words move with the track, evenly */
LY_FN int32_t ly_even(uint32_t n, uint32_t pos_s, uint32_t dur_s)
{
    if (!n) return -1;
    if (!dur_s || pos_s >= dur_s) return pos_s ? (int32_t)n - 1 : 0;
    if (pos_s > 0xFFFFFu) pos_s = 0xFFFFFu;
    return (int32_t)((pos_s * n) / dur_s);
}
#endif
