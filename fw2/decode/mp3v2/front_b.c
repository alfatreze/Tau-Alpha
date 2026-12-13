// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_b.c -- MP3 decoder v2, front end B (WP-14): Huffman decoding fused with requantisation. See front_b.h for the interface, the handoff to WP-15 and the
 * bit-budget rules. Own code (Tau Alpha), structured after lieff/minimp3's L3_huffman (CC0 1.0, third_party/minimp3/, courtesy credit); adapted functions are listed in
 * docs/specs/features/mera/MP3_V2_FRONT_B_NOTES.md. The requantiser is WP-12's method (tools/mp3v2/fixed_model.c, formats doc 3.2) written with 32/64-bit integers only; it is bit-exact
 * with that model (exhaustive test).
 * Unaligned-access audit: every load from stream data is a single uint8_t load; no pointer to a wider type is formed from a byte pointer. */
#include "front_b.h"
#include "tables.h"

#ifdef MP3V2_FB_TRACE
int16_t mp3v2_fb_trace_q[576];
#define FB_TRACE(i, v) (mp3v2_fb_trace_q[(i)] = (int16_t)(v))
#else
#define FB_TRACE(i, v) ((void)0)
#endif

/* ------------------------------------------------------------------------------------------------------------------ requantisation (WP-12) */
/* 2^(r/3) in Q30, r = 0, 1, 2: the escape exponent thirds (new table of WP-12, 12 bytes, from the formula; checked by the host test) */
static const uint32_t fb_c3[3] = { 1073741824u, 1352829926u, 1704458901u };
static const uint8_t fb_mod3[8] = { 0, 1, 2, 0, 1, 2, 0, 1 };   /* s mod 3 for s = 0..7 */
static const uint8_t fb_div3[8] = { 0, 0, 0, 1, 1, 1, 2, 2 };   /* s div 3 for s = 0..7 */

void mp3v2_fb_band_scale(int32_t e4, uint32_t g15, mp3v2_fb_bsc_t *s)
{
    /* e' = ceil(E4 / 4) (arithmetic shift of a negative number: floor, as on every rv32/host compiler), k = 4 e' - E4 in 0..3 */
    int32_t ep = (e4 + 3) >> 2, n = 0;
    uint32_t k = (uint32_t)(4 * ep - e4);
    uint64_t P, m;
    if (g15 == 0u) g15 = 1u;
    if (g15 > 32768u) g15 = 32768u;
    P = (uint64_t)mp3v2_expfrac_q30[k] * g15;               /* Q45 */
    while (P < ((uint64_t)1 << 45)) { P <<= 1; n++; }        /* at most 17 shifts (expfrac >= 2^28.4, g15 >= 1) */
    m = (P + ((uint64_t)1 << 14)) >> 15;                     /* Q30 mantissa in [2^30, 2^31] */
    if (m >= ((uint64_t)1 << 31)) { m >>= 1; n--; }
    s->m = (uint32_t)m; s->e = ep - n;
}

void mp3v2_fb_band_scale_unity(int32_t e4, mp3v2_fb_bsc_t *s)
{
    int32_t ep = (e4 + 3) >> 2;
    uint32_t k = (uint32_t)(4 * ep - e4);
    s->m = k ? mp3v2_expfrac_q30[k] << 1 : mp3v2_expfrac_q30[0];
    s->e = k ? ep - 1 : ep;
}

/* A band scale prepared for the per-value path. value = round(B m 2^-sh) with B = pow43[q] (Q22) and sh = 24 - e (30 + 22 - 28 - e):
 *   mode 0  sh >= 33 (the usual band): value = (mulhu(B, m) + 2^(t-1)) >> t, t = sh - 32. Exact: the rounding constant has no bits below 2^32, so the low word of the product
 *           cannot change the floor. One mulhu, no 64-bit shift, and the value is always below 2^31 (no saturation possible). sh >= 64 gives mq = 0 (the value rounds to 0).
 *   mode 1  1 <= sh <= 32 (loud bands): the product as two words, rounding added with a carry, shifted by sh; saturation when the value reaches 2^31.
 *   mode 2  sh <= 0 (E4 far beyond any legal stream): every nonzero value saturates.
 * m and e stay for the escape values (|q| > 128), whose exponent differs. */
