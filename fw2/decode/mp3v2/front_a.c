// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_a.c -- MP3 decoder v2, front end A (WP-13). See front_a.h for the interface and the handoff to WP-14/WP-15.
 * Own code (Tau Alpha), structured after lieff/minimp3 (CC0 1.0, third_party/minimp3/, courtesy credit): functions adapted from it are listed in
 * docs/specs/features/mera/MP3_V2_FRONT_A_NOTES.md. Unaligned-access audit: every load from stream data below is a single uint8_t load (the bit reader composes bytes); no pointer
 * to a wider type is ever formed from a byte pointer. */
#include "front_a.h"
#include "tables.h"
#include "spectrum.h"

/* ------------------------------------------------------------------------------------------------------------------ bit reader (minimp3: bs_init, get_bits) */
void mp3v2_bs_init(mp3v2_bs_t *bs, const uint8_t *data, uint32_t bytes)
{
    bs->buf = data; bs->pos = 0; bs->limit = bytes * 8u; bs->err = 0;
}

uint32_t mp3v2_bs_get(mp3v2_bs_t *bs, uint32_t n)
{
    uint32_t v = 0, pos = bs->pos;
    if (n == 0u) return 0;
    if (n > 32u || pos > bs->limit || n > bs->limit - pos) { bs->err = 1; bs->pos = bs->limit + 1u; return 0; }
    while (n) {
        uint32_t byte = bs->buf[pos >> 3], avail = 8u - (pos & 7u), take = n < avail ? n : avail;
        v = (v << take) | ((byte >> (avail - take)) & ((1u << take) - 1u));
        pos += take; n -= take;
    }
    bs->pos = pos;
    return v;
}

uint32_t mp3v2_bs_peek(const mp3v2_bs_t *bs, uint32_t n)
{
    uint32_t v = 0, pos = bs->pos, valid, left = n;
    if (n == 0u || n > 32u || pos >= bs->limit) return 0;
    valid = bs->limit - pos; if (valid > n) valid = n;
    while (left) {
        uint32_t byte = (pos < bs->limit) ? bs->buf[pos >> 3] : 0u, avail = 8u - (pos & 7u), take = left < avail ? left : avail;
        v = (v << take) | ((byte >> (avail - take)) & ((1u << take) - 1u));
        pos += take; left -= take;
    }
    return (v >> (n - valid)) << (n - valid);
}

void mp3v2_bs_skip(mp3v2_bs_t *bs, uint32_t n)
{
    if (bs->pos > bs->limit || n > bs->limit - bs->pos) { bs->err = 1; bs->pos = bs->limit + 1u; return; }
    bs->pos += n;
}

