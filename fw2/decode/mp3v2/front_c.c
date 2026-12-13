// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_c.c -- MP3 decoder v2, front end C (WP-15): stereo processing, short-block reorder, spectrum metadata. See front_c.h for the interface and the rules.
 * Own code (Tau Alpha), structured after lieff/minimp3's stereo and reorder functions (CC0 1.0, third_party/minimp3/, courtesy credit); the adapted functions are listed in
 * docs/specs/features/mera/MP3_V2_FRONT_C_NOTES.md. The arithmetic is WP-12's (tools/mp3v2/fixed_model.c, formats doc 3.4).
 * No stream data is read here (every input is a decoded line), so there is no unaligned-access question; no division, no float, no libgcc call. */
#include "front_c.h"
#include "tables.h"

#define FC_QMAX 0x7FFFFFFF

#if MP3V2_INTENSITY                /* the intensity tables (a build with the tool compiled out has none: -Wunused-const-variable) */
/* sqrt 2 x the pan factors, Q30 (MS + intensity: the left value carries the folded 1/sqrt 2, so the factors are multiplied by sqrt 2); is_pos 0..6, (left, right); from the formula
 * round(2^30 sqrt 2 tan(p pi/12)/(1+tan)) etc. (checked by the host test) */
static const uint32_t fc_pan_ms_q30[14] = {
    0u, 1518500250u, 320896861u, 1197603389u, 555809667u, 962690583u, 759250125u, 759250125u, 962690583u, 555809667u, 1197603389u, 320896861u, 1518500250u, 0u,
};
/* LSF: sqrt 2 x 2^(-r/4), r = 0..3, Q30 (the non-MS factors are mp3v2_expfrac_q30) */
static const uint32_t fc_frac_ms_q30[4] = { 1518500250u, 1276901417u, 1073741824u, 902905651u };
#endif

#define FC_ONE_Q30   1073741824u   /* 1.0 */
#define FC_SQRT2_Q30 1518500250u   /* sqrt 2 */

/* ------------------------------------------------------------------------------------------------------------------------------------------------ arithmetic */

MP3V2_SMALL void mp3v2_fc_butterfly(int32_t *l, int32_t *r, uint32_t n, uint32_t *sat_l, uint32_t *sat_r)
{
    uint32_t k, sl = 0, sr = 0;
    for (k = 0; k < n; k++) {
        int32_t a = l[k], b = r[k];
        int32_t s = (int32_t)((uint32_t)a + (uint32_t)b), d = (int32_t)((uint32_t)a - (uint32_t)b);
        if ((((a ^ s) & (b ^ s)) < 0) || s == INT32_MIN) { s = a < 0 ? -FC_QMAX : FC_QMAX; sl++; }   /* overflow of the sum, or the one value outside the symmetric range */
        if ((((a ^ b) & (a ^ d)) < 0) || d == INT32_MIN) { d = a < 0 ? -FC_QMAX : FC_QMAX; sr++; }  /* same for the difference (the sign of the true result is a's) */
        l[k] = s; r[k] = d;
    }
    *sat_l += sl; *sat_r += sr;
}

/* round(x q / 2^sh) with ONE rounding (half up), q in 0..2^31-1, sh in 30..46; the 64-bit product is formed as mul + mulh (the compiler's int64 multiply of two int32 values), the
 * shift is done on the two words with 32-bit shifts only. */
int32_t mp3v2_fc_mulq(int32_t x, uint32_t q, uint32_t sh, uint32_t *sat)
{
    int64_t p = (int64_t)x * (int32_t)q;
    uint32_t lo = (uint32_t)p;
    int32_t hi = (int32_t)(p >> 32), r;
    if (sh <= 32u) {
        uint32_t add = 1u << (sh - 1u), nl = lo + add;
        hi += (nl < lo); lo = nl;
    } else {
        hi += (int32_t)(1u << (sh - 33u));
    }
    if (sh < 32u) {
        int32_t t = hi >> (sh - 1u);                                   /* the result fits 32 bits iff this is 0 or -1 */
        if (t != 0 && t != -1) { ++*sat; return hi < 0 ? -FC_QMAX : FC_QMAX; }
        r = (int32_t)(((uint32_t)hi << (32u - sh)) | (lo >> sh));
        if (r == INT32_MIN) { ++*sat; return -FC_QMAX; }
        return r;
    }
    return hi >> (sh - 32u);                                           /* |p| < 2^62: always inside +-QMAX */
}

/* ------------------------------------------------------------------------------------------------------------------------------------------------ reorder */

/* Coded (band, window, line) order -> interface order, in place, for the bands up to the last nonzero line. Returns the interface-order bound (the end of the last band moved, or nz when the
 * last nonzero line lies in the long part of a mixed block). The first short band starts at line 18 n_long_sb (36, or 72 at 8 kHz: minimp3's rule, see the notes). */
