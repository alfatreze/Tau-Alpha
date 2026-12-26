// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 register map (hardware facts: the MMIO allocation of tau_soc.v). Only what a stage uses is listed; a stage adds its registers here and nowhere else. */
#ifndef P2_MMIO_H
#define P2_MMIO_H
#include <stdint.h>
/* Register access. The host tests build modules with P2_HOST and supply REG_RD/REG_WR themselves (a model of the hardware); on the Pocket they are plain volatile accesses. */
#ifndef P2_HOST
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define REG_RD(a) REG(a)
#define REG_WR(a, v) (REG(a) = (v))
#endif
#define CLK_HZ 66666667u                 /* Player 2 requires the CLK66 bitstream */

#define R_CYCLES     0x8000000Cu         /* free-running clk_sys cycle counter */
#define R_STAT0      0x80000010u         /* the four status words are visible to debug tooling; the interlock failure paints a pattern here */
#define R_STAT1      0x80000014u
#define R_STAT2      0x80000018u
#define R_STAT3      0x8000001Cu
#define R_TGT_ID     0x80000020u         /* target (card) command channel: slot id, offset, destination, length, go/status. One command in flight (APF) */
#define R_TGT_OFF    0x80000024u
#define R_TGT_ADR    0x80000028u         /* destination byte offset in core RAM */
#define R_TGT_LEN    0x8000002Cu
#define R_TGT_GO     0x80000030u         /* write: 0 read(0180), 1 open file(0192), 2 get file(0190); read: [15:8] sequence counter, [4:2] result (0 = ok) */
#define R_DT_ADDR    0x80000060u         /* bridge datatable: word address, then data */
#define R_DT_DATA    0x80000064u
#define R_PS_ID      0x80000088u         /* 0x50535231 when the PSRAM expansion window is built in */
#define R_PS_CFG     0x800000A0u         /* read: bit 16 the CPU window to PSRAM is present; user-state slot (0 without it):
                                            31 the file's last word arrived (sticky since power-up), 30 a bridge read missed the cache, 29 a loaded word was lost (FIFO full) */
#define R_PCM_RATE   0x80000038u         /* output tick increment: hz * 2^32 / CLK_HZ */
#define R_PCM_ST     0x80000034u         /* [11:0] FIFO level, bit 16 empty, 17 full, 18 underrun (sticky) */
#define R_INPUT      0x8000003Cu         /* [15:0] buttons, active high; bit 16 the Pocket's menu is open, bit 17 docked */
#define R_VERSION    0x80000040u         /* CORE_VERSION */
#define R_FB_ADDR    0x80000048u
#define R_FB_SIZE    0x8000004Cu         /* {h[17:9], w[8:0]} */
#define R_FB_COLOR   0x80000050u         /* {bg[31:16], fg[15:0]} RGB565 */
#define R_FB_GO      0x80000054u         /* write: {sy[13:12], sx[11:10], glyph[9:3], op[1:0]}; read bit 0 = the command FIFO is full, bit 1 = idle (every accepted command has retired; 0 on a bitstream without Talos T3) */
#define R_GFX_FENCE  0x800001B8u         /* Talos T3 (read): FENCE commands retired, a monotonic 32-bit count (0 without T3) */
#define R_GFX_STATUS 0x800001BCu         /* Talos T3 (read): [31] present (the probe), [16] idle, [8:0] free command-queue slots */
#define R_GFX_COUNTS 0x800001C0u         /* Talos T3 (read): [31:16] scanout lines whose fill was late (wraps), [15:0] pushes dropped while the queue was full (saturating) */
#define R_SDR_ADDR   0x80000074u         /* SDRAM mailbox: the CPU writes one framebuffer word (two RGB565 pixels) at a pixel address */
#define R_SDR_DATA   0x80000078u
#define R_SDR_CTRL   0x8000007Cu         /* write 0x3F = a full-word write */
#define R_SDR_STATUS 0x80000084u         /* bit 0 = busy */
#define R_SPEC_ST    0x800000E4u
#define R_WAVE_CTL   0x800000ECu        /* write: bit 0 clear peaks, bit 1 arm a scope capture, [11:8] = samples per column - 1 */
#define R_WAVE_IDX   0x800000F0u        /* write: scope column 0..255 to present at R_WAVE_DATA */
#define R_WAVE_DATA  0x800000F4u        /* read: {min[31:16], max[15:0]} (signed 16-bit each) of the selected column of the last capture */
#define R_WAVE_PK    0x800000F8u        /* read: {max |R| [31:16], max |L| [15:0]} since the last clear */
#define R_WAVE_ST    0x800000FCu
#define R_STATS_CTL  0x800001ACu        /* audio statistics block (tau_audio_stats.sv): write bit 0 = latch the sums into the read-out and start a new window, bit 1 = clear both */
#define R_STATS_IDX  0x800001B0u        /* write: word 0..7 to present at R_STATS_DATA */
#define R_STATS_DATA 0x800001B4u        /* read: 0 status ('ST' << 16 | sequence << 8 | 1 when built in), 1 sample count, 2/3 sum L*L low/high (high = bits 47:32), 4/5 sum R*R, 6/7 sum L*R (high sign-extended) */
#define R_POLY_ST    0x80000110u
#define R_RTC_ST     0x800001C4u        /* wall clock (the host's command 0x0090 at boot, tau_rtc_cdc.sv): read [31] built in, [0] valid (the command has arrived; the words below are 0 until then) */
#define R_RTC_EPOCH  0x800001C8u        /* epoch seconds as the host sent them */
#define R_RTC_DATE   0x800001CCu        /* BCD date 0xYYYYMMDD */
#define R_RTC_TIME   0x800001D0u        /* BCD time 0x0DHHMMSS (bits 27:24 the day of the week) */
/* Code that runs rarely and may live in the cold (PSRAM) image, which costs no hot RAM (the Diagnostic Build has next to none to spare). Host builds (macOS) have no such section. */
#ifdef P2_HOST
#define P2_COLD_TEXT
#else
#define P2_COLD_TEXT __attribute__((section(".cold_text"), noinline))
#endif
#define R_WDOG_ARM   0x800001DCu        /* pack watchdog (tau_wdog.sv, built by default; TAU_NO_WDOG leaves it out): write the limit in clk cycles to arm (0 disarms); expiry raises the CPU timer interrupt */
#define R_WDOG_ST    0x800001E0u        /* read: [31] built in, [1] expired (sticky until acknowledged), [0] armed (0 when not built) */
#define R_WDOG_ACK   0x800001E4u        /* write any value: clear the expiry and drop the interrupt */
#define R_WDOG_CNT   0x800001E8u        /* read: [31:16] arms, [15:0] expiries (wrap) */
/* per-port SDRAM statistics window (tau_sdr_stat_win.sv): write {port[1:0], stat[2:0]} (stat 0 requests, 1 words, 2 busy cycles, 3 worst wait, 4 urgent over the bound,
 * 5 bad requests; port 0 scan-out, 1 engine, 2 CPU) -- ignored while pending; read [31] built in, [8] a snapshot is pending, [4:0] the selection */