/* ------------------------------------------------------------------------------------------------------------------ header (minimp3: hdr_valid, hdr_compare, hdr_bitrate_kbps, hdr_sample_rate_hz, hdr_frame_samples, hdr_frame_bytes, hdr_padding) */
MP3V2_SMALL mp3v2_status_t mp3v2_hdr_parse(const uint8_t *p, mp3v2_hdr_t *h)
{
    uint32_t b1 = p[1], b2 = p[2], b3 = p[3], vcode, lcode, bi, ri, ver, kbps, rate, num;
    if (p[0] != 0xFFu) return MP3V2_ST_SYNC_BAD;
#if MP3V2_MPEG25
    if ((b1 & 0xE0u) != 0xE0u) return MP3V2_ST_SYNC_BAD;
#else
    if ((b1 & 0xF0u) != 0xF0u) return MP3V2_ST_SYNC_BAD;
#endif
    vcode = (b1 >> 3) & 3u; lcode = (b1 >> 1) & 3u; bi = b2 >> 4; ri = (b2 >> 2) & 3u;
    if (vcode == 1u || lcode == 0u || bi == 15u || ri == 3u) return MP3V2_ST_SYNC_BAD;
    ver = (vcode == 3u) ? (uint32_t)MP3V2_VER_MPEG1 : (vcode == 2u) ? (uint32_t)MP3V2_VER_MPEG2 : (uint32_t)MP3V2_VER_MPEG25;
#if !MP3V2_LSF
    if (ver != (uint32_t)MP3V2_VER_MPEG1) return MP3V2_ST_UNSUPPORTED;
#endif
    if (lcode != 1u || bi == 0u) return MP3V2_ST_UNSUPPORTED;      /* Layer II (2), Layer I (3), free format */
    kbps = mp3v2_bitrate_kbps[ver != 0u ? 1 : 0][bi];
    rate = mp3v2_sample_rate_hz[(ver == 0u ? 0u : ver == 1u ? 3u : 6u) + ri];
    num = (ver == 0u) ? 144000u : 72000u;
    h->rate_hz = rate;
    h->kbps = (uint16_t)kbps;
    h->padding = (uint8_t)((b2 >> 1) & 1u);
    h->frame_bytes = (uint16_t)(num * kbps / rate + h->padding);
    h->spf = (ver == 0u) ? 1152u : 576u;
    h->version = (uint8_t)ver;
    h->layer = 3;
    h->mode = (uint8_t)(b3 >> 6);
    h->mode_ext = (uint8_t)((b3 >> 4) & 3u);
    h->ch = (h->mode == MP3V2_MODE_MONO) ? 1u : 2u;
    h->crc = (uint8_t)(((b1 & 1u) == 0u) ? 1u : 0u);
    h->emphasis = (uint8_t)(b3 & 3u);
    h->side_bytes = (ver == 0u) ? (h->ch == 1u ? MP3V2_SIDE_MPEG1_MONO : MP3V2_SIDE_MPEG1_STEREO) : (h->ch == 1u ? MP3V2_SIDE_LSF_MONO : MP3V2_SIDE_LSF_STEREO);
    return MP3V2_ST_OK;
}

int mp3v2_hdr_same_stream(const uint8_t *a, const uint8_t *b)
{
    return b[0] == 0xFFu && ((b[1] ^ a[1]) & 0xFEu) == 0u && ((b[2] ^ a[2]) & 0x0Cu) == 0u;
}

uint32_t mp3v2_fa_rate_idx(const mp3v2_hdr_t *h)
{
    uint32_t base = (h->version == MP3V2_VER_MPEG1) ? 0u : (h->version == MP3V2_VER_MPEG2) ? 3u : 6u, k;
    for (k = 0; k < 3u; k++) if (mp3v2_sample_rate_hz[base + k] == h->rate_hz) return base + k;
    return base;
}

/* ------------------------------------------------------------------------------------------------------------------ side information (minimp3: L3_read_side_info) */
MP3V2_SMALL mp3v2_conceal_t mp3v2_fa_read_side_info(const uint8_t *si, const mp3v2_hdr_t *h, mp3v2_side_info_t *out)
{
    mp3v2_bs_t bs;
    uint32_t mpeg1 = (h->version == MP3V2_VER_MPEG1), nch = h->ch, ngr = mpeg1 ? 2u : 1u, gr, ch, b, k;
    uint8_t *z = (uint8_t *)out;
    for (k = 0; k < sizeof(*out); k++) z[k] = 0;
    mp3v2_bs_init(&bs, si, h->side_bytes);
    out->main_data_begin = (uint16_t)mp3v2_bs_get(&bs, mpeg1 ? 9u : 8u);
    out->private_bits = (uint8_t)mp3v2_bs_get(&bs, mpeg1 ? (nch == 1u ? 5u : 3u) : (nch == 1u ? 1u : 2u));
    if (mpeg1) for (ch = 0; ch < nch; ch++) for (b = 0; b < 4u; b++) out->scfsi[ch][b] = (uint8_t)mp3v2_bs_get(&bs, 1);
    for (gr = 0; gr < ngr; gr++) for (ch = 0; ch < nch; ch++) {
        mp3v2_gr_info_t *g = &out->gr[gr][ch];
        g->part2_3_length = (uint16_t)mp3v2_bs_get(&bs, 12);
        g->big_values = (uint16_t)mp3v2_bs_get(&bs, 9);
        g->global_gain = (uint16_t)mp3v2_bs_get(&bs, 8);
        g->scalefac_compress = (uint16_t)mp3v2_bs_get(&bs, mpeg1 ? 4u : 9u);
        if (g->big_values > 288u) return MP3V2_CONCEAL_SIDE_INFO;
        g->window_switching = (uint8_t)mp3v2_bs_get(&bs, 1);
        if (g->window_switching) {
            g->block_type = (uint8_t)mp3v2_bs_get(&bs, 2);
            if (g->block_type == 0u) return MP3V2_CONCEAL_SIDE_INFO;
            g->mixed_block = (uint8_t)mp3v2_bs_get(&bs, 1);
            g->table_select[0] = (uint8_t)mp3v2_bs_get(&bs, 5);
            g->table_select[1] = (uint8_t)mp3v2_bs_get(&bs, 5);
            for (k = 0; k < 3u; k++) g->subblock_gain[k] = (uint8_t)mp3v2_bs_get(&bs, 3);
        } else {
            for (k = 0; k < 3u; k++) g->table_select[k] = (uint8_t)mp3v2_bs_get(&bs, 5);
            g->region0_count = (uint8_t)mp3v2_bs_get(&bs, 4);
            g->region1_count = (uint8_t)mp3v2_bs_get(&bs, 3);
        }
        g->preflag = mpeg1 ? (uint8_t)mp3v2_bs_get(&bs, 1) : (uint8_t)(g->scalefac_compress >= 500u);
        g->scalefac_scale = (uint8_t)mp3v2_bs_get(&bs, 1);
        g->count1table_select = (uint8_t)mp3v2_bs_get(&bs, 1);
    }
    return bs.err ? MP3V2_CONCEAL_SIDE_INFO : MP3V2_CONCEAL_NONE;
}