static uint32_t fc_reorder(int32_t *x, const mp3v2_fa_gr_t *p, const mp3v2_fa_bands_t *b, uint32_t nz, uint32_t nlsb, int32_t *scr)
{
    uint32_t pos = 18u * nlsb, i;
    if (nz <= pos) return nz;                                          /* everything is in the long part (mixed) or zero */
    for (i = p->n_long; i + 3u <= (uint32_t)b->n; i += 3u) {
        uint32_t w = b->width[i], len = 3u * w, k;
        const int32_t *s0, *s1, *s2;
        int32_t *d;
        if (pos >= nz) break;
        if (pos + len > 576u || len > MP3V2_FC_SCRATCH_WORDS) return 576u;   /* the 8 kHz mixed row does not fit: leave the rest as coded */
        d = x + pos;
        for (k = 0; k < len; k++) scr[k] = d[k];
        s0 = scr; s1 = scr + w; s2 = scr + 2u * w;
        for (k = 0; k < w; k++) { d[0] = s0[k]; d[1] = s1[k]; d[2] = s2[k]; d += 3; }
        pos += len;
    }
    return pos;
}

/* ------------------------------------------------------------------------------------------------------------------------------------------------ intensity (cold) */
#if MP3V2_INTENSITY
MP3V2_FC_COLD static void fc_intensity(int32_t *l, int32_t *r, const mp3v2_fc_in_t *in, uint32_t ms, uint32_t nz[2], uint32_t sat[2])
{
    const mp3v2_fa_gr_t *p = in->gp[0];
    const mp3v2_fa_bands_t *b = in->bd[0];
    uint32_t n = b->n, lsf = in->hdr->version != MP3V2_VER_MPEG1, nblk = p->n_short ? 3u : 1u, maxpos = lsf ? 64u : 7u;
    uint16_t st[MP3V2_FA_MAX_BANDS + 1u];
    int32_t maxb[3] = { -1, -1, -1 };
    uint32_t top[3] = { 0, 0, 0 }, i, hi, end = 0, bound;
    uint32_t nzr = nz[1];
    if (n == 0u || n > MP3V2_FA_MAX_BANDS || in->ist == NULL) return;
    st[0] = 0;
    for (i = 0; i < n; i++) st[i + 1u] = (uint16_t)(st[i] + b->width[i]);
    /* the intensity bound: the entry that holds the last nonzero line of the right channel (front end B's nz_coded is exact); a pure short block has one bound per window */
    if (nzr > 0u) {
        uint32_t e = 0;
        while (e + 1u < n && st[e + 1u] < nzr) e++;                    /* st[e] < nzr <= st[e + 1] */
        if (p->n_long != 0u) {
            maxb[0] = maxb[1] = maxb[2] = (int32_t)e;
        } else {
            uint32_t j;
            const mp3v2_fb_result_t *f1 = in->fr[1];
            uint32_t e3 = e - 3u * ((e * 171u) >> 9);                  /* e mod 3 without a division (exact for e <= 38) */
            maxb[e3] = (int32_t)e;
            for (j = 1; j < 3u; j++) {                                 /* the other two windows: the highest entry below e of that window with a nonzero line */
                uint32_t jj = e3 + j >= 3u ? e3 + j - 3u : e3 + j;
                int32_t c = (int32_t)e - (int32_t)(3u - j);            /* the largest entry below e congruent to jj (mod 3) */
                if (f1->nz_ent_ok && in->gp[1]->n_long == 0u && in->bd[1]->n == n) {   /* front B's exact per-window entry of the right channel (WP-18; limit (a) gone) */
                    maxb[jj] = f1->nz_ent[jj] < (int32_t)e ? f1->nz_ent[jj] : -1;
                    continue;
                }
                for (; c >= 0; c -= 3) {
                    uint32_t k;
                    for (k = st[c]; k < st[c + 1]; k++) if (r[k] != 0) break;
                    if (k < st[c + 1]) { maxb[jj] = c; break; }
                }
            }
        }
    }
    /* the last band(s) carry no scale factor: they take the position of the band nblk below, or the default when that band holds right-channel data */
    for (i = 0; i < nblk; i++) {
        uint32_t itop = n - nblk + i;
        top[i] = (n < 2u * nblk || maxb[i] >= (int32_t)(itop - nblk)) ? (lsf ? 0u : 3u) : in->ist[itop - nblk];
    }
    hi = nz[0] > nz[1] ? nz[0] : nz[1];
    for (i = 0; i < n; i++) {
        uint32_t pos = st[i], w = b->width[i], ip = i >= n - nblk ? top[i - (n - nblk)] : in->ist[i];
        if (pos >= hi) break;
        end = pos + w;
        if ((int32_t)i > maxb[i % 3u] && ip < maxpos) {
            uint32_t ql, qr, shl = 30, shr = 30, k;
            if (!lsf) {
                const uint32_t *t = ms ? fc_pan_ms_q30 : mp3v2_pan_q30;
                ql = t[2u * ip]; qr = t[2u * ip + 1u];
            } else {
                uint32_t m = ((ip + 1u) >> 1) << (in->is_scale & 1u), sf = 30u + (m >> 2);
                uint32_t frac = (ms ? fc_frac_ms_q30 : mp3v2_expfrac_q30)[m & 3u], one = ms ? FC_SQRT2_Q30 : FC_ONE_Q30;
                if (ip & 1u) { ql = frac; shl = sf; qr = one; } else { ql = one; qr = frac; shr = sf; }
            }
            for (k = pos; k < pos + w; k++) {
                int32_t xl = l[k];
                l[k] = mp3v2_fc_mulq(xl, ql, shl, &sat[0]);
                r[k] = mp3v2_fc_mulq(xl, qr, shr, &sat[1]);
            }
        } else if (ms) {
            mp3v2_fc_butterfly(l + pos, r + pos, w, &sat[0], &sat[1]);
        }
    }
    /* tight bounds (a band with kl = 0, or lines that came out zero, must not widen nz_lines; ZERO relies on it) */
    for (i = 0; i < 2; i++) {
        const int32_t *x = i ? r : l;
        bound = end > 576u ? 576u : end;
        while (bound > 0u && x[bound - 1u] == 0) bound--;
        nz[i] = bound;
    }
}
#endif