typedef struct { uint32_t m, mq, add, t, rl; int32_t e, sh; uint32_t mode; } fb_bq_t;

static void fb_bq_init(fb_bq_t *b, uint32_t m, int32_t e)
{
    int32_t sh = 24 - e;
    b->m = m; b->e = e; b->sh = sh; b->mq = m; b->add = 0u; b->t = 1u; b->rl = 0u;
    if (sh >= 64) { b->mode = 0u; b->mq = 0u; }
    else if (sh >= 33) { b->mode = 0u; b->t = (uint32_t)sh - 32u; b->add = 1u << (b->t - 1u); }
    else if (sh >= 1) { b->mode = 1u; b->rl = 1u << (sh - 1); }
    else b->mode = 2u;
}

/* modes 1 and 2 for a table value B (|q| <= 128) */
static uint32_t fb_mag_lo(uint32_t B, const fb_bq_t *s, uint32_t *sat)
{
    uint64_t pq;
    uint32_t lo, hi, lo2, hi2;
    int32_t sh = s->sh;
    if (s->mode == 2u) { if (B) { (*sat)++; return MP3V2_QMAX; } return 0u; }
    pq = (uint64_t)B * s->mq;
    lo = (uint32_t)pq; hi = (uint32_t)(pq >> 32);
    lo2 = lo + s->rl; hi2 = hi + (lo2 < lo ? 1u : 0u);       /* + 2^(sh-1) */
    if (sh == 32) {
        if (hi2 > (uint32_t)MP3V2_QMAX) { (*sat)++; return MP3V2_QMAX; }
        return hi2;
    }
    if (hi2 >= (1u << (sh - 1))) { (*sat)++; return MP3V2_QMAX; }   /* the value reaches 2^31 */
    return (hi2 << (32 - sh)) | (lo2 >> sh);
}

/* |q| >= 129 (escape values only): cubic Newton interpolation on the pow43 table, then the exponent thirds; WP-12's method, see the formats doc 3.2 */
MP3V2_SMALL static uint32_t fb_mag_esc(uint32_t q, const fb_bq_t *bq, uint32_t *sat)
{
    uint32_t s, j, b, S;
    int64_t T0, D1, D2, D3, tn, A, C, N;
    uint64_t g, pq, v;
    int32_t sh;
    if (q > 16383u) q = 16383u;                              /* beyond the legal 8206: keeps the nodes inside the table */
    s = q < 256u ? 1u : q < 512u ? 2u : q < 1024u ? 3u : q < 2048u ? 4u : q < 4096u ? 5u : q < 8192u ? 6u : 7u;
    j = q >> s;                                              /* 64..127 */
    b = (j == 127u) ? 125u : j - 1u;                         /* cubic Newton nodes b..b+3, all inside 0..128 */
    S = 1u << s;
    T0 = (int64_t)mp3v2_pow43[b];
    D1 = (int64_t)mp3v2_pow43[b + 1u] - T0;
    D2 = (int64_t)mp3v2_pow43[b + 2u] - 2 * (int64_t)mp3v2_pow43[b + 1u] + T0;
    D3 = (int64_t)mp3v2_pow43[b + 3u] - 3 * (int64_t)mp3v2_pow43[b + 2u] + 3 * (int64_t)mp3v2_pow43[b + 1u] - T0;
    tn = (int64_t)(q - (b << s));
    /* g = [2 T0 S^3 + 2 t D1 S^2 + t (t-S) D2 S + (t (t-S) (t-2S) D3 / 3)] / 2^(3s+1); the 1/3 is a constant multiply (21845 / 65536) */
    A = 2 * T0 * (int64_t)S * S * S + 2 * tn * D1 * (int64_t)S * S + tn * (tn - (int64_t)S) * D2 * (int64_t)S;
    C = tn * (tn - (int64_t)S) * (tn - 2 * (int64_t)S) * D3;
    N = A + ((C * 21845 + ((int64_t)1 << 15)) >> 16);
    g = (uint64_t)((N + ((int64_t)1 << (3u * s))) >> (3u * s + 1u));
    g = (g * fb_c3[fb_mod3[s]] + ((uint64_t)1 << 30)) >> 31;   /* Q21 */
    pq = g * bq->m;
    sh = 23 - bq->e - (int32_t)s - (int32_t)fb_div3[s];      /* 30 + 21 - 28 - (e + s + s div 3) */
    if (sh <= 0) { (*sat)++; return MP3V2_QMAX; }            /* pq >= 2^51: every such value is far beyond Q4.28 */
    if (sh >= 64) return 0u;                                 /* pq < 2^63: rounds to zero */
    v = (pq + ((uint64_t)1 << (sh - 1))) >> sh;
    if (v > (uint64_t)MP3V2_QMAX) { (*sat)++; return MP3V2_QMAX; }
    return (uint32_t)v;
}