/* ------------------------------------------------------------------------------------------------------------------ reservoir (minimp3: L3_save_reservoir, L3_restore_reservoir) */
static uint32_t res_cap(const mp3v2_hdr_t *h) { return h->version == MP3V2_VER_MPEG1 ? MP3V2_RESERVOIR_MPEG1 : MP3V2_RESERVOIR_LSF; }

int32_t mp3v2_fa_main_data_assemble(uint8_t *main_data, uint16_t res_bytes, uint16_t since_restart, const uint8_t *payload, uint32_t payload_bytes,
                                    uint32_t main_data_begin, uint32_t *start_bit, uint32_t *total_bytes)
{
    uint32_t i, avail = res_bytes < since_restart ? res_bytes : since_restart;
    *start_bit = 0; *total_bytes = res_bytes;
    if ((uint32_t)res_bytes + payload_bytes > MP3V2_MAIN_DATA_BYTES) return -1;
    for (i = 0; i < payload_bytes; i++) main_data[res_bytes + i] = payload[i];
    *total_bytes = res_bytes + payload_bytes;
    if (main_data_begin > avail) return 1;
    *start_bit = (res_bytes - main_data_begin) * 8u;
    return 0;
}

MP3V2_SMALL mp3v2_conceal_t mp3v2_fa_main_data_check(const mp3v2_side_info_t *si, const mp3v2_hdr_t *h, uint32_t start_bit, uint32_t total_bytes)
{
    uint32_t ngr = h->version == MP3V2_VER_MPEG1 ? 2u : 1u, g, c, sum = 0;
    for (g = 0; g < ngr; g++) for (c = 0; c < h->ch; c++) sum += si->gr[g][c].part2_3_length;
    return (start_bit + sum > total_bytes * 8u) ? MP3V2_CONCEAL_MAIN_DATA : MP3V2_CONCEAL_NONE;
}

void mp3v2_fa_reservoir_commit(uint8_t *main_data, uint16_t *res_bytes, uint16_t *since_restart, uint32_t total_bytes, uint32_t payload_bytes, const mp3v2_hdr_t *h)
{
    uint32_t cap = res_cap(h), keep = total_bytes < cap ? total_bytes : cap, i, s = (uint32_t)*since_restart + payload_bytes;
    for (i = 0; i < keep; i++) main_data[i] = main_data[total_bytes - keep + i];
    *res_bytes = (uint16_t)keep;
    *since_restart = (uint16_t)(s < cap ? s : cap);
}

void mp3v2_fa_reservoir_restart(uint16_t *res_bytes, uint16_t *since_restart) { *res_bytes = 0; *since_restart = 0; }