/* ------------------------------------------------------------------------------------------------------------------------------------------------ the entry points */

static uint16_t fc_sat16(uint32_t v) { return (uint16_t)(v > 65535u ? 65535u : v); }

MP3V2_SMALL mp3v2_conceal_t mp3v2_fc_finish(mp3v2_granule_t *g, const mp3v2_fc_in_t *in, int32_t *scratch)
{
    uint32_t nch = in->hdr->ch, c;
    uint32_t nz[2] = { 0, 0 }, sat[2] = { 0, 0 };
    for (c = 0; c < nch; c++) { nz[c] = in->fr[c]->nz_coded; sat[c] = in->fr[c]->sat; }
    if (nch == 2u) {
        const mp3v2_hdr_t *h = in->hdr;
        uint32_t ms = MP3V2_FA_MS(h) ? 1u : 0u;
        if (MP3V2_FA_IS(h)) {
#if MP3V2_INTENSITY
            fc_intensity(g->xr[0], g->xr[1], in, ms, nz, sat);
#else
            return MP3V2_CONCEAL_TOOL_OFF;
#endif
        } else if (ms) {
            uint32_t n = nz[0] > nz[1] ? nz[0] : nz[1];
            mp3v2_fc_butterfly(g->xr[0], g->xr[1], n, &sat[0], &sat[1]);
            nz[0] = nz[1] = n;
        }
    }
    g->nch = (uint8_t)nch; g->pad[0] = g->pad[1] = g->pad[2] = 0;
    for (c = 0; c < 2u; c++) {
        mp3v2_gr_meta_t *m = &g->meta[c];
        m->block_type = 0; m->flags = 0; m->n_long_sb = 0; m->reserved = 0; m->nz_lines = 0; m->sat = 0;
        if (c >= nch) continue;
        {
            const mp3v2_fa_gr_t *p = in->gp[c];
            uint32_t bt = p->block_type, nlsb = 32u, nzl = nz[c];
            if (bt == MP3V2_BT_SHORT) {
                nlsb = p->mixed ? (p->rate_idx == 8u ? 4u : 2u) : 0u;
                if (p->mixed) m->flags |= MP3V2_GRF_MIXED;
                nzl = fc_reorder(g->xr[c], p, in->bd[c], nz[c], nlsb, scratch);
            }
            m->block_type = (uint8_t)bt; m->n_long_sb = (uint8_t)nlsb;
            m->nz_lines = (uint16_t)nzl; m->sat = fc_sat16(sat[c]);
            if (nzl == 0u) m->flags |= MP3V2_GRF_ZERO;
        }
    }
    return MP3V2_CONCEAL_NONE;
}

void mp3v2_fc_mark_zero(mp3v2_granule_t *g, uint32_t nch, uint32_t extra_flags)
{
    uint32_t c;
    g->nch = (uint8_t)nch; g->pad[0] = g->pad[1] = g->pad[2] = 0;
    for (c = 0; c < 2u; c++) {
        mp3v2_gr_meta_t *m = &g->meta[c];
        m->block_type = MP3V2_BT_NORMAL; m->reserved = 0; m->nz_lines = 0; m->sat = 0;
        m->n_long_sb = 32u;
        m->flags = (uint8_t)(c < nch ? (MP3V2_GRF_ZERO | extra_flags) : 0u);
    }
}
