// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-17: the DCT32 of one slot (dct32.h). Own code (Tau Alpha); docs/specs/features/mera/MP3_V2_DCT32_DERIVATION.md.
 *
 * Block scale (derivation section 4): the generated core (dct32_core.h) computes the 32 first-stage values a_k = x_k + x_{31-k}, b_k = x_k - x_{31-k}
 * (unsigned, so they cannot overflow) and checks each against [-2^27, 2^27) before anything is computed from them (one add and one OR each: the OR over
 * (v + 2^27) as unsigned is below 2^28 exactly when every v is in range); every later node is then inside int32 (its L1 norm over a, b is at most 16). On a
 * failed check it returns 1 (possibly after storing some words, which the caller overwrites); otherwise words = (X + 8) >> 4 (round half up, 2^27 -> 2^23).
 * The check passes whenever every |x| < 2^26 (half full scale). A louder slot takes the scaled path: the smallest s (1..5) with every |x| < 2^(26+s), the
 * core on x / 2^s rounded half to even (and capped at 2^26 - 1), words shifted right by 4 - s with rounding half up, or for s = 5 (a sample of 8 full scale
 * or more) doubled with symmetric saturation (counted). Build flag MP3V2_DCT32_EXACT=1: every product rounded (default: pairs of truncated products with the
 * bias constant, as the WP-16 hot path; D-C11). */
#include "dct32.h"
#include "spectrum.h"

#if defined(MP3V2_DCT32_EXACT) && MP3V2_DCT32_EXACT
#define TR(a, c) mp3v2_dct_rn((a), (c))
#define K2(n) 0
#else
#define TR(a, c) mp3v2_dct_tr((a), (c))
#define K2(n) (n)
#endif
#define RN(a, c) mp3v2_dct_rn((a), (c))

/* floor(a c / 2^32) for signed a, unsigned c: one mulhsu */
static inline int32_t mp3v2_dct_tr(int32_t a, uint32_t c) { return (int32_t)(((int64_t)a * (int64_t)c) >> 32); }
/* round half up of a c / 2^32: mulhsu, mul, and the low word's bit 31 */
static inline int32_t mp3v2_dct_rn(int32_t a, uint32_t c)
{
    int64_t p = (int64_t)a * (int64_t)c;
    return (int32_t)(p >> 32) + (int32_t)((uint32_t)p >> 31);
}

/* the slot loop's I$ group (spectrum.h MP3V2_HOT): the generated core gets its section from this declaration */
static int __attribute__((noinline)) mp3v2_dct32_core(const int32_t *x, int32_t *w, int sh, int32_t rnd, const uint32_t *k) MP3V2_HOT("d3");
#include "dct32_core.h"

static uint32_t __attribute__((noinline)) dct32_scaled(const int32_t *s, int32_t *w, const uint32_t *k)
{
    uint32_t m = 0;
    for (int i = 0; i < 32; i++) m |= (uint32_t)(s[i] ^ (s[i] >> 31));      /* |x| for x >= 0, |x| - 1 for x < 0 */
    int sc = 1;
    while (m >> sc >= (1u << 26)) sc++;                                      /* m is an OR, so only its bit length is exact: |x| <= 2^(26+sc); sc <= 5 */
    int32_t t[32];
    const int32_t half = (int32_t)1 << (sc - 1), mask = ((int32_t)1 << sc) - 1;
    for (int i = 0; i < 32; i++) {                                           /* round half to EVEN, no overflow: at sc = 1 every odd input is a tie, and */
        int32_t q = s[i] >> sc, r = s[i] & mask;                             /* round half up would add +1/4 LSB on average to every input, a bias that */
        q += (r > half || (r == half && (q & 1)));                           /* X[0] (the sum of all 32) turns into +1 word unit (red case) */
        t[i] = q < (1 << 26) ? q : (1 << 26) - 1;                            /* the core takes [-2^26, 2^26 - 1]; +2^26 only from x within 2^(sc-1) of the limit */
    }
    if (sc <= 4) {
        (void)mp3v2_dct32_core(t, w, 4 - sc, sc < 4 ? (int32_t)1 << (3 - sc) : 0, k);   /* in range by construction: returns 0 */
        return 0;                                                            /* |X / 2^sc| < 2^31 in Q27: the word cannot leave int32 */
    }
    (void)mp3v2_dct32_core(t, w, 0, 0, k);
    uint32_t sat = 0;
    for (int i = 0; i < 32; i++) {                                           /* sc = 5: words = 2 X' (|x| >= 8 full scale somewhere in the slot) */
        int32_t v = w[i];
        if (v > MP3V2_QMAX / 2) { w[i] = MP3V2_QMAX; sat++; }
        else if (v < -(MP3V2_QMAX / 2)) { w[i] = -MP3V2_QMAX; sat++; }
        else w[i] = 2 * v;
    }
    return sat;
}

MP3V2_HOT("d2") uint32_t mp3v2_dct32(const int32_t s[32], int32_t w[32])
{
    const uint32_t *k = mp3v2_dct32_k;
    __asm__("" : "+r"(k));                                                   /* coefficients are loaded (one lw each), not rebuilt as 32-bit immediates */
    if (!mp3v2_dct32_core(s, w, 4, 8, k)) return 0;
    return dct32_scaled(s, w, k);
}