/* magnitude of |q| >= 1 under the prepared band scale, saturated at MP3V2_QMAX and counted */
static inline uint32_t fb_mag(uint32_t q, const fb_bq_t *s, uint32_t *sat)
{
    if (q <= 128u) {
        uint32_t B = mp3v2_pow43[q];
        if (s->mode == 0u) return ((uint32_t)(((uint64_t)B * s->mq) >> 32) + s->add) >> s->t;
        return fb_mag_lo(B, s, sat);
    }
    return fb_mag_esc(q, s, sat);
}

/* the same with the band fields held in locals (md, mq, ad, tt): the stores to xr[] may alias the band struct, so the compiler cannot hoist them itself */
#define FB_MAG(q, bq, sat_) ((q) <= 128u ? (md == 0u ? ((uint32_t)(((uint64_t)mp3v2_pow43[q] * mq) >> 32) + ad) >> tt : fb_mag_lo(mp3v2_pow43[q], (bq), &(sat_))) \
                                           : fb_mag_esc((q), (bq), &(sat_)))

uint32_t mp3v2_fb_requant(uint32_t q, const mp3v2_fb_bsc_t *s, uint32_t *sat)
{
    fb_bq_t b;
    if (q == 0u) return 0u;
    fb_bq_init(&b, s->m, s->e);
    return fb_mag(q, &b, sat);
}

/* ------------------------------------------------------------------------------------------------------------------ bit cache (minimp3: the bs_cache of L3_huffman) */
/* 32-bit MSB-aligned cache refilled from single bytes; bytes at or past nlim read as zero. After REFILL at least 25 bits are valid. The macros work on the surrounding locals
 * cache, nb (valid bits), bi (next byte index), buf, nlim. */
typedef struct { const uint8_t *buf; uint32_t cache, nb, bi, nlim; } fb_rd_t;

#define REFILL() do {         if (nb <= 24u) {             if (bi + 4u <= nlim) { do { cache |= (uint32_t)buf[bi] << (24u - nb); bi++; nb += 8u; } while (nb <= 24u); }             else { do { uint32_t by_ = bi < nlim ? (uint32_t)buf[bi] : 0u; cache |= by_ << (24u - nb); bi++; nb += 8u; } while (nb <= 24u); }         }     } while (0)
#define EAT(n)  do { cache <<= (n); nb -= (n); } while (0)
#define POS()   ((bi << 3) - nb)

