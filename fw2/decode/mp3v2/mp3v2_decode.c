// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/mp3v2_decode.c -- MP3 decoder v2 ("Mera"), work package WP-18: the frame call. Per frame, per granule, per channel: front end A (header,
 * side information, bit reservoir, scale factors), front end B (Huffman + requantisation), front end C (stereo, reorder, metadata), then the back end (IMDCT,
 * DCT32, window-unit glue) to int16 PCM; the statuses, flags, counters, restarts and the concealment of docs/specs/reference/MP3_V2_CONTRACT.md (M-1xx..M-4xx, M-6xx).
 * Integer C for rv32im (no float, no libm, no heap); all state is the caller's mp3v2_state_t (M-101). Own code (Tau Alpha): the flow is written from the
 * contract; no upstream decoder's frame loop was adapted. Linked by fw2/build.sh (WP-19). Design notes and numbers:
 * docs/specs/features/mera/MP3_V2_GRANULE_LOOP_NOTES.md.
 *
 * Rules implemented here (beyond the stages'):
 *   - restart (init, reset, a rate / version / channel-count change): reservoir zeroed, unit self-tested and cleared, DISCONT on the next frame, and MP3V2_GRF_RESET
 *     ORed into the next granule of each channel, which zeroes that channel's overlap in the IMDCT (M-203, M-204, M-205, M-311).
 *   - concealment (M-305..M-307): errors found before any granule is decoded (side information, main data, a tool compiled out) conceal the whole frame; a
 *     scale-factor or Huffman error found in granule g conceals granules g.. of the frame (granule 0's PCM is already out: see the notes, finding 1). A concealed
 *     granule runs the back end with a zero spectrum (front C's mark_zero); the frame is a restart point for the reservoir only.
 *   - DROPPED (M-308): with MP3V2_IN_UNCONFIRMED every granule is first decoded by the front end alone; a failure returns DROPPED before any PCM or back-end state
 *     is written.
 *   - region counts past the band table are clamped by front end A and never concealed (M-306 corrected); an MPEG-2.5 8 kHz mixed block is decoded safely and
 *     counted in stats.mixed8k (M-314, D-C12). */
#include "mp3v2_api.h"
#include "front_c.h"
#include "imdct.h"
#include "unit_glue.h"
#include "mera_stages.h"

#if MERA_STAGES
uint32_t mera_st_cyc[MERA_ST_N];                          /* B-1219, Diagnostic Build only: the stage cycles (mera_stages.h) */
#endif

/* ---- the typed views of the state's regions (one type per region; only this file touches them) */
typedef struct {
    int32_t           fc_scratch[MP3V2_FC_SCRATCH_WORDS];   /* front C's reorder buffer (792 B) */
    mp3v2_fa_gr_t     gp[2];
    mp3v2_fa_bands_t  bd[2];
    mp3v2_fb_result_t fr[2];
    uint8_t           ist[40];
} mp3v2_fe_scratch_t;

_Static_assert(sizeof(mp3v2_granule_t) == sizeof(((mp3v2_state_t *)0)->spec), "spec region = mp3v2_granule_t");
_Static_assert(sizeof(mp3v2_imdct_state_t) == sizeof(((mp3v2_state_t *)0)->overlap[0]), "overlap region = mp3v2_imdct_state_t");
_Static_assert(sizeof(mp3v2_fe_scratch_t) <= sizeof(((mp3v2_state_t *)0)->sub), "front-end scratch fits the subband region");
_Static_assert(offsetof(mp3v2_state_t, spec) % 4u == 0u && offsetof(mp3v2_state_t, overlap) % 4u == 0u && offsetof(mp3v2_state_t, sub) % 4u == 0u, "word-aligned regions");

static inline mp3v2_granule_t *st_gr(mp3v2_state_t *st) { return (mp3v2_granule_t *)(void *)st->spec; }
static inline mp3v2_imdct_state_t *st_ov(mp3v2_state_t *st, uint32_t c) { return (mp3v2_imdct_state_t *)(void *)st->overlap[c]; }
static inline mp3v2_fe_scratch_t *st_fe(mp3v2_state_t *st) { return (mp3v2_fe_scratch_t *)(void *)st->sub; }

#ifdef MP3V2_DEC_TRACE
/* host tests only: called with every granule the front end decoded (after front C, before the back end), for the per-stage golden hashes */
void mp3v2_dec_trace_granule(const mp3v2_granule_t *g);
#define DEC_TRACE(g) mp3v2_dec_trace_granule(g)
#else
#define DEC_TRACE(g) ((void)0)
#endif
#ifdef MP3V2_DEC_PROFILE
/* the rv32 counting build only (tools/mp3v2/decode_rv32.c): instructions spent in back_end() are summed into mp3v2_prof_back */
extern uint32_t mp3v2_prof_back;
uint32_t mp3v2_prof_now(void);
#define PROF_START uint32_t prof_t0_ = mp3v2_prof_now()
#define PROF_STOP (mp3v2_prof_back += mp3v2_prof_now() - prof_t0_)
#else
#define PROF_START ((void)0)
#define PROF_STOP ((void)0)
#endif

static void zero_bytes(void *p, uint32_t n)
{
    uint8_t *b = (uint8_t *)p;
    while (n--) *b++ = 0;
}

/* a header copy that -Os cannot turn into a memcpy call (the decoder calls no libc, M-101; mp3v2_decode_frame is MP3V2_SMALL) */
static inline void copy_hdr(mp3v2_hdr_t *d, const mp3v2_hdr_t *s)
{
    d->rate_hz = s->rate_hz; d->kbps = s->kbps; d->frame_bytes = s->frame_bytes; d->spf = s->spf; d->side_bytes = s->side_bytes;
    d->version = s->version; d->layer = s->layer; d->ch = s->ch; d->mode = s->mode; d->mode_ext = s->mode_ext; d->crc = s->crc; d->padding = s->padding;
    d->emphasis = s->emphasis;
}
_Static_assert(sizeof(mp3v2_hdr_t) == 20, "copy_hdr copies every field of mp3v2_hdr_t");

/* the restart of M-204 (also the state change of a header change, M-311): stats and pre-gain are kept */
MP3V2_COLD static void restart(mp3v2_state_t *st)
{
    /* the overlap of each channel is zeroed by the back end at its next granule (MP3V2_GRF_RESET from reset_pending, the stage's own reset rule); a channel that
     * is not used until the next restart (mono after stereo) keeps its bit pending */
    mp3v2_fa_reservoir_restart(&st->res_bytes, &st->since_restart);
    st->warmup_run = 0;
    st->have_prev = 0;
    st->discont_pending = 1;
    st->reset_pending = 3;
    st->unit_ok = (uint8_t)mp3v2_unit_selftest();            /* M-209 at init and reset; ends with a clear (the unit history is the standard's V = 0) */
    st->stats.restarts++;
}

MP3V2_COLD mp3v2_status_t mp3v2_init(mp3v2_state_t *st)
{
    if (!st) return MP3V2_ST_BAD_ARG;
    zero_bytes(st, sizeof *st);
    st->pregain_q15 = st->pregain_last = (uint16_t)MP3V2_PREGAIN_UNITY;
    st->magic = MP3V2_MAGIC;
    restart(st);
    st->stats.restarts = 0;                                   /* init is not a restart in the counter's sense (zeroed by init, M-801 table) */
    return MP3V2_ST_OK;
}

MP3V2_COLD void mp3v2_reset(mp3v2_state_t *st)
{
    if (!st || st->magic != MP3V2_MAGIC) return;
    restart(st);
}

void mp3v2_set_pregain(mp3v2_state_t *st, uint32_t q15)
{
    if (!st || st->magic != MP3V2_MAGIC) return;
    st->pregain_q15 = (uint16_t)(q15 > MP3V2_PREGAIN_UNITY ? MP3V2_PREGAIN_UNITY : q15);   /* no boost (M-504) */
}

MP3V2_COLD uint32_t mp3v2_preroll_frames(const mp3v2_hdr_t *h, int vbr)
{
    if (!h || !h->rate_hz) return 0;
    uint32_t lsf = h->version != MP3V2_VER_MPEG1, kbps = vbr ? (lsf ? 8u : 32u) : h->kbps;
    uint32_t fb = (lsf ? 72000u : 144000u) * kbps / h->rate_hz, over = MP3V2_HDR_BYTES + h->side_bytes;
    uint32_t p = fb > over ? fb - over : 1u, r = lsf ? MP3V2_RESERVOIR_LSF : MP3V2_RESERVOIR_MPEG1;
    uint32_t n = (r + p - 1u) / p + (lsf ? 2u : 1u);         /* M-602: ceil(R / p) + 1 (MPEG-1), + 2 (LSF: one granule per frame) */
    return n < MP3V2_PREROLL_MAX_FRAMES ? n : MP3V2_PREROLL_MAX_FRAMES;   /* M-603 */
}

/* ---- front end of one granule (both channels) into the spec region; returns the concealment reason of the first failing stage */
MP3V2_SMALL static mp3v2_conceal_t front_granule(mp3v2_state_t *st, const mp3v2_hdr_t *h, uint32_t g, uint32_t *bitpos, uint32_t total, uint32_t pregain)
{
    mp3v2_fe_scratch_t *fe = st_fe(st);
    mp3v2_granule_t *gr = st_gr(st);
    uint32_t nch = h->ch, ms = MP3V2_FA_MS(h) ? 1u : 0u, m8 = 0, c;
    mp3v2_conceal_t cc;
    for (c = 0; c < nch; c++) {
        const mp3v2_gr_info_t *gi = &st->side.gr[g][c];
        mp3v2_bs_t bs;
        if ((cc = mp3v2_fa_plan_granule(h, gi, *bitpos, &fe->gp[c])) != MP3V2_CONCEAL_NONE) return cc;
        mp3v2_bs_init(&bs, st->main_data, total);
        bs.pos = *bitpos;
        cc = mp3v2_fa_read_scalefactors(&bs, h, gi, (h->version == MP3V2_VER_MPEG1 && g == 1u) ? st->side.scfsi[c] : (const uint8_t *)0, c, st->scf[c],
                                        c == 1u ? fe->ist : (uint8_t *)0, &fe->gp[c]);
        if (cc != MP3V2_CONCEAL_NONE) return cc;
        mp3v2_fa_bands(gi, &fe->gp[c], st->scf[c], &fe->bd[c]);
        { MERA_T(tb); cc = mp3v2_fb_decode(st->main_data, total, &fe->gp[c], &fe->bd[c], ms, pregain, gr->xr[c], &fe->fr[c]); MERA_LAP(MERA_ST_FB, tb); }
        if (cc != MP3V2_CONCEAL_NONE) return cc;
        *bitpos += gi->part2_3_length;
        if (fe->gp[c].mixed && fe->gp[c].rate_idx == 8u) m8 = 1;
    }
    {
        mp3v2_fc_in_t in;
        in.hdr = h;
        for (c = 0; c < 2u; c++) { in.gp[c] = &fe->gp[c < nch ? c : 0]; in.bd[c] = &fe->bd[c < nch ? c : 0]; in.fr[c] = &fe->fr[c < nch ? c : 0]; }
        in.ist = nch == 2u ? fe->ist : (const uint8_t *)0;
        in.is_scale = st->side.gr[0][1].scalefac_compress & 1u;
        { MERA_T(tf); cc = mp3v2_fc_finish(gr, &in, fe->fc_scratch); MERA_LAP(MERA_ST_FC, tf); }
        if (cc != MP3V2_CONCEAL_NONE) return cc;
    }
    st->stats.mixed8k += m8;                                   /* M-314: a warning, never a concealment */
    for (c = 0; c < nch; c++) st->stats.sat_requant += gr->meta[c].sat;
    DEC_TRACE(gr);
    return MP3V2_CONCEAL_NONE;
}

/* ---- back end of the granule in the spec region (decoded or marked zero): IMDCT of each channel, then 18 slots of DCT32 through the unit into pcm */
MP3V2_SMALL static uint32_t back_end(mp3v2_state_t *st, uint32_t nch, int16_t *pcm, mp3v2_unit_cnt_t *cnt)
{
    PROF_START;
    mp3v2_granule_t *gr = st_gr(st);
    MERA_T(tk);
    int32_t (*s0)[32] = (int32_t (*)[32])(void *)st->sub;    /* channel 0 -> the sub region */
    int32_t (*s1)[32] = (int32_t (*)[32])(void *)gr->xr[0];  /* channel 1 -> channel 0's spectrum, consumed by then */
    uint32_t c;
    for (c = 0; c < nch; c++)
        if (st->reset_pending & (1u << c)) { gr->meta[c].flags |= MP3V2_GRF_RESET; st->reset_pending &= (uint8_t)~(1u << c); }
    mp3v2_imdct_channel(st_ov(st, 0), gr->xr[0], &gr->meta[0], s0);
    if (nch == 2u) mp3v2_imdct_channel(st_ov(st, 1), gr->xr[1], &gr->meta[1], s1);
    MERA_LAP(MERA_ST_IMDCT, tk);                               /* gross: the alias reduction inside is also in MERA_ST_ALIAS */
    for (c = 0; c < nch; c++) { st->stats.sat_imdct += st_ov(st, c)->sat; st_ov(st, c)->sat = 0; }
    uint32_t fl = mp3v2_unit_granule(&s0[0][0], &s1[0][0], (int)nch, st->work, pcm, cnt);
    MERA_LAP(MERA_ST_DCT, tk);
    PROF_STOP;
    return fl;
}

/* front end only, every granule (the DROPPED pre-check of M-308); writes the spec region and the scale factors, nothing else */
MP3V2_COLD static mp3v2_conceal_t front_only(mp3v2_state_t *st, const mp3v2_hdr_t *h, uint32_t ngr, uint32_t start_bit, uint32_t total)
{
    uint8_t scf[MP3V2_MAX_CH][MP3V2_SCF_BYTES];
    mp3v2_stats_t keep = st->stats;
    mp3v2_conceal_t cc = MP3V2_CONCEAL_NONE;
    uint32_t g, i, bp = start_bit;
    for (i = 0; i < sizeof scf; i++) scf[i / MP3V2_SCF_BYTES][i % MP3V2_SCF_BYTES] = st->scf[i / MP3V2_SCF_BYTES][i % MP3V2_SCF_BYTES];
    for (g = 0; g < ngr && cc == MP3V2_CONCEAL_NONE; g++) cc = front_granule(st, h, g, &bp, total, st->pregain_q15);
    for (i = 0; i < sizeof scf; i++) st->scf[i / MP3V2_SCF_BYTES][i % MP3V2_SCF_BYTES] = scf[i / MP3V2_SCF_BYTES][i % MP3V2_SCF_BYTES];
    st->stats = keep;                                          /* the real pass counts */
    return cc;
}

static void fill_info(mp3v2_frame_info_t *fi, const mp3v2_hdr_t *h)
{
    fi->rate_hz = h->rate_hz; fi->kbps = h->kbps; fi->ch = h->ch; fi->version = h->version; fi->mode = h->mode;
}

#if MERA_STAGES
/* B-1219 (Diagnostic Build): the frame call is timed here (MERA_ST_FRAME) by a wrapper of the same name, so the frame driver in cores/ needs no decoder header
 * beyond the API (tools/check_deps.py); the body below is the unchanged frame call */
#define DECODE_FRAME_FN decode_frame_body
static mp3v2_status_t decode_frame_body(mp3v2_state_t *st, const uint8_t *in, uint32_t avail, uint32_t in_flags, int16_t *pcm, mp3v2_frame_info_t *fi);
MP3V2_SMALL mp3v2_status_t mp3v2_decode_frame(mp3v2_state_t *st, const uint8_t *in, uint32_t avail, uint32_t in_flags, int16_t *pcm, mp3v2_frame_info_t *fi)
{
    MERA_T(t);
    mp3v2_status_t s = decode_frame_body(st, in, avail, in_flags, pcm, fi);
    MERA_LAP(MERA_ST_FRAME, t);
    return s;
}
#else
#define DECODE_FRAME_FN mp3v2_decode_frame
#endif

MP3V2_SMALL mp3v2_status_t DECODE_FRAME_FN(mp3v2_state_t *st, const uint8_t *in, uint32_t avail, uint32_t in_flags, int16_t *pcm, mp3v2_frame_info_t *fi)
{
    mp3v2_hdr_t h;
    mp3v2_status_t s;
    mp3v2_unit_cnt_t cnt = { 0, 0 };
    mp3v2_conceal_t conceal = MP3V2_CONCEAL_NONE;
    uint32_t flags = 0, ngr, nch, g, off, pbytes = 0, start_bit = 0, total = 0, bitpos, assembled = 0, warm = 0, pregain, res0;
    uint32_t sat0;
    const uint8_t *payload = in;

    if (fi) zero_bytes(fi, sizeof *fi);
    if (!st || !in || !pcm || !fi || st->magic != MP3V2_MAGIC) return MP3V2_ST_BAD_ARG;
    if (avail < MP3V2_HDR_BYTES) return MP3V2_ST_NEED_DATA;
    if ((s = mp3v2_hdr_parse(in, &h)) != MP3V2_ST_OK) return s;          /* SYNC_BAD / UNSUPPORTED: nothing consumed, nothing changed (M-301) */
    fill_info(fi, &h);
    if (avail < h.frame_bytes) return MP3V2_ST_NEED_DATA;                /* M-303 */

    /* ---- from here the frame is consumed (M-302) */
    if (!(in_flags & MP3V2_IN_TAG_FRAME) && st->have_prev &&
        (h.rate_hz != st->prev_hdr.rate_hz || h.version != st->prev_hdr.version || h.ch != st->prev_hdr.ch)) {
        restart(st);                                                     /* M-311: a new format is a new stream */
        st->stats.rate_changes++;
        flags |= MP3V2_F_RATE_CHANGED;
    }
    if (st->discont_pending) { flags |= MP3V2_F_DISCONT; st->discont_pending = 0; }
    pregain = st->pregain_q15;                                           /* M-503: fixed for the whole frame */
    if (pregain != st->pregain_last) flags |= MP3V2_F_PREGAIN_CHANGED;
    st->pregain_last = (uint16_t)pregain;
    if (pregain < MP3V2_PREGAIN_UNITY) st->stats.pregain_frames++;
    copy_hdr(&st->hdr, &h);
    ngr = h.version == MP3V2_VER_MPEG1 ? 2u : 1u;
    nch = h.ch;
    sat0 = st->stats.sat_requant + st->stats.sat_imdct;
    off = MP3V2_HDR_BYTES + (h.crc ? MP3V2_CRC_BYTES : 0u);              /* M-310: the CRC is stepped over, never checked */

    if (in_flags & MP3V2_IN_TAG_FRAME) {                                 /* M-402: one silent frame, no reservoir, not a previous header (M-713) */
        for (g = 0; g < ngr; g++) {
            mp3v2_fc_mark_zero(st_gr(st), nch, 0);
            flags |= back_end(st, nch, pcm + g * MP3V2_GRANULE_SAMPLES * nch, &cnt);
        }
        flags |= MP3V2_F_TAG_FRAME;
        st->stats.tag_frames++;
        st->stats.ok++;
        s = MP3V2_ST_OK;
        goto done;
    }

    if (off + h.side_bytes > h.frame_bytes) conceal = MP3V2_CONCEAL_SIDE_INFO;
    else {
        conceal = mp3v2_fa_read_side_info(in + off, &h, &st->side);
        payload = in + off + h.side_bytes;
        pbytes = h.frame_bytes - off - h.side_bytes;
        if (conceal == MP3V2_CONCEAL_NONE) fi->main_data_begin = st->side.main_data_begin;
    }
    res0 = st->res_bytes;
    if (conceal == MP3V2_CONCEAL_NONE) {
        int32_t a = mp3v2_fa_main_data_assemble(st->main_data, st->res_bytes, st->since_restart, payload, pbytes, st->side.main_data_begin, &start_bit, &total);
        if (a < 0) conceal = MP3V2_CONCEAL_MAIN_DATA;                    /* cannot happen with legal sizes; the payload was not appended */
        else {
            assembled = 1;
            if (a == 1) warm = 1;                                        /* M-304 */
            else conceal = mp3v2_fa_main_data_check(&st->side, &h, start_bit, total);
        }
    }
    if (conceal == MP3V2_CONCEAL_NONE && !warm) {                        /* the whole-frame checks of every granule-channel's plan (tool off, buffer bounds) */
        mp3v2_fa_gr_t pg;
        bitpos = start_bit;
        for (g = 0; g < ngr && conceal == MP3V2_CONCEAL_NONE; g++)
            for (uint32_t c = 0; c < nch && conceal == MP3V2_CONCEAL_NONE; c++) {
                conceal = mp3v2_fa_plan_granule(&h, &st->side.gr[g][c], bitpos, &pg);
                bitpos += st->side.gr[g][c].part2_3_length;
            }
        if (conceal == MP3V2_CONCEAL_NONE && (in_flags & MP3V2_IN_UNCONFIRMED)) conceal = front_only(st, &h, ngr, start_bit, total);
    }
    if (conceal != MP3V2_CONCEAL_NONE && (in_flags & MP3V2_IN_UNCONFIRMED)) {   /* M-308: nothing written, no back-end state changed */
        s = MP3V2_ST_DROPPED;
        st->stats.dropped++;
        goto reservoir;
    }

    /* ---- the granule loop */
    bitpos = start_bit;
    for (g = 0; g < ngr; g++) {
        if (conceal == MP3V2_CONCEAL_NONE && !warm) conceal = front_granule(st, &h, g, &bitpos, total, pregain);
        if (conceal != MP3V2_CONCEAL_NONE || warm) mp3v2_fc_mark_zero(st_gr(st), nch, 0);   /* M-304, M-305: the zero-spectrum path */
        flags |= back_end(st, nch, pcm + g * MP3V2_GRANULE_SAMPLES * nch, &cnt);
    }
    if (conceal != MP3V2_CONCEAL_NONE) { s = MP3V2_ST_CONCEALED; st->stats.concealed++; flags |= MP3V2_F_CONCEALED; }
    else if (warm) { s = MP3V2_ST_WARMUP; st->stats.warmup++; flags |= MP3V2_F_WARMUP; }
    else { s = MP3V2_ST_OK; st->stats.ok++; }

reservoir:
    if (conceal != MP3V2_CONCEAL_NONE) {                                 /* M-307: a restart point for the reservoir only; the frame's own payload is kept */
        uint32_t i;
        if (assembled) for (i = 0; i < pbytes; i++) st->main_data[i] = st->main_data[res0 + i];
        else for (i = 0; i < pbytes; i++) st->main_data[i] = payload[i];
        mp3v2_fa_reservoir_restart(&st->res_bytes, &st->since_restart);
        mp3v2_fa_reservoir_commit(st->main_data, &st->res_bytes, &st->since_restart, pbytes, pbytes, &h);
        st->stats.last_conceal = conceal;
        fi->conceal = (uint8_t)conceal;
    } else
        mp3v2_fa_reservoir_commit(st->main_data, &st->res_bytes, &st->since_restart, total, pbytes, &h);
    copy_hdr(&st->prev_hdr, &h);
    st->have_prev = 1;

done:
    if (s == MP3V2_ST_WARMUP) { if (++st->warmup_run > st->stats.warmup_run_max) st->stats.warmup_run_max = st->warmup_run; }
    else st->warmup_run = 0;
    st->stats.frames++;
    st->stats.sat_word += cnt.sat_word;
    st->stats.unit_silent_slots += cnt.silent_slots;
    if (st->stats.sat_requant + st->stats.sat_imdct != sat0) flags |= MP3V2_F_SATURATED;   /* M-805 (sat_word sets it through the glue) */
    fi->consumed = h.frame_bytes;
    fi->spf = s == MP3V2_ST_DROPPED ? 0u : h.spf;
    fi->flags = (uint16_t)flags;
    fi->pregain_q15 = (uint16_t)pregain;
    return s;
}
