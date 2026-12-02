/* Player 2 side of the MP3 window unit (tau_mp3_poly.sv, MMIO 0x100-0x110): the small API vendored Helix's subband.c calls (third_party/libhelix-mp3/real/subband.c with TAU_POLY_FW,
 * declared in fw/mp3_poly_hw.h). Same behaviour as the old player's fw/mp3_poly_hw.inc, which ran 404,712 slots on a Pocket with 0 mismatches and 0 timeouts (B-309):
 * any real anomaly (a clear or a compute that never finishes) disables the unit for the session and the software window takes over. */
#include "../platform/mmio.h"
#include "../../fw/mp3_poly_hw.h"

#define R_POLY_CTL  0x80000100u
#define R_POLY_PUSH 0x80000104u
#define R_POLY_IDX  0x80000108u
#define R_POLY_OUT  0x8000010Cu

int tau_poly_hw_enable = 0;
int tau_poly_verify_left;
unsigned tau_poly_stat_slots, tau_poly_stat_mismatch, tau_poly_stat_timeout, tau_poly_stat_silent;
int tau_poly_wlog[33];
int tau_poly_wn;

void tau_poly_hw_clear(void)
{
    if (!tau_poly_hw_enable) return;
    tau_poly_verify_left = TAU_POLY_VERIFY_SLOTS;
    REG_WR(R_POLY_CTL, 1u);
    for (int i = 0; i < 200000; i++) if (!(REG_RD(R_POLY_ST) & 2u)) return;
    tau_poly_stat_timeout++; tau_poly_hw_enable = 0;
}
#if P2_MP3V2
/* Mera (MP3V2=1, WP-19): the same protocol with the push and read loops unrolled by 8 and 4 (the back end's instruction gate, D-C13 item 3; a full unroll was
 * cheaper by about 1 k instructions per frame but put the DCT32 phase's hot code over the 4 KiB I$). Same register sequence as the loops below, word for word;
 * only built with the Mera decoder, so the MP3V2=0 (Helix) image is unchanged. The read stores each 32-bit OUT word whole when pcm is word-aligned: on this
 * little-endian CPU (and the host) the word w = L | R << 16 IS the pair pcm[2k], pcm[2k+1]. */
typedef uint32_t __attribute__((may_alias)) poly_u32a_t;
/* the slot loop's I$ group (WP-20, fw2/decode/mp3v2/spectrum.h MP3V2_HOT): with the DCT32 and the glue, one contiguous run under 4 KiB (fw2/platform/link.ld) */
#if defined(__riscv)
#define POLY_HOT(key) __attribute__((section(".text.mp3v2_hot." key)))
#else
#define POLY_HOT(key)
#endif
static inline void poly_push32(const int *w)
{
    for (const int *e = w + 32; w != e; w += 8) {
        REG_WR(R_POLY_PUSH, (uint32_t)w[0]); REG_WR(R_POLY_PUSH, (uint32_t)w[1]); REG_WR(R_POLY_PUSH, (uint32_t)w[2]); REG_WR(R_POLY_PUSH, (uint32_t)w[3]);
        REG_WR(R_POLY_PUSH, (uint32_t)w[4]); REG_WR(R_POLY_PUSH, (uint32_t)w[5]); REG_WR(R_POLY_PUSH, (uint32_t)w[6]); REG_WR(R_POLY_PUSH, (uint32_t)w[7]);
    }
}
POLY_HOT("d6") int tau_poly_hw_start(const int *w0, const int *w1)
{
    if (!tau_poly_hw_enable) return 0;
    poly_push32(w0);
    poly_push32(w1);
    REG_WR(R_POLY_CTL, 2u);
    return 1;
}
static inline int poly_wait(void)
{
    int i;
    for (i = 0; i < 400000; i++) if (!(REG_RD(R_POLY_ST) & 2u)) break;
    if (i == 400000) { tau_poly_stat_timeout++; tau_poly_hw_enable = 0; return 0; }
    return 1;
}
#define POLY_RD(k) (REG_WR(R_POLY_IDX, (uint32_t)(k)), REG_RD(R_POLY_OUT))
static __attribute__((noinline, cold)) void poly_read_unaligned(short *pcm)       /* never taken by Mera (its PCM buffers are word-aligned); kept out of the hot code */
{
    for (uint32_t k = 0; k < 32u; k++) { uint32_t w = POLY_RD(k); pcm[2 * k] = (short)(w & 0xFFFFu); pcm[2 * k + 1] = (short)((w >> 16) & 0xFFFFu); }
}
POLY_HOT("d7") int tau_poly_hw_finish(short *pcm)
{
    if (!poly_wait()) return 0;
    if (!((uintptr_t)pcm & 3u)) {
        poly_u32a_t *o = (poly_u32a_t *)(void *)pcm;
        for (uint32_t k = 0; k < 32u; k += 4u, o += 4) { o[0] = POLY_RD(k); o[1] = POLY_RD(k + 1u); o[2] = POLY_RD(k + 2u); o[3] = POLY_RD(k + 3u); }
    } else poly_read_unaligned(pcm);
    tau_poly_stat_slots++;
    return 1;
}
/* mono through the unit (B-1172, D-C06): the channel was pushed as both, so only the left half of each word is read, straight into one value per sample */
POLY_HOT("d1") int tau_poly_hw_finish_left(short *pcm)
{
    if (!poly_wait()) return 0;
    for (uint32_t k = 0; k < 32u; k += 4u, pcm += 4) {
        pcm[0] = (short)POLY_RD(k); pcm[1] = (short)POLY_RD(k + 1u); pcm[2] = (short)POLY_RD(k + 2u); pcm[3] = (short)POLY_RD(k + 3u);
    }
    tau_poly_stat_slots++;
    return 1;
}
#else
int tau_poly_hw_start(const int *w0, const int *w1)
{
    if (!tau_poly_hw_enable) return 0;
    for (int i = 0; i < 32; i++) REG_WR(R_POLY_PUSH, (uint32_t)w0[i]);
    for (int i = 0; i < 32; i++) REG_WR(R_POLY_PUSH, (uint32_t)w1[i]);
    REG_WR(R_POLY_CTL, 2u);
    return 1;
}
int tau_poly_hw_finish(short *pcm)
{
    int i;
    for (i = 0; i < 400000; i++) if (!(REG_RD(R_POLY_ST) & 2u)) break;
    if (i == 400000) { tau_poly_stat_timeout++; tau_poly_hw_enable = 0; return 0; }
    for (int k = 0; k < 32; k++) {
        REG_WR(R_POLY_IDX, (uint32_t)k);
        uint32_t w = REG_RD(R_POLY_OUT);
        pcm[2 * k] = (short)(w & 0xFFFFu); pcm[2 * k + 1] = (short)((w >> 16) & 0xFFFFu);
    }
    tau_poly_stat_slots++;
    return 1;
}
#endif
int tau_poly_hw_slot(const int *w0, const int *w1, short *pcm) { return tau_poly_hw_start(w0, w1) && tau_poly_hw_finish(pcm); }
