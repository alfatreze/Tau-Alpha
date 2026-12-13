// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_a.h -- MP3 decoder v2 ("Mera"), front end A (work package WP-13): frame header, bit reader, side information, bit reservoir, scale factors and the
 * per-band exponents. Fixed-point-ready integer C for rv32im (no float, no libm, no division by a variable except the frame-length formula, no 64-bit arithmetic,
 * every memory load is a single byte). Not included by any firmware build yet.
 *
 * Provenance: the algorithms are the standard's (ISO/IEC 11172-3, 13818-3); the structure of the side-information reader, the scale-factor reader and the reservoir
 * follows lieff/minimp3 (CC0 1.0, pinned in third_party/minimp3/): every function adapted from it is listed, with what changed, in
 * docs/specs/features/mera/MP3_V2_FRONT_A_NOTES.md (for the WP-24 provenance close-out). Helix (RPSL) and GPL code were not read.
 *
 * ------------------------------------------------------------------------------------------------------------------------------------------------------------
 * THE HANDOFF TO WP-14 (Huffman + fused requantisation) AND WP-15 (stereo, reorder). Per granule and channel, front end A produces three things:
 *
 *  1. mp3v2_fa_gr_t   (24 bytes) -- the GEOMETRY of the Huffman data: where it starts and ends in main_data (bit offsets), big_values, the region boundaries in LINES, the table
 *                       selectors, the count1 table, block type, mixed flag, number of band entries, the rate row of the band tables.
 *  2. mp3v2_fa_bands_t (120 bytes, built on demand by mp3v2_fa_bands(), stack only) -- the BAND LAYOUT and the BAND EXPONENTS in the order the Huffman decoder meets them:
 *                       width[i]  lines of band entry i;  e4[i]  its quarter-step exponent.  (Coded band order: see below.)
 *  3. the raw scale factors scf[] (uint8, coded order, zero padded) and, for the right channel of an intensity-stereo frame, ist[] (intensity positions, 255 = illegal).
 *
 * BAND ENTRY ORDER ("coded order", the order of the Huffman data and of minimp3's scale-factor array):
 *   long block        n_long = 22 entries, n_short = 0;  entry i is long band i (the last band, 21, carries scale factor 0).
 *   short block       n_long = 0,  n_short = 39;  entry 3 b + w is short band b (0..12), window w (0..2); the line order of the data is: band b, window 0's width[3b] lines,
 *                     window 1's lines, window 2's lines (each run is one window of that band); band 12 carries scale factor 0.
 *   mixed block       n_long = 8 (MPEG-1) or 6 (LSF) long band entries, then n_short = 30 short entries = short bands 3..12 x 3 windows (3 b' + w, b' = b - 3).
 *   The line ranges are the running sums of width[]; they total 576 for long and short blocks (the mixed row of MPEG-2.5 8 kHz is the one exception, see the notes).
 *
 * THE EXPONENT e4[i] (standard scale, 1.0 = 16-bit full scale; formats doc MP3_V2_FIXED_POINT_FORMATS.md section 3.2):
 *     e4[i] = global_gain - 210 - 8 * subblock_gain[w(i)]            (short and mixed-short entries; w(i) = (i - n_long) % 3)
 *                           - (2 << scalefac_scale) * (scf[i] + (preflag ? pretab[i] : 0))     (pretab only for long blocks, bands 11..20; 0 for short)
 *   The requantiser multiplies |q|^(4/3) by 2^(e4/4) (and the pre-gain). It must ALSO subtract 2 (a factor 2^-1/2) from e4 in every band where mid/side stereo applies
 *   (MS frame: mode == joint and mode_ext bit 1; the fold is per band, intensity bands are the exception: the formats doc 3.4 and WP-15 own that rule). e4 does NOT contain
 *   the MS term, so the same array serves both channels. Range: about -404 .. +45 (fits int16 with a wide margin).
 *
 * CHANNEL / FRAME FLAGS the later stages need and where to read them: MS = MP3V2_FA_MS(hdr), intensity stereo = MP3V2_FA_IS(hdr); the LSF intensity scale is
 *   (side.gr[0][1].scalefac_compress & 1) for the single LSF granule (the right channel's scalefac_compress); ist[] positions: MPEG-1 0..6 are valid, 7 and above mean "no
 *   intensity in this band" (the stereo stage tests ist < 7); LSF positions 0..63 valid, 255 = the illegal position (scale factor equal to its field's maximum), also "no intensity".
 *   The intensity BOUND (the last band of the right channel with a nonzero line, per window for short blocks) depends on the Huffman data, so WP-14/WP-15 derive it from
 *   width[] and the decoded lines; the standard's rule is reproduced in tools/mp3_v2/stream_builder.py is_info().
 *
 * THE HUFFMAN WINDOW OF A GRANULE-CHANNEL (all in lines of the CODED order, 0..576):
 *   [0, region1) uses table_select[0];  [region1, region2) uses table_select[1];  [region2, big_end) uses table_select[2];  all clamped to big_end = 2 * big_values;
 *   [big_end, ...) is the count1 area (quadruples with count1_table 0 = table A, 1 = table B) until end_bit or line 576; the rest is zero. Data bits run from huff_bit to end_bit
 *   (a decoder may not read past end_bit; unread bits up to end_bit are padding). Band entry i covers the next width[i] lines; region edges are always band edges.
 *
 * MAIN DATA: bit offsets count from the first byte of the state's main_data[] (reservoir + payload, 1,932 bytes). A frame's granule data starts at the offset returned by
 * mp3v2_fa_main_data_assemble(); granule g channel c starts at that offset plus the part2_3_length of every earlier granule-channel of the frame (g0c0, g0c1, g1c0, g1c1).
 * ------------------------------------------------------------------------------------------------------------------------------------------------------------ */
#ifndef FW2_DECODE_MP3V2_FRONT_A_H
#define FW2_DECODE_MP3V2_FRONT_A_H
#include "mp3v2_api.h"

/* ---- flags and macros --------------------------------------------------------------------------------------------------------------------------------------- */
#define MP3V2_FA_MAX_BANDS   39u    /* long 22, short 39, mixed 38 (MPEG-1) / 36 (LSF) */
#define MP3V2_FA_IST_ILLEGAL 255u   /* ist[] value of an illegal LSF intensity position */
#define MP3V2_FA_GR_REGION_CLAMPED 0x01u  /* region0_count/region1_count named bands past the band table: the boundary was clamped to line 576 (legal; the contract's concealment list names it, the policy is WP-18's) */
#define MP3V2_FA_MS(h) ((h)->mode == MP3V2_MODE_JOINT && ((h)->mode_ext & 2u) != 0u)
#define MP3V2_FA_IS(h) ((h)->mode == MP3V2_MODE_JOINT && ((h)->mode_ext & 1u) != 0u)

/* ---- bit reader --------------------------------------------------------------------------------------------------------------------------------------------- */
/* Byte-wise reader: every load is one uint8_t (no 16/32-bit load from the stream, so no alignment trap on rv32 whatever the buffer's address). pos and limit are BIT offsets.
 * A read that would pass `limit` returns 0, moves pos to limit + 1 (so overrun is visible and sticky) and sets err; nothing past byte (limit + 7) / 8 is ever read. */
typedef struct { const uint8_t *buf; uint32_t pos; uint32_t limit; uint32_t err; } mp3v2_bs_t;

void mp3v2_bs_init(mp3v2_bs_t *bs, const uint8_t *data, uint32_t bytes);
uint32_t mp3v2_bs_get(mp3v2_bs_t *bs, uint32_t n);        /* n = 0..32 bits, MSB first */
uint32_t mp3v2_bs_peek(const mp3v2_bs_t *bs, uint32_t n); /* n = 1..32; the next n bits without consuming them; bits past limit read as 0 */
void mp3v2_bs_skip(mp3v2_bs_t *bs, uint32_t n);           /* consume n bits (sets err and parks pos at limit + 1 on overrun) */

/* ---- frame header (mp3v2_hdr_parse and mp3v2_hdr_same_stream are declared in mp3v2_api.h; contract M-701..M-704) ----------------------------------------------- */
/* Row of the WP-09 band tables for a parsed header: 0..2 MPEG-1 (44.1, 48, 32 kHz), 3..5 MPEG-2 (22.05, 24, 16), 6..8 MPEG-2.5 (11.025, 12, 8). */
uint32_t mp3v2_fa_rate_idx(const mp3v2_hdr_t *h);

/* ---- side information (M-102, M-306) ------------------------------------------------------------------------------------------------------------------------ */
/* Parse h->side_bytes bytes at `si` (the bytes after the header and the optional CRC) into the standard's fields. Fields the stream does not carry are 0 (region counts of a
 * window-switched granule, subblock_gain of a normal one, scfsi in LSF). LSF fills gr[0][*] only; gr[1][*] is zeroed. preflag in LSF is (scalefac_compress >= 500).
 * Returns MP3V2_CONCEAL_NONE, or MP3V2_CONCEAL_SIDE_INFO for: big_values > 288, window switching with block_type 0. (Region counts past the band table are legal and
 * clamped by mp3v2_fa_plan_granule.) */
mp3v2_conceal_t mp3v2_fa_read_side_info(const uint8_t *si, const mp3v2_hdr_t *h, mp3v2_side_info_t *out);

/* ---- bit reservoir (M-304, M-307, M-308 reservoir part) ------------------------------------------------------------------------------------------------------- */
/* Layout of main_data[] between frames: bytes 0 .. res_bytes-1 are the reservoir (the last bytes of the previous frames' main data, at most 511 for MPEG-1, 255 for LSF);
 * while a frame is decoded the payload follows at res_bytes. Appends `payload` after the reservoir and, unless the reservoir is too short, returns the start bit of the
 * frame's granule data in *start_bit = (res_bytes - main_data_begin) * 8. Returns 0 on success, 1 for WARMUP (main_data_begin > min(res_bytes, since_restart): *start_bit
 * is 0, the payload IS still appended), -1 when payload does not fit (res_bytes + payload_bytes > MP3V2_MAIN_DATA_BYTES: nothing appended). *total_bytes = res_bytes + payload_bytes. */
int32_t mp3v2_fa_main_data_assemble(uint8_t *main_data, uint16_t res_bytes, uint16_t since_restart, const uint8_t *payload, uint32_t payload_bytes,
                                    uint32_t main_data_begin, uint32_t *start_bit, uint32_t *total_bytes);
/* CONCEAL_MAIN_DATA when the frame's granule data (start_bit + the sum of part2_3_length) runs past total_bytes, else NONE. */
mp3v2_conceal_t mp3v2_fa_main_data_check(const mp3v2_side_info_t *si, const mp3v2_hdr_t *h, uint32_t start_bit, uint32_t total_bytes);
/* After the frame: keep the last min(total_bytes, cap) bytes (cap 511 MPEG-1 / 255 LSF) at the start of main_data; *res_bytes = that count; *since_restart saturates at cap.
 * Call it for every frame that was assembled (decoded, warm-up or concealed). */
void mp3v2_fa_reservoir_commit(uint8_t *main_data, uint16_t *res_bytes, uint16_t *since_restart, uint32_t total_bytes, uint32_t payload_bytes, const mp3v2_hdr_t *h);
/* A concealed frame is a restart point for the reservoir only (M-307): call BEFORE mp3v2_fa_main_data_assemble of that frame (it zeroes both counters; the frame's own
 * payload is then appended and committed as usual). */
void mp3v2_fa_reservoir_restart(uint16_t *res_bytes, uint16_t *since_restart);

/* ---- geometry of one granule-channel (the handoff struct 1) ---------------------------------------------------------------------------------------------------- */
typedef struct {
    uint16_t start_bit;       /* main_data bit offset of this granule-channel's data (its scale factors come first) */
    uint16_t huff_bit;        /* where the Huffman data starts: start_bit + the scale-factor bits (== start_bit until mp3v2_fa_read_scalefactors has run) */
    uint16_t end_bit;         /* start_bit + part2_3_length */
    uint16_t big_end;         /* 2 * big_values: first line of the count1 area (<= 576) */
    uint16_t region1;         /* first line of region 1 (<= 576) */
    uint16_t region2;         /* first line of region 2 (<= 576; 576 for window-switched granules, whose region 2 is empty) */
    uint8_t  table_select[3];
    uint8_t  count1_table;    /* 0 = A, 1 = B */
    uint8_t  block_type;      /* MP3V2_BT_*; 0 when window_switching is 0 */
    uint8_t  mixed;           /* 1 only for block_type 2 with mixed_block_flag (the flag is ignored for block types 1 and 3) */
    uint8_t  n_long;          /* band entries that are long (see the entry order above) */
    uint8_t  n_short;         /* band entries that are short */
    uint8_t  rate_idx;        /* mp3v2_fa_rate_idx(h) */
    uint8_t  flags;           /* MP3V2_FA_GR_* */
} mp3v2_fa_gr_t;

/* Derive the geometry from the side information of one granule-channel; start_bit is that granule-channel's offset into main_data. Returns NONE, TOOL_OFF (mixed block or
 * intensity stereo in a build with MP3V2_MIXED / MP3V2_INTENSITY 0) or MAIN_DATA (start_bit + part2_3_length beyond the main_data buffer). */
mp3v2_conceal_t mp3v2_fa_plan_granule(const mp3v2_hdr_t *h, const mp3v2_gr_info_t *gi, uint32_t start_bit, mp3v2_fa_gr_t *p);

/* ---- scale factors (M5) ------------------------------------------------------------------------------------------------------------------------------------- */
/* Read the scale factors of one granule-channel from `bs` (positioned at p->start_bit of a bit reader over main_data, limit = the buffer's total bits).
 *   scfsi   the four scfsi flags of THIS channel for THIS granule (side.scfsi[ch]) when the granule is granule 1 of an MPEG-1 frame, else NULL. A flagged group is not read:
 *           its values stay as they are in scf[] (granule 0's, same channel). Ignored for short blocks (the standard always transmits them).
 *   ch      0 or 1.  The right channel of an intensity-stereo LSF frame uses the intensity coding of scalefac_compress (row set 2).
 *   scf     MP3V2_SCF_BYTES (64) bytes, in/out: coded order, the transmitted values, then three zeros (band entries beyond the transmitted ones: the last long band, the last
 *           short band of every window).
 *   ist     40 bytes out (may be NULL): the intensity positions, i.e. scf with MP3V2_FA_IST_ILLEGAL where an LSF scale factor equals the maximum of its field (all zero entries beyond).
 * On return p->huff_bit = bs->pos. Returns NONE, or CONCEAL_SCALEFAC when the bits ran past part2_3_length or the reader overran its buffer. */
mp3v2_conceal_t mp3v2_fa_read_scalefactors(mp3v2_bs_t *bs, const mp3v2_hdr_t *h, const mp3v2_gr_info_t *gi, const uint8_t *scfsi, uint32_t ch, uint8_t *scf, uint8_t *ist,
                                           mp3v2_fa_gr_t *p);

/* ---- band layout and exponents (the handoff struct 2) -------------------------------------------------------------------------------------------------------- */
typedef struct {
    int16_t e4[MP3V2_FA_MAX_BANDS];     /* quarter-step exponent per band entry (formula above), entries >= n are 0 */
    uint8_t width[MP3V2_FA_MAX_BANDS];  /* lines per band entry */
    uint8_t n;                          /* n_long + n_short */
} mp3v2_fa_bands_t;

/* Fill the widths and exponents of one granule-channel from its side information, geometry and scale factors. Pure; no pre-gain, no MS term. */
void mp3v2_fa_bands(const mp3v2_gr_info_t *gi, const mp3v2_fa_gr_t *p, const uint8_t *scf, mp3v2_fa_bands_t *b);

#endif /* FW2_DECODE_MP3V2_FRONT_A_H */
