// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Media library: portable core.
 *
 * Pure logic, no MMIO and no firmware globals, so the SAME code is included by the firmware (fw2/stream/library.c) and
 * compiled into tools/host/library_harness.c, which runs it under tools/rv32sim.py against indexes built by
 * tools/tau_library.py. The reference reader is tools/tau_library.py `parse`; the two must agree on every E-code.
 *
 * The caller supplies (a) a read hook (index file bytes -> a small window buffer, the firmware's tag buffer),
 * (b) the index image memory (the PSRAM window in firmware, an array in the harness).
 * State kept in fast RAM: lib_t only (about 120 B). Everything else is read from the image on demand.
 * No 64-bit arithmetic, no division, no libc: it links into the firmware without helpers. */
#ifndef TAU_LIBRARY_CORE_H
#define TAU_LIBRARY_CORE_H

#include <stdint.h>
#include "bytes_core.h"      /* the shared LE loads and CRC-32 */

#define LIB_HDR          128u
#define LIB_WIN          4096u          /* window size the caller must provide (= one target read)      */
#define LIB_MAX_TRACKS   16384u
#define LIB_MAX_ALBUMS   2048u
#define LIB_MAX_ARTISTS  1024u
#define LIB_MAX_LISTS    64u
#define LIB_MAX_FILE     (4u << 20)
#define LIB_MAX_STRINGS  (3u << 20)
#define LIB_MAX_PATH     200u
#define LIB_MAX_CHAPTERS 16384u
#define LIB_MAX_SEEK     262144u        /* entries of the optional MP3 seek table (spec section 18) */
#define LIB_VERSION_MAX  2u             /* index format versions this loader accepts: 1, and 2 (cue tracks and chapters, spec section 17) */
#define LIB_TF_CUE       0x01u          /* lib_track_t.flags: the track is a segment {start, end} of its file */
#define LIB_TF_CHAP      0x02u          /* the track has chapters {first, count} in the chapter table */

/* Error codes: identical to the spec (section 6) and to tau_library.LibError. */
enum {
    LIB_OK = 0, LIB_E_NOFILE = 10, LIB_E_HDR = 11, LIB_E_SIZE = 12, LIB_E_CRC = 13,
    LIB_E_COUNT = 14, LIB_E_RANGE = 15, LIB_E_PSRAM = 16, LIB_E_WALK = 17
};

enum { LIB_S_ARTISTS, LIB_S_ALBUMS, LIB_S_TRACKS, LIB_S_STRINGS, LIB_S_ALBUM_ORDER, LIB_S_TRACK_ORDER,
       LIB_S_LETTERS, LIB_S_LISTS, LIB_S_COUNT };

/* Views for the A-Z jump tables. */
enum { LIB_V_ARTISTS = 0, LIB_V_ALBUMS = 1, LIB_V_TRACKS = 2 };

/* Reads `len` bytes of the index file at `off` into `dst`; returns nonzero on success. */
typedef int (*lib_read_fn)(void *ctx, uint32_t off, uint8_t *dst, uint32_t len);

typedef struct {
    const volatile uint8_t *img;        /* whole index image (header included) */
    uint32_t size, build_id, flags;
    uint32_t off[LIB_S_COUNT], len[LIB_S_COUNT];
    uint32_t root;                      /* string offset of the path root */
    uint32_t det_off;                   /* offset of the first 32-byte track details record (0 = the index has none, or it is malformed: details are optional) */
    uint32_t mrk_off, chap_off;         /* version 2: offset of the first 8-byte mark (one per track) and of the first 8-byte chapter record (0 = none) */
    uint32_t seek_dir, seek_nf;        /* the MP3 seek table (spec section 18): offset of its directory (8 B per file; the 8-byte entries follow it) and the number of files; 0 = none */
    uint16_t n_artists, n_albums, n_tracks, n_lists, n_chapters;
} lib_t;

typedef struct { uint32_t title, file; uint16_t secs, tno, album; uint8_t fmt, flags; } lib_track_t;
typedef struct { uint32_t title, dir; uint16_t artist, year, first_track, n_tracks, art, flags; } lib_album_t;
typedef struct { uint32_t name; uint16_t first_album, n_albums; } lib_artist_t;
typedef struct { uint32_t name; uint16_t first, n; } lib_list_t;          /* a playlist: n track ids from item `first` */

/* CRC-32 (bytes_crc32_update_nib: the nibble table, about twice the bitwise speed) and the little-endian loads (bytes_ld16le_v / bytes_ld32le_v: the index
 * is read from PSRAM through a volatile pointer) are in bytes_core.h. */

/* ---------------------------------------------------------------- load and verify */
/* Reads the whole index (via `rd`, 4 KiB windows in `win`) into `mem` (`mem_cap` bytes), checking the header CRC,
 * the file size, the body CRC, counts, section ranges and a sampled record walk. Order of checks matches
 * tau_library.parse: E11, E12, E13, E14, E15, E17. The data slot's size is not known to the core, so the size is
 * checked the way the host allows: it FAILS a read that extends past the end of the file, so the header's file size
 * is right exactly when the last byte reads and one byte past it does not.
 * `win` must be 4-byte aligned and LIB_WIN bytes. Returns LIB_OK or the E-code; `l` is only valid on LIB_OK. */
static int lib_load(lib_t *l, lib_read_fn rd, void *ctx, uint8_t *win, volatile uint8_t *mem, uint32_t mem_cap)
{
    if (!rd(ctx, 0u, win, LIB_HDR))                         /* no header's worth: empty/missing, or too short */
        return rd(ctx, 0u, win, 1u) ? LIB_E_HDR : LIB_E_NOFILE;

    uint32_t magic = bytes_ld32le_v(win), hs = bytes_ld32le_v(win + 8);
    if (magic != 0x42494C54u || bytes_ld16le_v(win + 6) > LIB_VERSION_MAX || hs != LIB_HDR) return LIB_E_HDR;
    if (BYTES_CRC_DONE(bytes_crc32_update_nib(BYTES_CRC_INIT, win, 124u)) != bytes_ld32le_v(win + 124)) return LIB_E_HDR;

    uint32_t fsz = bytes_ld32le_v(win + 20), bcrc = bytes_ld32le_v(win + 24);
    if (fsz <= mem_cap) for (uint32_t i = 0; i < LIB_HDR; i++) mem[i] = win[i];   /* before the probes reuse the window */
    if (fsz < LIB_HDR || !rd(ctx, fsz - 1u, win, 1u) || rd(ctx, fsz, win, 1u)) return LIB_E_SIZE;
    if (fsz > LIB_MAX_FILE || fsz > mem_cap) return LIB_E_COUNT;      /* cannot be held: too large */

    uint32_t crc = BYTES_CRC_INIT;
    for (uint32_t off = LIB_HDR; off < fsz; ) {
        uint32_t n = fsz - off;
        if (n > LIB_WIN) n = LIB_WIN;
        if (!rd(ctx, off, win, n)) return LIB_E_SIZE;                 /* short file */
        crc = bytes_crc32_update_nib(crc, win, n);
        volatile uint8_t *d = mem + off;
        if (((off | n) & 3u) == 0u) {
            volatile uint32_t *dw = (volatile uint32_t *)d;
            const uint32_t *sw = (const uint32_t *)win;
            for (uint32_t i = 0; i < (n >> 2); i++) dw[i] = sw[i];
        } else {
            for (uint32_t i = 0; i < n; i++) d[i] = win[i];
        }
        off += n;
    }
    if (BYTES_CRC_DONE(crc) != bcrc) return LIB_E_CRC;

    const volatile uint8_t *h = mem;
    l->img = h;
    l->size = fsz;
    l->flags = bytes_ld32le_v(h + 12);
    l->build_id = bytes_ld32le_v(h + 16);
    l->n_artists = (uint16_t)bytes_ld16le_v(h + 32);
    l->n_albums  = (uint16_t)bytes_ld16le_v(h + 34);
    l->n_tracks  = (uint16_t)bytes_ld16le_v(h + 36);
    l->n_lists   = (uint16_t)bytes_ld16le_v(h + 38);
    l->root = bytes_ld32le_v(h + 40);
    if (l->n_tracks > LIB_MAX_TRACKS || l->n_albums > LIB_MAX_ALBUMS || l->n_artists > LIB_MAX_ARTISTS ||
        l->n_lists > LIB_MAX_LISTS) return LIB_E_COUNT;

    for (uint32_t k = 0; k < LIB_S_COUNT; k++) {
        l->off[k] = bytes_ld32le_v(h + 48 + 8u * k);
        l->len[k] = bytes_ld32le_v(h + 52 + 8u * k);
        if ((l->off[k] & 15u) || l->off[k] < LIB_HDR || l->off[k] > fsz || l->len[k] > fsz - l->off[k])
            return LIB_E_RANGE;
    }
    if (l->len[LIB_S_ARTISTS] != (uint32_t)l->n_artists * 8u ||
        l->len[LIB_S_ALBUMS] != (uint32_t)l->n_albums * 20u ||
        l->len[LIB_S_TRACKS] != (uint32_t)l->n_tracks * 16u ||
        l->len[LIB_S_ALBUM_ORDER] != (uint32_t)l->n_albums * 2u ||
        l->len[LIB_S_TRACK_ORDER] != (uint32_t)l->n_tracks * 2u ||
        l->len[LIB_S_LETTERS] != 162u) return LIB_E_RANGE;
    if (l->len[LIB_S_STRINGS] > LIB_MAX_STRINGS) return LIB_E_COUNT;

    /* The optional track details section, a ninth section entry in header bytes 112..119 that a version 1 loader never read: 'TDET', version, record size 32, count = n_tracks.
     * Anything unexpected simply means "no details" (they are not worth refusing a library for). */
    l->det_off = 0;
    {
        const uint32_t dof = bytes_ld32le_v(h + 112), dln = bytes_ld32le_v(h + 116);
        if (dln == 16u + 32u * (uint32_t)l->n_tracks && !(dof & 15u) && dof >= LIB_HDR && dof <= fsz && dln <= fsz - dof &&
            bytes_ld32le_v(h + dof) == 0x54454454u && bytes_ld16le_v(h + dof + 6u) == 32u && bytes_ld32le_v(h + dof + 8u) == (uint32_t)l->n_tracks)
            l->det_off = dof + 16u;
    }

    /* Version 2: the marks section ('TMRK', header bytes 120..123 hold its offset): a mark per track, then the chapters. Unlike the details it is not optional once present: a cue
     * track played without its segment would be wrong, so anything unexpected refuses the index (E15 structure, E14 chapter count). */
    l->mrk_off = l->chap_off = 0;
    l->n_chapters = 0;
    uint32_t sl = l->len[LIB_S_STRINGS];
    if (bytes_ld16le_v(h + 4) >= 2u && bytes_ld32le_v(h + 120)) {
        const uint32_t eo = bytes_ld32le_v(h + 120);
        if ((eo & 15u) || eo < LIB_HDR || eo > fsz || fsz - eo < 16u) return LIB_E_RANGE;
        if (bytes_ld32le_v(h + eo) != 0x4B524D54u || bytes_ld16le_v(h + eo + 4u) != 1u || bytes_ld16le_v(h + eo + 6u) != 8u ||
            bytes_ld32le_v(h + eo + 8u) != (uint32_t)l->n_tracks) return LIB_E_RANGE;
        uint32_t nc = bytes_ld32le_v(h + eo + 12u);
        if (nc > LIB_MAX_CHAPTERS) return LIB_E_COUNT;
        if (8u * ((uint32_t)l->n_tracks + nc) > fsz - eo - 16u) return LIB_E_RANGE;
        l->mrk_off = eo + 16u;
        l->chap_off = eo + 16u + 8u * (uint32_t)l->n_tracks;
        l->n_chapters = (uint16_t)nc;
    }

    /* The optional MP3 seek table ('TSEK', spec section 18): after the marks section when there is one, else at ext_off itself. No magic there (an older builder) means none. */
    l->seek_dir = l->seek_nf = 0;
    {
        uint32_t sk = bytes_ld32le_v(h + 120);
        if (sk && l->mrk_off) sk = (l->chap_off + 8u * (uint32_t)l->n_chapters + 15u) & ~15u;
        if (sk && sk < fsz && fsz - sk >= 4u && bytes_ld32le_v(h + sk) == 0x4B455354u) {
            if ((sk & 15u) || sk < LIB_HDR || fsz - sk < 16u) return LIB_E_RANGE;
            const uint32_t nf = bytes_ld32le_v(h + sk + 8u), ne = bytes_ld32le_v(h + sk + 12u);
            if (bytes_ld16le_v(h + sk + 4u) != 1u || bytes_ld16le_v(h + sk + 6u) != 8u || nf > l->n_tracks) return LIB_E_RANGE;
            if (ne > LIB_MAX_SEEK) return LIB_E_COUNT;
            if (8u * (nf + ne) > fsz - sk - 16u) return LIB_E_RANGE;
            l->seek_dir = sk + 16u; l->seek_nf = nf;
        }
    }

    if (l->root >= sl) return LIB_E_WALK;
    const volatile uint8_t *t = h + l->off[LIB_S_TRACKS], *a = h + l->off[LIB_S_ALBUMS];
    for (uint32_t i = 0; i < l->n_tracks; i += (i < 256u ? 1u : 64u)) {
        const volatile uint8_t *r = t + 16u * i;
        if (bytes_ld32le_v(r) >= sl || bytes_ld32le_v(r + 4) >= sl || bytes_ld16le_v(r + 12) >= l->n_albums) return LIB_E_WALK;
    }
    {   /* marks: every track and every chapter (both small); the chapter runs follow each other in track order, so the walk is linear */
        uint32_t run = 0;
        for (uint32_t i = 0; i < l->n_tracks; i++) {
            uint32_t fl = t[16u * i + 15u] & (LIB_TF_CUE | LIB_TF_CHAP);
            if (!fl) continue;
            if (fl == (LIB_TF_CUE | LIB_TF_CHAP) || !l->mrk_off) return LIB_E_WALK;
            uint32_t ma = bytes_ld32le_v(h + l->mrk_off + 8u * i), mb = bytes_ld32le_v(h + l->mrk_off + 8u * i + 4u);
            if (fl == LIB_TF_CUE) {
                if (mb && mb <= ma) return LIB_E_WALK;
            } else {
                if (!mb || ma != run || ma > l->n_chapters || mb > (uint32_t)l->n_chapters - ma) return LIB_E_WALK;
                for (uint32_t k = ma; k + 1u < ma + mb; k++)
                    if (bytes_ld32le_v(h + l->chap_off + 8u * k) >= bytes_ld32le_v(h + l->chap_off + 8u * (k + 1u))) return LIB_E_WALK;
                run += mb;
            }
        }
        if (run != l->n_chapters) return LIB_E_WALK;
        for (uint32_t k = 0; k < l->n_chapters; k++)
            if (bytes_ld32le_v(h + l->chap_off + 8u * k + 4u) >= sl) return LIB_E_WALK;
    }
    if (l->seek_nf) {   /* seek table: the directory ascends, every run fits, and bytes and frame indexes ascend inside a run (spec 18.3) */
        const volatile uint8_t *dr = h + l->seek_dir, *er = dr + 8u * l->seek_nf;
        const uint32_t ne = bytes_ld32le_v(h + l->seek_dir - 4u);
        uint32_t prev = 0xFFFFFFFFu;
        for (uint32_t i = 0; i < l->seek_nf; i++) {
            const uint32_t tr = bytes_ld16le_v(dr + 8u * i), n = bytes_ld16le_v(dr + 8u * i + 2u), f = bytes_ld32le_v(dr + 8u * i + 4u);
            if ((prev != 0xFFFFFFFFu && tr <= prev) || tr >= l->n_tracks || !n || f > ne || n > ne - f) return LIB_E_WALK;
            prev = tr;
            for (uint32_t k = f; k + 1u < f + n; k++)
                if (bytes_ld32le_v(er + 8u * k) >= bytes_ld32le_v(er + 8u * k + 8u) || bytes_ld32le_v(er + 8u * k + 4u) >= bytes_ld32le_v(er + 8u * k + 12u)) return LIB_E_WALK;
        }
    }
    for (uint32_t i = 0; i < l->n_albums; i++) {
        const volatile uint8_t *r = a + 20u * i;
        if (bytes_ld32le_v(r) >= sl || bytes_ld32le_v(r + 4) >= sl || bytes_ld16le_v(r + 8) >= l->n_artists ||
            bytes_ld16le_v(r + 12) + bytes_ld16le_v(r + 14) > l->n_tracks) return LIB_E_WALK;
    }
    /* Playlists: 8-byte records followed by u16 track ids. Records are all checked (at most 64), items are sampled
     * like the track records. */
    uint32_t pl = l->len[LIB_S_LISTS];
    if (pl < 8u * l->n_lists || ((pl - 8u * l->n_lists) & 1u)) return LIB_E_RANGE;
    uint32_t items = (pl - 8u * l->n_lists) >> 1;
    const volatile uint8_t *lr = h + l->off[LIB_S_LISTS];
    for (uint32_t i = 0; i < l->n_lists; i++) {
        const volatile uint8_t *r = lr + 8u * i;
        if (bytes_ld32le_v(r) >= sl || bytes_ld16le_v(r + 4) + bytes_ld16le_v(r + 6) > items || bytes_ld16le_v(r + 6) > LIB_MAX_TRACKS)
            return LIB_E_WALK;
    }
    const volatile uint8_t *it = lr + 8u * l->n_lists;
    for (uint32_t i = 0; i < items; i += (i < 256u ? 1u : 64u))
        if (bytes_ld16le_v(it + 2u * i) >= l->n_tracks) return LIB_E_WALK;
    return LIB_OK;
}

/* ---------------------------------------------------------------- record and string access */
static void lib_track(const lib_t *l, uint32_t id, lib_track_t *o)
{
    const volatile uint8_t *r = l->img + l->off[LIB_S_TRACKS] + 16u * id;
    o->title = bytes_ld32le_v(r); o->file = bytes_ld32le_v(r + 4);
    o->secs = (uint16_t)bytes_ld16le_v(r + 8); o->tno = (uint16_t)bytes_ld16le_v(r + 10); o->album = (uint16_t)bytes_ld16le_v(r + 12);
    o->fmt = r[14]; o->flags = r[15];
}

/* The technical details of a track (tools/tau_details.py documents the record). Returns 0 when the index has no details. */
typedef struct { uint8_t codec, ch, bits, flags; uint32_t rate, size; uint16_t kbps, cover_kib; int16_t tg, ag; uint16_t tp, ap, delay, pad; uint32_t enc; } lib_det_t;
static int lib_details(const lib_t *l, uint32_t id, lib_det_t *o)
{
    if (!l->det_off || id >= l->n_tracks) return 0;
    const volatile uint8_t *r = l->img + l->det_off + 32u * id;
    o->codec = r[0]; o->ch = r[1]; o->bits = r[2]; o->flags = r[3];
    o->rate = bytes_ld32le_v(r + 4); o->size = bytes_ld32le_v(r + 8);
    o->kbps = (uint16_t)bytes_ld16le_v(r + 12); o->cover_kib = (uint16_t)bytes_ld16le_v(r + 14);
    o->tg = (int16_t)bytes_ld16le_v(r + 16); o->ag = (int16_t)bytes_ld16le_v(r + 18);
    o->tp = (uint16_t)bytes_ld16le_v(r + 20); o->ap = (uint16_t)bytes_ld16le_v(r + 22);
    o->delay = (uint16_t)bytes_ld16le_v(r + 24); o->pad = (uint16_t)bytes_ld16le_v(r + 26);
    o->enc = bytes_ld32le_v(r + 28);
    return 1;
}

/* Cue tracks and chapters (index version 2). A track with the LIB_TF_CUE flag plays from `start` to `end` samples of its file at the file's own rate (end 0 = the file end);
 * returns 0 for any other track. */
typedef struct { uint32_t start, end; } lib_cue_t;
static int lib_cue(const lib_t *l, uint32_t id, lib_cue_t *o)
{
    if (!l->mrk_off || id >= l->n_tracks || !(l->img[l->off[LIB_S_TRACKS] + 16u * id + 15u] & LIB_TF_CUE)) return 0;
    o->start = bytes_ld32le_v(l->img + l->mrk_off + 8u * id);
    o->end = bytes_ld32le_v(l->img + l->mrk_off + 8u * id + 4u);
    return 1;
}

/* A track with LIB_TF_CHAP: its chapters are `n` records from chapter index `first` (lib_chapter). Returns 0 for any other track. */
static int lib_chapters(const lib_t *l, uint32_t id, uint32_t *first, uint32_t *n)
{
    if (!l->mrk_off || id >= l->n_tracks || !(l->img[l->off[LIB_S_TRACKS] + 16u * id + 15u] & LIB_TF_CHAP)) return 0;
    *first = bytes_ld32le_v(l->img + l->mrk_off + 8u * id);
    *n = bytes_ld32le_v(l->img + l->mrk_off + 8u * id + 4u);
    return 1;
}

/* The MP3 seek table of a track (spec section 18): its entries (8 B each: byte offset, frame index) and their number; 0 when the track has none. Binary search of the directory. */
static uint32_t lib_seek_find(const lib_t *l, uint32_t id, const volatile uint8_t **ent)
{
    uint32_t lo = 0, hi = l->seek_nf;
    while (lo < hi) {
        const uint32_t m = (lo + hi) >> 1, t = bytes_ld16le_v(l->img + l->seek_dir + 8u * m);
        if (t == id) { *ent = l->img + l->seek_dir + 8u * l->seek_nf + 8u * bytes_ld32le_v(l->img + l->seek_dir + 8u * m + 4u); return bytes_ld16le_v(l->img + l->seek_dir + 8u * m + 2u); }
        if (t < id) lo = m + 1u; else hi = m;
    }
    return 0;
}

typedef struct { uint32_t start, title; } lib_chap_t;          /* start in samples at the file's rate; title is a string pool offset */
static void lib_chapter(const lib_t *l, uint32_t k, lib_chap_t *o)
{
    o->start = bytes_ld32le_v(l->img + l->chap_off + 8u * k);
    o->title = bytes_ld32le_v(l->img + l->chap_off + 8u * k + 4u);
}

static void lib_album(const lib_t *l, uint32_t id, lib_album_t *o)
{
    const volatile uint8_t *r = l->img + l->off[LIB_S_ALBUMS] + 20u * id;
    o->title = bytes_ld32le_v(r); o->dir = bytes_ld32le_v(r + 4);
    o->artist = (uint16_t)bytes_ld16le_v(r + 8); o->year = (uint16_t)bytes_ld16le_v(r + 10);
    o->first_track = (uint16_t)bytes_ld16le_v(r + 12); o->n_tracks = (uint16_t)bytes_ld16le_v(r + 14);
    o->art = (uint16_t)bytes_ld16le_v(r + 16); o->flags = (uint16_t)bytes_ld16le_v(r + 18);
}

static void lib_artist(const lib_t *l, uint32_t id, lib_artist_t *o)
{
    const volatile uint8_t *r = l->img + l->off[LIB_S_ARTISTS] + 8u * id;
    o->name = bytes_ld32le_v(r); o->first_album = (uint16_t)bytes_ld16le_v(r + 4); o->n_albums = (uint16_t)bytes_ld16le_v(r + 6);
}

static void lib_list(const lib_t *l, uint32_t id, lib_list_t *o)
{
    const volatile uint8_t *r = l->img + l->off[LIB_S_LISTS] + 8u * id;
    o->name = bytes_ld32le_v(r); o->first = (uint16_t)bytes_ld16le_v(r + 4); o->n = (uint16_t)bytes_ld16le_v(r + 6);
}

/* Track id of entry `k` of playlist `id` (k < its n). */
static uint32_t lib_list_item(const lib_t *l, uint32_t id, uint32_t k)
{
    lib_list_t p;
    lib_list(l, id, &p);
    return bytes_ld16le_v(l->img + l->off[LIB_S_LISTS] + 8u * l->n_lists + 2u * ((uint32_t)p.first + k));
}

/* Copies the string at pool offset `so` into dst (at most cap-1 bytes, always terminated). Returns its length. */
static uint32_t lib_str(const lib_t *l, uint32_t so, char *dst, uint32_t cap)
{
    const volatile uint8_t *p = l->img + l->off[LIB_S_STRINGS];
    uint32_t sl = l->len[LIB_S_STRINGS], n = 0;
    if (so >= sl || cap == 0u) { if (cap) dst[0] = 0; return 0; }
    while (so + n < sl && n + 1u < cap && p[so + n]) { dst[n] = (char)p[so + n]; n++; }
    dst[n] = 0;
    return n;
}

/* Builds root + dir + '/' + file into out (cap bytes). Returns the length, or 0 when it does not fit. */
static uint32_t lib_path(const lib_t *l, uint32_t id, char *out, uint32_t cap)
{
    lib_track_t t;
    lib_album_t a;
    lib_track(l, id, &t);
    lib_album(l, t.album, &a);
    uint32_t n = lib_str(l, l->root, out, cap);
    if (n + 1u >= cap) return 0;
    uint32_t d = lib_str(l, a.dir, out + n, cap - n);
    n += d;
    if (d) {
        if (n + 1u >= cap) return 0;
        out[n++] = '/';
    }
    uint32_t f = lib_str(l, t.file, out + n, cap - n);
    if (!f || n + f + 1u > cap) return 0;
    return n + f;
}

/* ---------------------------------------------------------------- ordering and jump tables */
static uint32_t lib_album_by_title(const lib_t *l, uint32_t pos)
{
    return bytes_ld16le_v(l->img + l->off[LIB_S_ALBUM_ORDER] + 2u * pos);
}
static uint32_t lib_track_by_title(const lib_t *l, uint32_t pos)
{
    return bytes_ld16le_v(l->img + l->off[LIB_S_TRACK_ORDER] + 2u * pos);
}

/* First position in `view` whose entry starts with `ch` (A-Z, case-insensitive) or, if none does, the next letter
 * that has entries; anything that is not a letter is the '#' group. Returns the count when past the last entry. */
static uint32_t lib_letter(const lib_t *l, uint32_t view, char ch)
{
    uint32_t c = 0;
    if (ch >= 'a' && ch <= 'z') c = (uint32_t)(ch - 'a') + 1u;
    else if (ch >= 'A' && ch <= 'Z') c = (uint32_t)(ch - 'A') + 1u;
    return bytes_ld16le_v(l->img + l->off[LIB_S_LETTERS] + 2u * (27u * view + c));
}

/* Letter jump from position `pos` of a view with `count` entries, using only the jump table (classes come from the
 * tool's sort keys, so "The Beta" is a B, exactly as it is sorted).
 * dir > 0: the first entry of the next non-empty letter group (unchanged if there is none).
 * dir < 0: the start of this group, or, if already there, the start of the previous non-empty group. */
static uint32_t lib_jump(const lib_t *l, uint32_t view, uint32_t count, uint32_t pos, int dir)
{
    const volatile uint8_t *t = l->img + l->off[LIB_S_LETTERS] + 2u * 27u * view;
    uint32_t cls = 26u;
    while (cls > 0u && bytes_ld16le_v(t + 2u * cls) > pos) cls--;         /* the group that holds pos */
    if (dir > 0) {
        for (uint32_t c = cls + 1u; c < 27u; c++) {
            uint32_t p = bytes_ld16le_v(t + 2u * c);
            if (p > pos && p < count) return p;
        }
        return pos;
    }
    uint32_t p0 = bytes_ld16le_v(t + 2u * cls);
    if (p0 < pos) return p0;
    for (uint32_t c = cls; c-- > 0; ) {
        uint32_t p = bytes_ld16le_v(t + 2u * c);
        if (p < pos) return p;
    }
    return pos;
}

/* ---------------------------------------------------------------- queue helpers (u16 track ids in `q`) */
static uint32_t lib_rng_next(uint32_t *s)
{
    uint32_t x = *s ? *s : 0x9E3779B9u;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    *s = x;
    return x;
}

/* The tracks of one album in play order. Returns the count. */
static uint32_t lib_queue_album(const lib_t *l, uint32_t album, volatile uint16_t *q)
{
    lib_album_t a;
    lib_album(l, album, &a);
    for (uint32_t i = 0; i < a.n_tracks; i++) q[i] = (uint16_t)(a.first_track + i);
    return a.n_tracks;
}

/* The tracks of one playlist in list order. Returns the count. */
static uint32_t lib_queue_list(const lib_t *l, uint32_t id, volatile uint16_t *q)
{
    lib_list_t p;
    lib_list(l, id, &p);
    for (uint32_t i = 0; i < p.n; i++) q[i] = (uint16_t)lib_list_item(l, id, i);
    return p.n;
}

/* Every track exactly once in a random order: Fisher-Yates (i from n-1 down, j = rand % (i+1)) with xorshift32.
 * tau_library tests reproduce this bit for bit. Returns n. */
static uint32_t lib_queue_shuffle_all(const lib_t *l, volatile uint16_t *q, uint32_t seed)
{
    uint32_t n = l->n_tracks;
    for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)i;
    for (uint32_t i = n; i > 1u; i--) {
        uint32_t j = lib_rng_next(&seed) % i;           /* 32-bit remainder: __umodsi3 is not needed on rv32im */
        uint16_t t = q[i - 1u]; q[i - 1u] = q[j]; q[j] = t;
    }
    return n;
}

#endif