/* ------------------------------------------------------------------------------------------------------------------ interface-order bound for the back end */
static uint32_t fb_nz_interface(const mp3v2_fa_gr_t *p, const mp3v2_fa_bands_t *b, uint32_t nzc)
{
    uint32_t last, acc = 0, i, ri, band, end, j;
    if (nzc == 0u || p->block_type != MP3V2_BT_SHORT) return nzc;
    ri = p->rate_idx > 8u ? 8u : p->rate_idx;
    if (p->mixed && ri == 8u) return nzc <= 48u ? nzc : 576u;   /* the irregular 8 kHz mixed row: stay conservative */
    last = nzc - 1u;
    for (i = 0; i < b->n; i++) { acc += b->width[i]; if (last < acc) break; }
    if (i < p->n_long) return nzc;                           /* long part of a mixed block: coded == interface */
    band = ((i - p->n_long) * 171u >> 9) + (p->mixed ? 3u : 0u);   /* (i - n_long) div 3: exact for 0..38 */
    if (band > 12u) band = 12u;
    for (end = 0, j = 0; j <= band; j++) end += mp3v2_sfb_short[ri][j];
    end *= 3u;
    return end > 576u ? 576u : end;
}

/* ------------------------------------------------------------------------------------------------------------------ big-values pairs (minimp3: the pair loops of L3_huffman) */
/* npairs pairs of selector sel starting at line ln, all under one band scale. Returns 1 when a pair ended past end_bit (overrun). */
static inline __attribute__((always_inline)) uint32_t fb_pairs_x(fb_rd_t *rd, uint32_t sel, const fb_bq_t *bq, uint32_t npairs, uint32_t ln, int32_t *xr, uint32_t end_bit, uint32_t *sat_out, uint32_t *nzc, const uint32_t md)
{
    const uint16_t *tab = mp3v2_huff_tab + mp3v2_huff_base[sel];
    uint32_t w1 = mp3v2_huff_w1[sel], lb = mp3v2_huff_linbits[sel], k;
    uint32_t cache = rd->cache, nb = rd->nb, bi = rd->bi, nlim = rd->nlim, sat = 0u, nz = *nzc, over = 0u;
    const uint8_t *buf = rd->buf;
    const uint32_t mq = bq->mq, ad = bq->add, tt = bq->t;
    if (w1 == 0u) {                                          /* selectors 0, 4, 14: the empty table, no bits */
        for (k = 0; k < 2u * npairs; k++) { xr[ln + k] = 0; FB_TRACE(ln + k, 0); }
        return 0;
    }
    if (lb == 0u) {                                          /* no escapes: code (<= 19 bits) and two signs fit one refill */
        for (; npairs; npairs--, ln += 2u) {
            uint32_t w = w1, x, y, neg; int32_t ent;
            int32_t vx = 0, vy = 0;
            REFILL();
            ent = (int16_t)tab[cache >> (32u - w)];
            while (ent < 0) {                          /* pointer entry: second level */
                EAT(w);
                w = (((uint32_t)ent >> 12) & 7u) + 1u;
                ent = (int16_t)tab[((uint32_t)ent & 0xFFFu) + (cache >> (32u - w))];
            }
            EAT((uint32_t)ent >> 8);
            x = ((uint32_t)ent >> 4) & 15u; y = (uint32_t)ent & 15u;
            if (x) {
                uint32_t mag = FB_MAG(x, bq, sat);
                neg = (uint32_t)((int32_t)cache >> 31); EAT(1u);
                vx = (int32_t)((mag ^ neg) - neg);
                FB_TRACE(ln, neg ? -(int32_t)x : (int32_t)x);
                nz = ln + 1u;
            } else FB_TRACE(ln, 0);
            if (y) {
                uint32_t mag = FB_MAG(y, bq, sat);
                neg = (uint32_t)((int32_t)cache >> 31); EAT(1u);
                vy = (int32_t)((mag ^ neg) - neg);
                FB_TRACE(ln + 1u, neg ? -(int32_t)y : (int32_t)y);
                nz = ln + 2u;
            } else FB_TRACE(ln + 1u, 0);
            xr[ln] = vx; xr[ln + 1u] = vy;
        }
    } else {
        for (; npairs; npairs--, ln += 2u) {
            uint32_t w = w1, x, y, neg; int32_t ent;
            int32_t vx = 0, vy = 0;
            REFILL();
            ent = (int16_t)tab[cache >> (32u - w)];
            while (ent < 0) {
                EAT(w);
                w = (((uint32_t)ent >> 12) & 7u) + 1u;
                ent = (int16_t)tab[((uint32_t)ent & 0xFFFu) + (cache >> (32u - w))];
            }
            EAT((uint32_t)ent >> 8);
            x = ((uint32_t)ent >> 4) & 15u; y = (uint32_t)ent & 15u;
            REFILL();                                        /* >= 25 bits: linbits (<= 13) and a sign of the first value */
            if (x) {
                if (x == 15u) { x += cache >> (32u - lb); EAT(lb); }
                neg = (uint32_t)((int32_t)cache >> 31); EAT(1u);
                { uint32_t mag = FB_MAG(x, bq, sat); vx = (int32_t)((mag ^ neg) - neg); }
                FB_TRACE(ln, neg ? -(int32_t)x : (int32_t)x);
                nz = ln + 1u;
            } else FB_TRACE(ln, 0);
            REFILL();
            if (y) {
                if (y == 15u) { y += cache >> (32u - lb); EAT(lb); }
                neg = (uint32_t)((int32_t)cache >> 31); EAT(1u);
                { uint32_t mag = FB_MAG(y, bq, sat); vy = (int32_t)((mag ^ neg) - neg); }
                FB_TRACE(ln + 1u, neg ? -(int32_t)y : (int32_t)y);
                nz = ln + 2u;
            } else FB_TRACE(ln + 1u, 0);
            xr[ln] = vx; xr[ln + 1u] = vy;
        }
    }
    over = POS() > end_bit;      /* bits are only ever consumed, so the end of the run is past end_bit iff some pair of it ended past it (the caller then discards the granule) */
    rd->cache = cache; rd->nb = nb; rd->bi = bi;
    *sat_out += sat; *nzc = nz;
    return over;
}