#define R_SDA_SEL    0x800001D4u
#define R_SDA_VAL    0x800001D8u        /* read: the snapshot of the selected counter, stable until the next select; valid once R_SDA_SEL bit 8 is 0 */
#define R_DBUF_CPU   0x80000118u        /* Helios H2: bit 0 = the buffer plain RECT/CHAR/COPY commands target (rows of the visible frame only; the off-screen stash rows are shared); read bit 31 = built in */
#define R_DBUF_DISP  0x8000011Cu        /* write bit 0 = 1: flip at the next vblank, bit 1 = 1: set the picture width to bit 2 (1 = 640, WIDE only);
                                         * read: bit 31 built in, bit 4 the wide engine, bit 3 640 on screen, bit 2 asked for, bit 1 flip pending, bit 0 the displayed buffer */
#define R_BLT_IDX    0x800000C0u        /* sticky blit state: field select (0 SRC_BASE, 2 DST_BASE, 5 BLEND: bit 0 on, [15:8] source weight 0..255) */
#define R_BLT_DATA   0x800000C4u
#define R_LPC_STATUS 0x8000013Cu
#define R_CYMO_STATUS 0x8000015Cu
#define R_CYMO_CTRL  0x80000150u         /* bit 2 = LIVE_ENABLE (sticky): hands the real audio path to the resampler */
#define R_AUDIO_CFG  0x80000164u         /* bit 1 (read) = the bitstream has the switch, bit 0 = 16-bit I2S slot (sticky; 0 = the original 15-bit mapping);
                                            bit 4 (read) = crossfeed built in, bits 3:2 = its preset (0 off, 1 light, 2 medium, 3 strong), written only when bit 7 of the write is set */
#define R_FONT_CTRL  0x800001A0u         /* writable font memory: read [31] present, [28] the star glyph's words (6112..6143) exist, [27:16] loads completed,
                                            [15:0] words; write bit 0 restarts the index */
#define R_FONT_IDX   0x800001A4u
#define R_FONT_DATA  0x800001A8u         /* one word into the glyph RAM at FONT_IDX, then FONT_IDX + 1 */
#define R_GAIN_CTRL  0x80000168u
#define R_GAIN_TARGET 0x8000016Cu        /* Q15, 32768 = unity */
#define R_GAIN_CUR   0x80000170u
#define R_GAIN_STEP  0x80000174u        /* the largest gain change per output sample (reset 149: full scale in 5 ms) */
#define R_HAL_CTRL   0x80000178u
#define R_HAL_IDX    0x8000017Cu
#define R_HAL_DATA   0x80000180u
#define R_RING_BASE  0x80000184u
#define R_RING_SIZE  0x80000188u
#define R_RING_WPTR  0x8000018Cu
#define R_RING_RIDX  0x80000190u
#define R_RING_CTRL  0x80000194u         /* read bit 31 = the reader is built in */
#define R_RING_CNT   0x80000198u
#define R_UNDER      0x8000019Cu         /* P6: [31] present, [30:16] underrun events, [15:0] underrun ticks (free-running, reset-only; reads 0 on an older bitstream) */
#define R_RELOAD     0x80000044u         /* the 008A data-slot-update notification (hardware-proven): bit 0 pending, 1 ready, 2 allcomplete now, 3 allcomplete fell; write 1 = ack */         /* pairs pushed into the FIFO by the reader */

#define KEY_UP     (1u << 0)
#define KEY_DOWN   (1u << 1)
#define KEY_LEFT   (1u << 2)
#define KEY_RIGHT  (1u << 3)
#define KEY_A      (1u << 4)
#define KEY_B      (1u << 5)
#define KEY_X      (1u << 6)
#define KEY_Y      (1u << 7)
#define KEY_L1     (1u << 8)
#define KEY_R1     (1u << 9)
#define KEY_SELECT (1u << 14)
#define KEY_START  (1u << 15)

#define PCM_LEVEL(s) ((s) & 0xFFFu)
/* output tick increment for a rate, evaluated by the compiler (no runtime 64-bit divide on the target) */
#define RATE_INC(hz) ((uint32_t)(((uint64_t)(hz) << 32) / CLK_HZ))
static inline uint32_t cycles(void) { return REG_RD(R_CYCLES); }
#endif