/* ------------------------------------------------------------------------------------------------------------------ band tables */
enum { KIND_LONG = 0, KIND_SHORT = 1, KIND_MIXED = 2 };
static uint32_t band_w(uint32_t ri, uint32_t kind, uint32_t i)
{
    if (kind == KIND_LONG) return mp3v2_sfb_long[ri][i];
    if (kind == KIND_SHORT) return mp3v2_sfb_short[ri][i / 3u];
    return mp3v2_sfb_mixed[ri][i];
}
static uint32_t sum_w(uint32_t ri, uint32_t kind, uint32_t n)
{
    uint32_t i, s = 0;
    for (i = 0; i < n; i++) s += band_w(ri, kind, i);
    return s;
}
static uint32_t kind_of(const mp3v2_fa_gr_t *p) { return p->n_long == 0u && p->n_short ? KIND_SHORT : (p->n_short ? KIND_MIXED : KIND_LONG); }

/* ------------------------------------------------------------------------------------------------------------------ granule geometry (minimp3: the region logic of L3_read_side_info and L3_huffman, as boundaries) */
mp3v2_conceal_t mp3v2_fa_plan_granule(const mp3v2_hdr_t *h, const mp3v2_gr_info_t *gi, uint32_t start_bit, mp3v2_fa_gr_t *p)
{
    uint32_t ri = mp3v2_fa_rate_idx(h), ws = gi->window_switching != 0u, bt = ws ? gi->block_type : 0u;
    uint32_t is_short = (ws && bt == MP3V2_BT_SHORT), mixed = is_short && gi->mixed_block != 0u, kind, e0, e1, k;
    p->flags = 0;
    p->rate_idx = (uint8_t)ri;
    p->block_type = (uint8_t)bt;
    p->mixed = (uint8_t)mixed;
    p->count1_table = gi->count1table_select;
    for (k = 0; k < 3u; k++) p->table_select[k] = gi->table_select[k];
#if !MP3V2_MIXED
    if (mixed) return MP3V2_CONCEAL_TOOL_OFF;
#endif
#if !MP3V2_INTENSITY
    if (MP3V2_FA_IS(h)) return MP3V2_CONCEAL_TOOL_OFF;
#endif
    if (start_bit + gi->part2_3_length > MP3V2_MAIN_DATA_BYTES * 8u) return MP3V2_CONCEAL_MAIN_DATA;
    p->start_bit = (uint16_t)start_bit;
    p->huff_bit = (uint16_t)start_bit;
    p->end_bit = (uint16_t)(start_bit + gi->part2_3_length);
    p->big_end = (uint16_t)(2u * gi->big_values);
    if (!is_short) { p->n_long = 22; p->n_short = 0; kind = KIND_LONG; }
    else if (!mixed) { p->n_long = 0; p->n_short = 39; kind = KIND_SHORT; }
    else { p->n_long = mp3v2_sfb_mixed_nlong[ri]; p->n_short = 30; kind = KIND_MIXED; }
    if (ws) {                                           /* window switching: region 0 is the first 8 entries (9 for plain short), region 1 the rest */
        e0 = sum_w(ri, kind, (kind == KIND_SHORT) ? 9u : 8u);
        e1 = 576;
    } else {
        uint32_t nb0 = (uint32_t)gi->region0_count + 1u, nb1 = nb0 + (uint32_t)gi->region1_count + 1u;
        if (nb1 > 22u) { p->flags |= MP3V2_FA_GR_REGION_CLAMPED; nb1 = 22u; }
        e0 = sum_w(ri, KIND_LONG, nb0);                 /* nb0 <= 16 */
        e1 = sum_w(ri, KIND_LONG, nb1);
    }
    p->region1 = (uint16_t)e0;
    p->region2 = (uint16_t)e1;
    return MP3V2_CONCEAL_NONE;
}