/* band scale mode 0 (every usual band): the hot loop with no mode test and no mode 1/2 code; modes 1 and 2 (loud bands, E4 beyond any normal stream) take the same loop compiled -Os with the test in it */
static inline __attribute__((always_inline)) uint32_t fb_pairs0(fb_rd_t *rd, uint32_t sel, const fb_bq_t *bq, uint32_t npairs, uint32_t ln, int32_t *xr, uint32_t end_bit, uint32_t *sat_out, uint32_t *nzc)
{ return fb_pairs_x(rd, sel, bq, npairs, ln, xr, end_bit, sat_out, nzc, 0u); }
MP3V2_SMALL __attribute__((noinline)) static uint32_t fb_pairs_lo(fb_rd_t *rd, uint32_t sel, const fb_bq_t *bq, uint32_t npairs, uint32_t ln, int32_t *xr, uint32_t end_bit, uint32_t *sat_out, uint32_t *nzc)
{ return fb_pairs_x(rd, sel, bq, npairs, ln, xr, end_bit, sat_out, nzc, bq->mode); }

/* ------------------------------------------------------------------------------------------------------------------ the decoder */
mp3v2_conceal_t mp3v2_fb_decode(const uint8_t *main_data, uint32_t main_bytes, const mp3v2_fa_gr_t *p, const mp3v2_fa_bands_t *b, uint32_t ms, uint32_t pregain_q15,
                                int32_t *xr, mp3v2_fb_result_t *r)
{
    fb_bq_t sc;                                              /* the band scale of entry sc_ei only: built when the decode reaches the entry, not for all 39 up front */
    uint32_t sc_ei = 0xFFFFu;
    fb_rd_t rd;
    uint32_t sat = 0u, nzc = 0u, ln = 0u, flags = 0u, end_bit = p->end_bit, big_end = p->big_end, nent = b->n, ei = 0u, i, edges[4], reg;
    uint32_t ended = 0u, stop = 0u, unity = pregain_q15 >= 32768u, nbytes;
    uint32_t pshort = p->block_type == MP3V2_BT_SHORT && p->n_long == 0u, wi = 0u;   /* pure short: entry ei is window ei mod 3 (wi), the per-window bounds below */
    int8_t nze[3] = { -1, -1, -1 };
    int32_t left = 0;

    if (nent > MP3V2_FA_MAX_BANDS) nent = MP3V2_FA_MAX_BANDS;
#define FB_SCALE(e_) do { if (sc_ei != (e_)) { int32_t e4_ = (int32_t)b->e4[(e_)] - (ms ? 2 : 0); mp3v2_fb_bsc_t s_; \
        if (unity) mp3v2_fb_band_scale_unity(e4_, &s_); else mp3v2_fb_band_scale(e4_, pregain_q15, &s_); \
        fb_bq_init(&sc, s_.m, s_.e); sc_ei = (e_); } } while (0)
    if (big_end > 576u) big_end = 576u;
    big_end &= ~1u;
    if (nent) left = (int32_t)b->width[0]; else ended = 1u;
