// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* 0.9 goal 9.1: firmware-in-the-loop test of the crossfeed glue in tau_soc.v (R_AUDIO_CFG 0x164, bits 7 and 3:2 write, bit 4 and 3:2 read). The real VexRiscv pushes a
 * constant stereo signal (L 20000, R -4000) into the PCM FIFO; sim/tb_crossfeed_soc.v reads the audio output after each step. Keys (bits 4..7 of the controller word):
 *   boot   the bitstream reports the block (bit 4), mode 0: the audio is the input
 *   key A  mode 2 (medium) written with bit 7: L' = L + 0.30 (L - R)... in the model's sign: R - L = -24000, c = -7200, so L 12800, R 3200
 *   key B  mode 1 (light):  c = -4800: L 15200, R 800
 *   key X  mode 3 (strong): c = -10800: L 9200, R 6800
 *   key Y  a legacy write of 0 (bit 7 clear: the old audio16 write) must leave the preset alone: still L 9200, R 6800
 *   key A  mode 0: the input again
 * With bit 8 of the controller word set at boot (the bench's HAL=1) the Halcyon engine is enabled with a unity bank first, so the crossfeed sits behind the EQ. */
#include <stdint.h>
#define REG(a)    (*(volatile uint32_t *)(a))
#define CONSOLE   0x80000000u
#define R_AUDIO   0x80000008u
#define R_INPUT   0x8000003Cu
#define R_PCM_ST  0x80000034u
#define R_PCM_RATE 0x80000038u
#define R_AUDIO_CFG 0x80000164u
#define R_HAL_CTRL 0x80000178u
#define R_HAL_IDX  0x8000017Cu
#define R_HAL_DATA 0x80000180u
#define R_CYMO_CTRL 0x80000150u
static void putc_(char c) { REG(CONSOLE) = (uint32_t)(uint8_t)c; }
static void puts_(const char *s) { while (*s) putc_(*s++); }
static void hex_(uint32_t v) { for (int i = 28; i >= 0; i -= 4) putc_("0123456789ABCDEF"[(v >> i) & 15]); }
#define XF(mode) (0x80u | ((uint32_t)(mode) << 2))
int main(void)
{
    uint32_t keys_old = 0, step = 0;
    puts_("XF BOOT\n");
    puts_("XF READ "); hex_(REG(R_AUDIO_CFG)); putc_('\n');                  /* bit 4 = the block is built */
    REG(R_PCM_RATE) = 3435974u;
    if (REG(R_INPUT) & 0x100u) {                                             /* the Halcyon engine, a unity bank, selected */
        REG(R_HAL_IDX) = 0;
        REG(R_HAL_DATA) = 1u << 22; REG(R_HAL_DATA) = 0; REG(R_HAL_DATA) = 0; REG(R_HAL_DATA) = 0; REG(R_HAL_DATA) = 0;
        REG(R_HAL_IDX) = 85; REG(R_HAL_DATA) = 1u << 22;
        REG(R_HAL_CTRL) = (1u << 0) | (1u << 2) | (1u << 8);
        puts_("XF HAL\n");
    }
    if (REG(R_INPUT) & 0x200u) {       /* bench CYMO=1: the resampler drives the audio, as in playback; its "done" flag stays high (B-1479) */
        REG(R_CYMO_CTRL) = 1u << 2;
        puts_("XF CYMO\n");
    }
    for (;;) {
        if (!((REG(R_PCM_ST) >> 17) & 1u)) {
            const uint32_t l = 20000u, r = (uint32_t)(-4000) & 0xFFFFu;
            REG(R_AUDIO) = (r << 16) | l;   /* the left sample is the low half */
        }
        uint32_t k = REG(R_INPUT), e = k & ~keys_old; keys_old = k;
        if ((e & 0x10u) && step == 0)      { REG(R_AUDIO_CFG) = XF(2); step = 1; puts_("XF MED\n"); puts_("XF CFG "); hex_(REG(R_AUDIO_CFG)); putc_('\n'); }
        else if ((e & 0x20u) && step == 1) { REG(R_AUDIO_CFG) = XF(1); step = 2; puts_("XF LIGHT\n"); }
        else if ((e & 0x40u) && step == 2) { REG(R_AUDIO_CFG) = XF(3); step = 3; puts_("XF STRONG\n"); }
        else if ((e & 0x80u) && step == 3) { REG(R_AUDIO_CFG) = 0u;    step = 4; puts_("XF LEGACY\n"); puts_("XF CFG "); hex_(REG(R_AUDIO_CFG)); putc_('\n'); }
        else if ((e & 0x10u) && step == 4) { REG(R_AUDIO_CFG) = XF(0); step = 5; puts_("XF OFF\n"); }
    }
}
