/* Mera per-stage cycle counters (B-1219): a registered diagnostic feature of the Diagnostic Build (fw2/diag_features.json "mera_stage_counters"; P2_DIAG=1 with
 * P2_MP3V2=1). Own code (Tau Alpha, MIT). The decoder adds the CPU cycles (rdcycle, CSR 0xC00) of its stages to mera_st_cyc[]; fw2/transport/mp3play.c reads and
 * clears the array after every mp3d_step and folds it into the mp.st_* fields that the JTAG watch reads (tools/dbg/stage_report.py).
 *
 * Buckets (raw cycles, cleared by the reader):
 *   FB    mp3v2_fb_decode (Huffman + requantisation), per granule-channel
 *   FC    mp3v2_fc_finish (stereo, reorder, metadata), per granule
 *   ALIAS the alias reduction inside mp3v2_imdct_channel, per granule-channel
 *   IMDCT both mp3v2_imdct_channel calls of a granule, GROSS: the alias reduction is inside it (the reader subtracts ALIAS)
 *   DCT   mp3v2_unit_granule (18 slots of DCT32 + the window-unit push, start, finish and PCM read), per granule
 *   FRAME the whole mp3v2_decode_frame call (a wrapper of that name in mp3v2_decode.c); front end A = FRAME - FB - FC - IMDCT - DCT (header, side information, main-data
 *         assembly, scale factors, bands, the reservoir commit and the rest of the frame call)
 * Cost (sim/run_soc_cycles.py, the shipped VexRiscv: rdcycle 3 cycles, one lap 9 cycles): about 30 laps per stereo frame. Off (every other build) the macros are empty
 * and the array does not exist: the normal build and the MP3V2=0 build are byte-identical to the builds without this file. */
#ifndef FW2_DECODE_MP3V2_MERA_STAGES_H
#define FW2_DECODE_MP3V2_MERA_STAGES_H
#include <stdint.h>

#ifndef MERA_STAGES                       /* -DMERA_STAGES=1 forces it on (the rv32 host model's overhead measurement, sim/test_mera_stages.py) */
#if defined(P2_DIAG) && defined(P2_MP3V2) && !defined(P2_HOST)
#define MERA_STAGES (P2_DIAG && P2_MP3V2)
#else
#define MERA_STAGES 0
#endif
#endif

enum { MERA_ST_FB, MERA_ST_FC, MERA_ST_ALIAS, MERA_ST_IMDCT, MERA_ST_DCT, MERA_ST_FRAME, MERA_ST_N };

#if MERA_STAGES
extern uint32_t mera_st_cyc[MERA_ST_N];
static inline uint32_t mera_rdcycle(void) { uint32_t v; __asm__ volatile ("rdcycle %0" : "=r"(v)); return v; }
static inline uint32_t mera_rdinstret(void) { uint32_t v; __asm__ volatile ("rdinstret %0" : "=r"(v)); return v; }
#define MERA_T(v) uint32_t v = mera_rdcycle()
#define MERA_LAP(i, v) do { uint32_t n_ = mera_rdcycle(); mera_st_cyc[(i)] += n_ - (v); (v) = n_; } while (0)
#else
#define MERA_T(v) ((void)0)
#define MERA_LAP(i, v) ((void)0)
#endif

#endif