#ifdef MP3V2_FB_TRACE
    for (i = 0; i < 576u; i++) mp3v2_fb_trace_q[i] = 0;
#endif

    /* the bit cache: bytes below min(main_bytes, ceil(end_bit / 8)) only */
    nbytes = (end_bit + 7u) >> 3;
    if (nbytes > main_bytes) nbytes = main_bytes;
    rd.buf = main_data; rd.cache = 0u; rd.nb = 0u; rd.bi = (uint32_t)p->huff_bit >> 3; rd.nlim = nbytes;
    if (p->huff_bit > end_bit) goto overrun;                 /* the scale factors already used more than part2_3_length */
    {
        uint32_t cache = rd.cache, nb = rd.nb, bi = rd.bi, nlim = rd.nlim; const uint8_t *buf = rd.buf;
        REFILL();
        EAT((uint32_t)p->huff_bit & 7u);
        rd.cache = cache; rd.nb = nb; rd.bi = bi;
    }

    /* region edges in lines: [0, r1) selector 0, [r1, r2) selector 1, [r2, big_end) selector 2 (the plan clamps; clamp again, never trust the struct) */
    edges[0] = 0u;
    edges[1] = p->region1 < big_end ? p->region1 : big_end;
    edges[2] = p->region2 < big_end ? p->region2 : big_end;
    if (edges[2] < edges[1]) edges[2] = edges[1];
    edges[3] = big_end;
    for (reg = 0; reg < 3u && !stop; reg++) {
        uint32_t sel = (uint32_t)p->table_select[reg] & 31u, bnd = edges[reg + 1u];
        while (ln < bnd) {
            uint32_t lines, np;
            if (ended) { flags |= MP3V2_FB_F_BANDS_END; stop = 1u; break; }
            lines = (uint32_t)left < bnd - ln ? (uint32_t)left : bnd - ln;
            np = (lines + 1u) >> 1;
            {
                uint32_t nz0 = nzc;
                FB_SCALE(ei);
                if ((sc.mode == 0u ? fb_pairs0(&rd, sel, &sc, np, ln, xr, end_bit, &sat, &nzc) : fb_pairs_lo(&rd, sel, &sc, np, ln, xr, end_bit, &sat, &nzc))) goto overrun;
                if (nzc != nz0 && pshort) nze[wi] = (int8_t)ei;  /* the run lies in entry ei (short widths are even, so no pair straddles two entries) */
            }
            ln += 2u * np; left -= (int32_t)(2u * np);
            while (left <= 0 && !ended) { ei++; if (++wi == 3u) wi = 0u; if (ei >= nent) ended = 1u; else left += (int32_t)b->width[ei]; }
        }
    }

    /* count1 quadruples (minimp3: the last loop of L3_huffman), table A (6 bit index) or B (4 bit index) */
    {
        uint32_t cache = rd.cache, nb = rd.nb, bi = rd.bi, nlim = rd.nlim; const uint8_t *buf = rd.buf;
        if (!stop) {
            const uint8_t *c1 = p->count1_table ? mp3v2_count1_b : mp3v2_count1_a;
            uint32_t cshift = p->count1_table ? 28u : 26u, one_ei = 0xFFFFu, one = 0u, one_sat = 0u;
            while (ln + 4u <= 576u) {
                uint32_t pos = POS(), ent, n, nsg, j;
                if (pos >= end_bit) break;
                if (ended) { flags |= MP3V2_FB_F_BANDS_END; break; }
                REFILL();
                ent = c1[cache >> cshift];
                n = ent >> 4;
                nsg = ((ent >> 3) & 1u) + ((ent >> 2) & 1u) + ((ent >> 1) & 1u) + (ent & 1u);
                if (pos + n + nsg > end_bit) { flags |= MP3V2_FB_F_COUNT1_TRUNC; break; }   /* the quadruple straddles part2_3_length: dropped, decoding stops */
                EAT(n);
                for (j = 0; j < 4u; j++) {
                    if ((ent >> (3u - j)) & 1u) {
                        uint32_t neg = (uint32_t)((int32_t)cache >> 31);
                        EAT(1u);
                        if (one_ei != ei) { uint32_t s0 = 0u; FB_SCALE(ei); one = fb_mag(1u, &sc, &s0); one_sat = s0; one_ei = ei; }
                        sat += one_sat;
                        xr[ln + j] = (int32_t)((one ^ neg) - neg);
                        FB_TRACE(ln + j, neg ? -1 : 1);
                        nzc = ln + j + 1u;
                        if (pshort) nze[wi] = (int8_t)ei;
                    } else xr[ln + j] = 0;
                    if (--left <= 0 && !ended) { ei++; if (++wi == 3u) wi = 0u; if (ei >= nent) { ended = 1u; ei = nent - 1u; } else left += (int32_t)b->width[ei]; }
                }
                ln += 4u;
            }
        }
        r->end_pos = POS();                                  /* a dropped count1 quadruple was looked at, not eaten */
    }

    /* rzero: everything from here on is zero (ln is even; 576 - ln is even) */
    r->lines_dec = (uint16_t)ln;
    for (i = ln; i + 4u <= 576u; i += 4u) { xr[i] = 0; xr[i + 1u] = 0; xr[i + 2u] = 0; xr[i + 3u] = 0; }
    for (; i < 576u; i++) xr[i] = 0;
    r->bits_left = (uint16_t)(end_bit - r->end_pos);
    if (r->bits_left) flags |= MP3V2_FB_F_LEFTOVER;
    if (sat) flags |= MP3V2_FB_F_SATURATED;
    r->nz_coded = (uint16_t)nzc;
    r->nz_lines = (uint16_t)fb_nz_interface(p, b, nzc);
    r->sat = (uint16_t)(sat > 0xFFFFu ? 0xFFFFu : sat);
    r->flags = (uint16_t)flags;
    r->nz_ent[0] = nze[0]; r->nz_ent[1] = nze[1]; r->nz_ent[2] = nze[2]; r->nz_ent_ok = (uint8_t)pshort;
    return MP3V2_CONCEAL_NONE;

#undef FB_SCALE
overrun:
    for (i = 0; i < 576u; i++) xr[i] = 0;
#ifdef MP3V2_FB_TRACE
    for (i = 0; i < 576u; i++) mp3v2_fb_trace_q[i] = 0;
#endif
    r->nz_coded = 0u; r->nz_lines = 0u; r->sat = 0u; r->flags = (uint16_t)(flags | MP3V2_FB_F_OVERRUN); r->lines_dec = 0u; r->bits_left = 0u; r->end_pos = end_bit;
    r->nz_ent[0] = r->nz_ent[1] = r->nz_ent[2] = -1; r->nz_ent_ok = 0u;
    return MP3V2_CONCEAL_HUFFMAN;
}