/* ------------------------------------------------------------------------------------------------------------------ scale factors (minimp3: L3_read_scalefactors, L3_decode_scalefactors) */
mp3v2_conceal_t mp3v2_fa_read_scalefactors(mp3v2_bs_t *bs, const mp3v2_hdr_t *h, const mp3v2_gr_info_t *gi, const uint8_t *scfsi, uint32_t ch, uint8_t *scf, uint8_t *ist,
                                           mp3v2_fa_gr_t *p)
{
    uint8_t slen[4];
    const uint8_t *cnt;
    uint32_t typ = (p->n_short == 0u) ? 0u : (p->n_long ? 1u : 2u), lsf = (h->version != MP3V2_VER_MPEG1), g, k, vi = 0, bits, sfc;
    uint32_t use_scfsi = (scfsi != 0 && !lsf && typ == 0u);
    uint8_t tmp[40];
    if (!lsf) {
        sfc = gi->scalefac_compress;
        slen[0] = slen[1] = mp3v2_slen1[sfc]; slen[2] = slen[3] = mp3v2_slen2[sfc];
        cnt = &mp3v2_lsf_partitions[typ][0];
    } else {
        uint32_t isr = (MP3V2_FA_IS(h) && ch == 1u) ? 1u : 0u, r = 0, row, mp, v = (uint32_t)gi->scalefac_compress >> isr, i;
        for (;;) {
            row = isr * 3u + r; mp = 1;
            for (i = 0; i < 4u; i++) mp *= mp3v2_lsf_mod[row][i];
            if (v < mp || r >= 2u) break;
            v -= mp; r++;
        }
        mp = 1;
        for (i = 4; i-- > 0;) { slen[i] = (uint8_t)(v / mp % mp3v2_lsf_mod[row][i]); mp *= mp3v2_lsf_mod[row][i]; }
        cnt = &mp3v2_lsf_partitions[typ][(isr * 3u + r + 1u) * 4u];
    }
    for (k = 0; k < 40u; k++) tmp[k] = 0;
    for (g = 0; g < 4u && cnt[g]; g++) {
        uint32_t c = cnt[g];
        bits = slen[g];
        if (use_scfsi && scfsi[g]) {
            for (k = 0; k < c; k++) tmp[vi + k] = scf[vi + k];
        } else if (bits) {
            for (k = 0; k < c; k++) {
                uint32_t s = mp3v2_bs_get(bs, bits);
                scf[vi + k] = (uint8_t)s;
                tmp[vi + k] = (uint8_t)((lsf && s == (1u << bits) - 1u) ? MP3V2_FA_IST_ILLEGAL : s);
            }
        } else {
            for (k = 0; k < c; k++) scf[vi + k] = 0;
        }
        vi += c;
    }
    scf[vi] = scf[vi + 1] = scf[vi + 2] = 0;
    if (ist) for (k = 0; k < 40u; k++) ist[k] = tmp[k];
    p->huff_bit = (uint16_t)(bs->pos > 0xFFFFu ? 0xFFFFu : bs->pos);
    return (bs->err || bs->pos > p->end_bit) ? MP3V2_CONCEAL_SCALEFAC : MP3V2_CONCEAL_NONE;
}

/* ------------------------------------------------------------------------------------------------------------------ band layout and exponents (minimp3: the tail of L3_decode_scalefactors, in integer form) */
MP3V2_SMALL void mp3v2_fa_bands(const mp3v2_gr_info_t *gi, const mp3v2_fa_gr_t *p, const uint8_t *scf, mp3v2_fa_bands_t *b)
{
    uint32_t n = (uint32_t)p->n_long + p->n_short, kind = kind_of(p), i, sh = gi->scalefac_scale ? 2u : 1u;
    int32_t base = (int32_t)gi->global_gain - 210;
    for (i = 0; i < MP3V2_FA_MAX_BANDS; i++) { b->e4[i] = 0; b->width[i] = 0; }
    b->n = (uint8_t)n;
    for (i = 0; i < n; i++) {
        int32_t e;
        uint32_t v = scf[i];
        if (i >= p->n_long && p->n_short) e = base - 8 * (int32_t)gi->subblock_gain[(i - p->n_long) % 3u] - (int32_t)(v << sh);
        else {
            if (gi->preflag && !p->n_short && i >= 11u && i <= 20u) v += mp3v2_pretab[i];
            e = base - (int32_t)(v << sh);
        }
        b->e4[i] = (int16_t)e;
        b->width[i] = (uint8_t)band_w(p->rate_idx, kind, i);
    }
}
