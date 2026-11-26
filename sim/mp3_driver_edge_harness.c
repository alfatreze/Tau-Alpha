/* Host harness for sim/test_mp3_driver_edge.py (WP-11 of Mera, the MP3 decoder v2): the CURRENT driver fw2/cores/mp3_frames_core.h over the real Helix decoder, the real stream
 * reader and a card model, as sim/p2_mp3_harness.c does, with two additions for the edge tests: a per-run pre-roll override (the number of frames decoded and dropped before a
 * seek target, instead of the constant MP3D_WARM) and more of the driver's state in the key=value report (first-frame offset, rate, kbps, vbr, toc).
 * Args: file out.pcm cap seed lat_us jit_us [seek_pair [nout_pairs [tail_pairs [warm_frames]]]]. warm_frames -1 (default) keeps MP3D_WARM.
 * Writes the interleaved int16 PCM exactly as the driver's blocks describe it (pairs x the block's own channel count), prints key=value lines. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mp3_frames_core.h"
static uint32_t lcg(uint32_t *x) { *x = *x * 1664525u + 1013904223u; return *x >> 8; }
int main(int argc, char **argv)
{
    if (argc < 7) return 2;
    FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
    fseek(f, 0, SEEK_END); uint32_t fsz = (uint32_t)ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *file = malloc(fsz + 8); if (fread(file, 1, fsz, f) != fsz) return 2; fclose(f);
    FILE *o = fopen(argv[2], "wb");
    uint32_t seek_to = argc > 7 ? (uint32_t)atoi(argv[7]) : 0u, nout = argc > 8 ? (uint32_t)atoi(argv[8]) : 0u, tail_skip = argc > 9 ? (uint32_t)atoi(argv[9]) : 0u;
    int warm = argc > 10 ? atoi(argv[10]) : -1;
    int seeked = 0, seeked_tail = 0, plan_ok = 0; mp3_seek_t pl = {0, 0, 0}; uint32_t got = 0;
    uint32_t cap = (uint32_t)atoi(argv[3]), seed = (uint32_t)atoi(argv[4]), lat = (uint32_t)atoi(argv[5]), jit = (uint32_t)atoi(argv[6]);
    static uint8_t ring[65536]; static stream_t s; static mp3d_t d; uint32_t rng = seed * 2654435761u + 1u;
    stream_init(&s, cap, 0x7FFFFFFFu); stream_open(&s, 0, fsz, 0);
    if (!mp3d_open(&d, MP3InitDecoder())) return 3;
    d.file_size = fsz;
    struct { int busy; io_req_t r; uint64_t done_at; } card = {0};
    uint64_t t = 0; int status = 0; uint32_t blocks = 0, need = 0, blk_ch_changes = 0, last_ch = 0;
    while (t < 600000000ull) {
        io_result_t res = IO_PENDING;
        if (card.busy && t >= card.done_at) {
            for (uint32_t i = 0; i < card.r.len; i++) ring[(card.r.dst + i) % cap] = file[card.r.off + i];
            res = IO_OK; card.busy = 0;
        }
        io_req_t rq;
        if (stream_pump(&s, (uint32_t)t, res, &rq)) { card.busy = 1; card.r = rq; card.done_at = t + lat + (jit ? lcg(&rng) % jit : 0); }
        pcm_blk_t b;
        mp3d_step_t st = mp3d_step(&d, &s, ring, &b);
        if (st == MS_BLOCK && tail_skip && !seeked_tail) { seeked_tail = 1; mp3d_set_tail(&d, tail_skip); }
        if (st == MS_BLOCK && seek_to && !seeked) {
            seeked = 1;
            uint32_t S0 = d.trimmed ? d.trim.S : 0u;
            if (warm >= 0 && d.spf) {                                   /* the plan always rewinds MP3D_WARM frames: shift the target by the difference, then restore the true landing */
                int64_t adj = (int64_t)seek_to + ((int64_t)MP3D_WARM - (int64_t)warm) * (int64_t)d.spf;
                if (adj < 0) adj = 0;
                plan_ok = mp3d_plan_seek(&d, (uint32_t)adj, &pl);
                pl.skip_before = seek_to + S0;
            } else plan_ok = mp3d_plan_seek(&d, seek_to, &pl);
            if (!plan_ok || !mp3d_seek(&d, &s, &pl)) { status = 3; break; }
            continue;
        }
        if (st == MS_BLOCK) {
            uint32_t n = b.pairs; if (nout && got + n > nout) n = nout - got;
            fwrite(b.pcm, sizeof(int16_t), n * b.ch, o); blocks++; got += n;
            if (last_ch && b.ch != last_ch) blk_ch_changes++;
            last_ch = b.ch;
            if (nout && got >= nout) { status = 1; break; }
        }
        else if (st == MS_EOF) { status = 1; break; }
        else if (st == MS_ERROR) { status = 2; break; }
        else need++;
        t += 50;
    }
    fclose(o);
    printf("plan_ok=%d\nplan_off=%u\nplan_frame=%u\nstatus=%d\nblocks=%u\nneed=%u\npairs_out=%u\npairs_total=%u\nch=%u\nrate=%u\nkbps=%u\nspf=%u\ntrimmed=%d\nerrors=%u\nresyncs=%u\nskipped=%u\ntag=%u\nframes=%u\nxing=%u\ndelay=%u\npad=%u\nstarved=%u\nfirst_off=%u\nvbr=%u\nhas_toc=%u\nwarm_default=%u\n",
           plan_ok, pl.byte_off, pl.frame_idx, status, blocks, need, d.pairs_out, d.pairs_total, d.ch, d.rate, d.kbps, d.spf, d.trimmed, d.errors, d.resyncs, d.skipped_bytes, d.tag_bytes, d.frame_idx, d.xing_frames, d.delay, d.pad, s.starved, d.first_off, d.vbr, d.has_toc, (unsigned)MP3D_WARM);
    return 0;
}
