// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/ustate_file_core.h -- the user-state file `tau-user.bin` v1: favorites, play statistics, user playlists (docs/specs/features/build-release/USER_STATE_FILE_SPEC.md). PURE: it works
 * through a
 * word accessor (seek / read / write, little-endian file order, every access steps the index), so the same code runs on the Pocket (the slot's memory), against a RAM model on the host
 * (sim/p2_ustate_file_harness.c) and is checked byte for byte against the Python reference (tools/user_state.py) by sim/test_p2_ustate_file.py.
 *
 * The file is 131,072 bytes: two generations of 65,536 bytes (bank A, bank B). A generation is a 32-byte header (magic "TUSR", version u16, section count u16, seq, library build id, used
 * bytes, two zero words,
 * CRC-32 of those seven words and every section's CRC) and `used` bytes of sections, each: id, len, CRC-32 (over id, len and payload), payload padded to 4. A write NEVER touches the valid
 * generation: it clears
 * the other bank's magic, builds the sections there, and writes the header last (the magic word last of all).
 * Dense tables are indexed by track id and belong to the build id in the header; a generation keeps its build id until Omega rewrites it (us_stale tells the player to use the overflow records
 * instead).
 * STATELESS apart from the caller's us_scan_t. Cold code. Sections this version does not know are copied unchanged. */
#ifndef P2_USTATE_FILE_CORE_H
#define P2_USTATE_FILE_CORE_H
#include <stdint.h>
#include "bytes_core.h"      /* CRC-32 */
#ifndef US_FN
#define US_FN static inline
#endif
#define US_MAGIC       0x52535554u        /* bytes 54 55 53 52 */
#define US_VERSION     1u
#define US_BANK_BYTES  65536u
#define US_BANK_WORDS  16384u
#define US_HDR_BYTES   32u
#define US_SEC_HDR     12u
#define US_MAX_SECS    16u
#define US_TRACKS      16384u
#define US_UTHM        0x4D485455u        /* "UTHM": the user themes (cores/thememaker_core.h) */
#define US_FAVS        0x53564146u        /* "FAVS": bitmap by track id */
#define US_STAT        0x54415453u        /* "STAT": u32 listened seconds, then per track id { count u8, last day u16 } */
#define US_SOVF        0x46564F53u        /* "SOVF": records { key u48, count u8, flags u8, day u16 } for a library whose build id differs */
#define US_PLST        0x54534C50u        /* "PLST": user playlists (contents: the playlist core's business) */
#define US_FAVS_LEN    2048u
#define US_STAT_LEN    (4u + 3u * US_TRACKS)
#define US_SOVF_LEN    4096u
#define US_SOVF_REC    10u                /* the key is the 48-bit track key (cores/trackkey_core.h) */
#define US_SOVF_USED   0x80u
#define US_SOVF_FAV    0x01u
#define US_SOVF_UNFAV  0x02u
typedef struct { void (*seek)(uint32_t w); uint32_t (*rd)(void); void (*wr)(uint32_t v); } us_io_t;
typedef struct { uint8_t valid, newer; uint16_t nsec; uint32_t seq, build, used; } us_gen_t;
typedef struct { us_gen_t g[2]; int active; int locked; } us_scan_t;                 /* active: 0, 1 or -1; locked: a newer version is present, write nothing */
enum { US_E_FAV = 1, US_E_PLAY, US_E_LISTEN, US_E_SOVF };
/* FAV a=track flag=on; PLAY a=track day; LISTEN a=seconds; SOVF a=key bits 0..31, b=plays (low 16) | key bits 32..47 << 16, flag=0|US_SOVF_FAV|US_SOVF_UNFAV day */
typedef struct { uint8_t kind, flag; uint16_t day; uint32_t a, b; } us_edit_t;

/* ---- bytes of the file; `at` is a byte address from the start of the file ---- */
US_FN uint32_t us_word(const us_io_t *io, uint32_t at) { io->seek(at >> 2); return io->rd(); }
US_FN void us_word_put(const us_io_t *io, uint32_t at, uint32_t v) { io->seek(at >> 2); io->wr(v); }
US_FN uint32_t us_get8(const us_io_t *io, uint32_t at) { return (us_word(io, at & ~3u) >> (8u * (at & 3u))) & 0xFFu; }
US_FN void us_put8(const us_io_t *io, uint32_t at, uint32_t v)
{
    const uint32_t sh = 8u * (at & 3u), w = us_word(io, at & ~3u);
    us_word_put(io, at & ~3u, (w & ~(0xFFu << sh)) | ((v & 0xFFu) << sh));
}
US_FN uint32_t us_get16(const us_io_t *io, uint32_t at) { return us_get8(io, at) | us_get8(io, at + 1u) << 8; }
US_FN void us_put16(const us_io_t *io, uint32_t at, uint32_t v) { us_put8(io, at, v); us_put8(io, at + 1u, v >> 8); }
US_FN uint32_t us_crc_word(uint32_t c, uint32_t w) { for (uint32_t k = 0; k < 4u; k++) c = bytes_crc32_byte(c, w >> (8u * k)); return c; }
/* CRC-32 of a section: id, len, then len payload bytes from the word-aligned address `at` */
US_FN uint32_t us_sec_crc(const us_io_t *io, uint32_t id, uint32_t len, uint32_t at)
{
    uint32_t c = us_crc_word(us_crc_word(0xFFFFFFFFu, id), len), w = 0;
    for (uint32_t i = 0; i < len; i++) { if (!(i & 3u)) w = us_word(io, at + i); c = bytes_crc32_byte(c, w >> (8u * (i & 3u))); }
    return ~c;
}
US_FN uint32_t us_fixed_len(uint32_t id) { return id == US_FAVS ? US_FAVS_LEN : id == US_STAT ? US_STAT_LEN : id == US_SOVF ? US_SOVF_LEN : 0u; }

/* ---- reading ---- */
US_FN void us_check(const us_io_t *io, uint32_t bank, us_gen_t *g)
{
    const uint32_t base = bank * US_BANK_BYTES;
    g->valid = 0; g->newer = 0; g->nsec = 0; g->seq = 0; g->build = 0; g->used = 0;
    uint32_t h[8]; for (uint32_t i = 0; i < 8u; i++) h[i] = us_word(io, base + 4u * i);
    if (h[0] != US_MAGIC) return;
    const uint32_t ver = h[1] & 0xFFFFu, nsec = h[1] >> 16, used = h[4];
    if (ver > US_VERSION) { g->newer = 1; return; }
    if (ver != US_VERSION || nsec > US_MAX_SECS || used > US_BANK_BYTES - US_HDR_BYTES || h[5] || h[6]) return;
    uint32_t hc = 0xFFFFFFFFu; for (uint32_t i = 0; i < 7u; i++) hc = us_crc_word(hc, h[i]);
    uint32_t pos = 0, seen[US_MAX_SECS];
    for (uint32_t s = 0; s < nsec; s++) {
        if (pos + US_SEC_HDR > used) return;
        const uint32_t at = base + US_HDR_BYTES + pos, id = us_word(io, at), len = us_word(io, at + 4u), crc = us_word(io, at + 8u);
        if (len > used - pos - US_SEC_HDR) return;
        const uint32_t fixed = us_fixed_len(id);
        if (fixed && len != fixed) return;
        for (uint32_t k = 0; k < s; k++) if (seen[k] == id) return;
        seen[s] = id;
        if (us_sec_crc(io, id, len, at + US_SEC_HDR) != crc) return;
        hc = us_crc_word(hc, crc);
        pos += US_SEC_HDR + ((len + 3u) & ~3u);
    }
    if (pos != used || ~hc != h[7]) return;
    g->valid = 1; g->nsec = (uint16_t)nsec; g->seq = h[2]; g->build = h[3]; g->used = used;
}
US_FN void us_scan(const us_io_t *io, us_scan_t *s)
{
    us_check(io, 0, &s->g[0]); us_check(io, 1, &s->g[1]);
    s->locked = s->g[0].newer || s->g[1].newer;
    if (s->g[0].valid && s->g[1].valid) s->active = ((int32_t)(s->g[1].seq - s->g[0].seq) > 0) ? 1 : 0;
    else s->active = s->g[0].valid ? 0 : (s->g[1].valid ? 1 : -1);
    if (s->locked) s->active = -1;
}
/* Section `id` of the active generation: 1 = found, *at = byte address of its payload in the file, *len its length. */
US_FN int us_find(const us_io_t *io, const us_scan_t *s, uint32_t id, uint32_t *at, uint32_t *len)
{
    if (s->active < 0) return 0;
    uint32_t p = (uint32_t)s->active * US_BANK_BYTES + US_HDR_BYTES;
    for (uint32_t i = 0; i < s->g[s->active].nsec; i++) {
        const uint32_t sid = us_word(io, p), l = us_word(io, p + 4u);
        if (sid == id) { *at = p + US_SEC_HDR; *len = l; return 1; }
        p += US_SEC_HDR + ((l + 3u) & ~3u);
    }
    return 0;
}
/* 1 = the dense tables belong to another library build: do not use them by id. Build 0 = written with no library loaded, not bound to one yet. */
US_FN int us_stale(const us_scan_t *s, uint32_t lib_build) { return s->active >= 0 && s->g[s->active].build && s->g[s->active].build != lib_build; }
/* the overflow record flags of a track key (US_SOVF_FAV / US_SOVF_UNFAV), 0 = no record */
__attribute__((unused)) US_FN uint32_t us_sovf_flags(const us_io_t *io, const us_scan_t *s, uint64_t key)
{
    uint32_t at, len;
    if (!us_find(io, s, US_SOVF, &at, &len)) return 0;
    for (uint32_t r = 0; r + US_SOVF_REC <= len && r + US_SOVF_REC <= US_SOVF_LEN; r += US_SOVF_REC) {
        const uint32_t p = at + r;
        if ((us_get8(io, p + 7u) & US_SOVF_USED) && (us_get16(io, p) | us_get16(io, p + 2u) << 16) == (uint32_t)key && us_get16(io, p + 4u) == (uint32_t)(key >> 32)) return us_get8(io, p + 7u);
    }
    return 0;
}
US_FN int us_fav_get(const us_io_t *io, const us_scan_t *s, uint32_t track)
{
    uint32_t at, len; if (track >= US_TRACKS || !us_find(io, s, US_FAVS, &at, &len)) return 0;
    return (int)((us_get8(io, at + (track >> 3)) >> (track & 7u)) & 1u);
}
US_FN void us_stat_get(const us_io_t *io, const us_scan_t *s, uint32_t track, uint32_t *count, uint32_t *day)
{
    uint32_t at, len; *count = 0; *day = 0;
    if (track >= US_TRACKS || !us_find(io, s, US_STAT, &at, &len)) return;
    *count = us_get8(io, at + 4u + 3u * track); *day = us_get16(io, at + 5u + 3u * track);
}
US_FN uint32_t us_listen_get(const us_io_t *io, const us_scan_t *s) { uint32_t at, len; return us_find(io, s, US_STAT, &at, &len) ? us_word(io, at) : 0u; }

/* ---- writing ---- */
/* Applies one edit to the generation being built (payload addresses favs/stat/sovf). Returns 1 if the edit had to be dropped. */
US_FN int us_apply(const us_io_t *io, const us_edit_t *e, uint32_t favs, uint32_t stat, uint32_t sovf)
{
    if (e->kind == US_E_FAV) {
        if (e->a >= US_TRACKS) return 1;
        const uint32_t at = favs + (e->a >> 3), bit = 1u << (e->a & 7u), v = us_get8(io, at);
        us_put8(io, at, e->flag ? (v | bit) : (v & ~bit));
        return 0;
    }
    if (e->kind == US_E_PLAY) {
        if (e->a >= US_TRACKS) return 1;
        const uint32_t at = stat + 4u + 3u * e->a, n = us_get8(io, at);
        us_put8(io, at, n < 255u ? n + 1u : 255u);
        if (e->day) us_put16(io, at + 1u, e->day);                                   /* no wall clock: the old day stays */
        return 0;
    }
    if (e->kind == US_E_LISTEN) {
        const uint32_t v = us_word(io, stat);
        us_word_put(io, stat, v + e->a < v ? 0xFFFFFFFFu : v + e->a);
        return 0;
    }
    if (e->kind == US_E_SOVF) {
        const uint32_t hi = e->b >> 16, plays = e->b & 0xFFFFu;
        uint32_t free_at = 0, at = 0;
        for (uint32_t r = 0; r + US_SOVF_REC <= US_SOVF_LEN; r += US_SOVF_REC) {
            const uint32_t p = sovf + r;
            if (!(us_get8(io, p + 7u) & US_SOVF_USED)) { if (!free_at) free_at = p; continue; }
            if ((us_get16(io, p) | us_get16(io, p + 2u) << 16) == e->a && us_get16(io, p + 4u) == hi) { at = p; break; }
        }
        if (!at) {
            if (!free_at) return 1;
            at = free_at; us_put16(io, at, e->a); us_put16(io, at + 2u, e->a >> 16); us_put16(io, at + 4u, hi);
            us_put8(io, at + 6u, 0u); us_put8(io, at + 7u, US_SOVF_USED); us_put16(io, at + 8u, 0u);
        }
        uint32_t n = us_get8(io, at + 6u) + (plays > 255u ? 255u : plays), fl = us_get8(io, at + 7u);
        if (e->flag) fl = (fl & ~(US_SOVF_FAV | US_SOVF_UNFAV)) | (e->flag & (US_SOVF_FAV | US_SOVF_UNFAV));
        us_put8(io, at + 6u, n > 255u ? 255u : n);
        us_put8(io, at + 7u, fl);
        if (e->day) us_put16(io, at + 8u, e->day);
        return 0;
    }
    return 1;
}
/* Builds the next generation from the active one plus the edits, in the other bank, header last. plst: the new playlist section (NULL = keep the old one). lib_build is stored only when there is no
 * generation yet. Returns the number of edits dropped (unknown track id, overflow table full), or -1 = nothing written (a newer file version, or the sections do not fit). `s` is updated. */
/* `blob` replaces one whole section, `blob_id` (0 = none): the playlists or the user themes. A section that is not there yet is added. */
US_FN int us_commit_blob(const us_io_t *io, us_scan_t *s, uint32_t lib_build, const us_edit_t *e, uint32_t n, uint32_t blob_id, const uint8_t *blob, uint32_t blob_len)
{
    static const uint32_t known[4] = { US_FAVS, US_STAT, US_SOVF, US_PLST };
    if (s->locked) return -1;
    uint32_t id[US_MAX_SECS], from[US_MAX_SECS], old[US_MAX_SECS], len[US_MAX_SECS], nsec = 0, used = 0;
    for (uint32_t k = 0; k < 4u; k++) {
        uint32_t at = 0, l = 0; const int have = us_find(io, s, known[k], &at, &l);
        id[nsec] = known[k]; from[nsec] = have ? at : 0u; old[nsec] = have ? l : 0u;
        len[nsec] = blob && known[k] == blob_id ? blob_len : known[k] == US_PLST ? old[nsec] : us_fixed_len(known[k]);
        nsec++;
    }
    if (s->active >= 0) {
        uint32_t p = (uint32_t)s->active * US_BANK_BYTES + US_HDR_BYTES;
        for (uint32_t i = 0; i < s->g[s->active].nsec; i++) {
            const uint32_t sid = us_word(io, p), l = us_word(io, p + 4u);
            if (sid != US_FAVS && sid != US_STAT && sid != US_SOVF && sid != US_PLST) {
                if (nsec >= US_MAX_SECS) return -1;
                id[nsec] = sid; from[nsec] = p + US_SEC_HDR; old[nsec] = l; len[nsec] = blob && sid == blob_id ? blob_len : l; nsec++;
            }
            p += US_SEC_HDR + ((l + 3u) & ~3u);
        }
    }
    if (blob) {
        uint32_t have = 0; for (uint32_t i = 0; i < nsec; i++) have |= id[i] == blob_id;
        if (!have) { if (nsec >= US_MAX_SECS) return -1; id[nsec] = blob_id; from[nsec] = 0u; old[nsec] = 0u; len[nsec] = blob_len; nsec++; }
    }
    for (uint32_t i = 0; i < nsec; i++) {
        if (len[i] > US_BANK_BYTES) return -1;
        used += US_SEC_HDR + ((len[i] + 3u) & ~3u);
    }
    if (used > US_BANK_BYTES - US_HDR_BYTES) return -1;
    const uint32_t dst = (s->active < 0) ? 0u : (uint32_t)(1 - s->active), base = dst * US_BANK_BYTES;
    const uint32_t seq = (s->active < 0) ? 1u : s->g[s->active].seq + 1u;
    const uint32_t build = (s->active < 0 || !s->g[s->active].build) ? lib_build : s->g[s->active].build;
    us_word_put(io, base, 0);                                                         /* this bank is not a generation until the last write */
    uint32_t pos = base + US_HDR_BYTES, pay[4] = { 0, 0, 0, 0 };
    for (uint32_t i = 0; i < nsec; i++) {
        const uint32_t to = pos + US_SEC_HDR, bytes = (len[i] + 3u) & ~3u;
        const int from_ram = blob && id[i] == blob_id;
        for (uint32_t o = 0; o < bytes; o += 4u) {
            uint32_t v = 0;
            if (from_ram) { for (uint32_t k = 0; k < 4u && o + k < len[i]; k++) v |= (uint32_t)blob[o + k] << (8u * k); }
            else if (o < old[i]) { v = us_word(io, from[i] + o); if (old[i] - o < 4u) v &= (1u << (8u * (old[i] - o))) - 1u; }
            us_word_put(io, to + o, v);
        }
        if (i < 4u) pay[i] = to;
        pos = to + bytes;
    }
    int dropped = 0;
    for (uint32_t i = 0; i < n; i++) dropped += us_apply(io, &e[i], pay[0], pay[1], pay[2]);
    const uint32_t hdr[7] = { US_MAGIC, US_VERSION | nsec << 16, seq, build, used, 0, 0 };
    uint32_t hc = 0xFFFFFFFFu; for (uint32_t i = 0; i < 7u; i++) hc = us_crc_word(hc, hdr[i]);
    pos = base + US_HDR_BYTES;
    for (uint32_t i = 0; i < nsec; i++) {
        const uint32_t crc = us_sec_crc(io, id[i], len[i], pos + US_SEC_HDR);
        us_word_put(io, pos, id[i]); us_word_put(io, pos + 4u, len[i]); us_word_put(io, pos + 8u, crc);
        hc = us_crc_word(hc, crc);
        pos += US_SEC_HDR + ((len[i] + 3u) & ~3u);
    }
    for (; pos < base + US_BANK_BYTES; pos += 4u) us_word_put(io, pos, 0);
    for (uint32_t i = 1; i < 7u; i++) us_word_put(io, base + 4u * i, hdr[i]);
    us_word_put(io, base + 28u, ~hc);
    us_word_put(io, base, US_MAGIC);                                                  /* last of all */
    s->g[dst].valid = 1; s->g[dst].newer = 0; s->g[dst].nsec = (uint16_t)nsec; s->g[dst].seq = seq; s->g[dst].build = build; s->g[dst].used = used;
    s->active = (int)dst;
    return dropped;
}
US_FN int us_commit(const us_io_t *io, us_scan_t *s, uint32_t lib_build, const us_edit_t *e, uint32_t n, const uint8_t *plst, uint32_t plst_len)
{
    return us_commit_blob(io, s, lib_build, e, n, US_PLST, plst, plst_len);
}
#endif
