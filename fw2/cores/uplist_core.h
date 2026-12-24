// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/uplist_core.h -- the user playlists: the PLST section of tau-user.bin, edited in place (docs/specs/features/build-release/USER_STATE_FILE_SPEC.md). Pure, host-tested
 * (sim/test_p2_uplist.py) against plst_pack / plst_unpack of tools/user_state.py.
 * Bytes: version u8 (1), playlists u8, next default number u16; then each playlist: name length u8 (1..31), 0 u8, tracks u16, the name, 6 bytes of track key per track (cores/trackkey_core.h).
 * All little-endian. An edit that does not fit changes nothing. */
#ifndef UPLIST_CORE_H
#define UPLIST_CORE_H
#include <stdint.h>
#define UL_CAP 10156u                  /* the longest section read back */
#define UL_GROW 9420u                  /* the longest an edit may make it: the rest of a generation stays free for the user themes (cores/thememaker_core.h) */
#define UL_LISTS 32u
#define UL_TRACKS 300u
#define UL_NAME 31u
#define UL_KEY 6u
#ifndef UL_FN
#define UL_FN static __attribute__((unused))
#endif
typedef struct ul_s { uint8_t *p; uint32_t len; } ul_t;      /* p: at least UL_CAP bytes */
UL_FN uint32_t ul_u16(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8; }
UL_FN void ul_put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
UL_FN void ul_clear(ul_t *u) { u->p[0] = 1; u->p[1] = 0; ul_put16(u->p + 2, 1u); u->len = 4u; }
UL_FN uint32_t ul_size(const uint8_t *rec) { return 4u + rec[0] + UL_KEY * ul_u16(rec + 2); }
/* 1 = the bytes are a well-formed section (every record inside `len`, the limits kept, nothing left over) */
UL_FN int ul_valid(const ul_t *u)
{
    if (u->len < 4u || u->len > UL_CAP || u->p[0] != 1u || u->p[1] > UL_LISTS) return 0;
    uint32_t at = 4u;
    for (uint32_t i = 0; i < u->p[1]; i++) {
        if (at + 4u > u->len || !u->p[at] || u->p[at] > UL_NAME || ul_u16(u->p + at + 2u) > UL_TRACKS || at + ul_size(u->p + at) > u->len) return 0;
        at += ul_size(u->p + at);
    }
    return at == u->len;
}
UL_FN uint32_t ul_count(const ul_t *u) { return u->p[1]; }
/* the record of playlist i (i < ul_count) */
UL_FN uint8_t *ul_rec(const ul_t *u, uint32_t i)
{
    uint8_t *r = u->p + 4;
    while (i--) r += ul_size(r);
    return r;
}
UL_FN uint32_t ul_n(const ul_t *u, uint32_t i) { return ul_u16(ul_rec(u, i) + 2); }
UL_FN uint32_t ul_name(const ul_t *u, uint32_t i, char *out, uint32_t cap)
{
    const uint8_t *r = ul_rec(u, i);
    uint32_t n = 0;
    for (; n < r[0] && n + 1u < cap; n++) out[n] = (char)r[4u + n];
    out[n] = 0;
    return n;
}
UL_FN uint64_t ul_key(const ul_t *u, uint32_t i, uint32_t k)
{
    const uint8_t *r = ul_rec(u, i), *p = r + 4u + r[0] + UL_KEY * k;
    uint64_t v = 0;
    for (uint32_t b = UL_KEY; b--; ) v = v << 8 | p[b];
    return v;
}
/* opens (n > 0) or closes (n < 0) n bytes at offset `at`; 0 = no room */
UL_FN int ul_shift(ul_t *u, uint32_t at, int32_t n)
{
    if (n > 0) {
        if (u->len + (uint32_t)n > UL_GROW) return 0;
        for (uint32_t i = u->len; i-- > at; ) u->p[i + (uint32_t)n] = u->p[i];
    } else {
        for (uint32_t i = at + (uint32_t)-n; i < u->len; i++) u->p[i - (uint32_t)-n] = u->p[i];
    }
    u->len += (uint32_t)n;
    return 1;
}
UL_FN uint32_t ul_len_of(const char *name) { uint32_t n = 0; while (name[n] && n < UL_NAME) n++; return n; }
/* "Playlist N" from the file's counter */
UL_FN void ul_default_name(const ul_t *u, char *out)
{
    static const char w[] = "Playlist ";
    uint32_t n = 0, v = ul_u16(u->p + 2), d = 1u;
    for (; w[n]; n++) out[n] = w[n];
    while (v / d >= 10u) d *= 10u;
    for (; d; d /= 10u) out[n++] = (char)('0' + (v / d) % 10u);
    out[n] = 0;
}
/* -> the new playlist's index, or -1 (no name, 32 playlists, no room) */
UL_FN int ul_create(ul_t *u, const char *name)
{
    const uint32_t l = ul_len_of(name), at = u->len;
    if (!l || u->p[1] >= UL_LISTS || !ul_shift(u, at, (int32_t)(4u + l))) return -1;
    uint8_t *r = u->p + at;
    r[0] = (uint8_t)l; r[1] = 0; ul_put16(r + 2, 0);
    for (uint32_t i = 0; i < l; i++) r[4u + i] = (uint8_t)name[i];
    ul_put16(u->p + 2, ul_u16(u->p + 2) + 1u);
    return u->p[1]++;
}
UL_FN int ul_rename(ul_t *u, uint32_t i, const char *name)
{
    const uint32_t l = ul_len_of(name);
    if (!l || i >= u->p[1]) return 0;
    uint8_t *r = ul_rec(u, i);
    const uint32_t at = (uint32_t)(r - u->p) + 4u;
    if (l != r[0] && !ul_shift(u, at, (int32_t)l - (int32_t)r[0])) return 0;
    r[0] = (uint8_t)l;
    for (uint32_t k = 0; k < l; k++) r[4u + k] = (uint8_t)name[k];
    return 1;
}
UL_FN int ul_delete(ul_t *u, uint32_t i)
{
    if (i >= u->p[1]) return 0;
    uint8_t *r = ul_rec(u, i);
    ul_shift(u, (uint32_t)(r - u->p), -(int32_t)ul_size(r));
    u->p[1]--;
    return 1;
}
/* appends one track; 0 = the playlist is full or there is no room */
UL_FN int ul_add(ul_t *u, uint32_t i, uint64_t key)
{
    if (i >= u->p[1] || ul_n(u, i) >= UL_TRACKS) return 0;
    uint8_t *r = ul_rec(u, i);
    const uint32_t at = (uint32_t)(r - u->p) + ul_size(r);
    if (!ul_shift(u, at, (int32_t)UL_KEY)) return 0;
    for (uint32_t b = 0; b < UL_KEY; b++) u->p[at + b] = (uint8_t)(key >> (8u * b));
    ul_put16(r + 2, ul_u16(r + 2) + 1u);
    return 1;
}
UL_FN int ul_remove(ul_t *u, uint32_t i, uint32_t k)
{
    if (i >= u->p[1] || k >= ul_n(u, i)) return 0;
    uint8_t *r = ul_rec(u, i);
    ul_shift(u, (uint32_t)(r - u->p) + 4u + r[0] + UL_KEY * k, -(int32_t)UL_KEY);
    ul_put16(r + 2, ul_u16(r + 2) - 1u);
    return 1;
}
/* swaps track k with its neighbour (d = -1 up, +1 down); -> where it is now */
UL_FN uint32_t ul_move(ul_t *u, uint32_t i, uint32_t k, int d)
{
    if (i >= u->p[1] || k >= ul_n(u, i) || (d < 0 && !k) || (d > 0 && k + 1u >= ul_n(u, i))) return k;
    uint8_t *r = ul_rec(u, i), *a = r + 4u + r[0] + UL_KEY * k, *b = d < 0 ? a - UL_KEY : a + UL_KEY;
    for (uint32_t x = 0; x < UL_KEY; x++) { const uint8_t t = a[x]; a[x] = b[x]; b[x] = t; }
    return d < 0 ? k - 1u : k + 1u;
}
#endif
