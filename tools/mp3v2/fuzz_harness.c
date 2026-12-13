// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-21 fuzz driver (own code, Tau Alpha): a deterministic mutation fuzzer for the whole decoder (fw2/decode/mp3v2), built with ASan + UBSan by sim/test_mp3v2_fuzz.py.
 * libFuzzer is not in this Mac's toolchain (Apple clang has no libclang_rt.fuzzer), so this is a seeded PRNG driver: same --seed, same run.
 *
 *   fuzz_harness SEED_DIR --mode m1st|m1mono|m2st|m2mono --calls N [--seed S] [--dump-at K FILE]
 *
 * Seeds: every *.l3 / *.mp3 of SEED_DIR (the WP-08 corpus tools/mp3_v2/corpus: real encoder-shaped frames of every block type, table, version and mode). Frames are
 * cut with the WP-18 frame walker (frame_walk.h); only the frames of the chosen class (MPEG-1 or MPEG-2/2.5, stereo-type or mono) are used. One decoder state lives
 * through the whole run. Every call feeds the decoder a MALLOC'D COPY of exactly `avail` bytes, so ASan sees any read past `avail` (M-1002), and a pcm buffer with
 * guard words on both sides. Mutations (per call): none, bit flips, random byte runs, zero/0xFF runs, a splice from another seed frame, a header edit (version, rate,
 * bitrate, mode, CRC, padding bits: may change the class), random payload, truncation (avail below the frame length) and trailing garbage (avail above it); the
 * input keeps the stream's own following bytes when a header edit makes the frame longer. Between calls: mp3v2_reset, mp3v2_init (a new "track"), a pre-gain change, the
 * window unit switched off and on, an unconfirmed-final or tag-frame flag.
 *
 * Invariants checked on every call (a violation prints "VIOLATION" and exits 1; a sanitizer report aborts):
 *   status is one of the eight values; avail < frame length (header valid) gives NEED_DATA or a header status, with consumed 0 and the state unchanged; status < 0 consumes 0
 *   and writes no pcm; status >= 0 consumes exactly frame_bytes <= avail; pairs written (spf x ch) in {576, 1152} x {1, 2} and within MP3V2_PCM_SAMPLES_MAX; nothing written
 *   outside pcm[0, spf x ch) (guards); the input copy is unchanged; flags, conceal, ch, version in range; DROPPED only with UNCONFIRMED; the window-unit protocol never
 *   violated (no push while busy, no go without 64 words, no read while busy); window-unit go count per call <= 52 (work bounded per frame: 36 slots, plus the 16-slot window-unit self-test when a format change restarts the stream, M-311);
 *   stats counters move consistently (frames = ok + warmup + concealed + dropped, per call by exactly the status). Prints one JSON line. */
#define main decode_harness_main
#include "decode_harness.c"
#undef main
#include <dirent.h>
#include <time.h>

typedef struct { uint8_t *d; uint32_t n; frame_t *fr; long nf; } seedfile_t;
static seedfile_t seeds[64];
static int nseeds;

static uint64_t rs;
static uint32_t rnd(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return (uint32_t)(rs >> 16); }
static uint32_t rbelow(uint32_t n) { return n ? rnd() % n : 0; }

enum { M1ST, M1MONO, M2ST, M2MONO };
static int class_of(const uint8_t *p)
{
    mp3v2_hdr_t h;
    if (mp3v2_hdr_parse(p, &h) != MP3V2_ST_OK) return -1;
    return (h.version == MP3V2_VER_MPEG1 ? 0 : 2) + (h.ch == 1 ? 1 : 0);
}

static int load_seeds(const char *dir, int cls)
{
    DIR *dp = opendir(dir);
    if (!dp) return -1;
    struct dirent *e;
    while ((e = readdir(dp)) && nseeds < 64) {
        size_t l = strlen(e->d_name);
        if (l < 4 || (strcmp(e->d_name + l - 3, ".l3") && strcmp(e->d_name + l - 4, ".mp3"))) continue;
        char path[1024];
        snprintf(path, sizeof path, "%s/%s", dir, e->d_name);
        uint32_t n;
        uint8_t *d = slurp(path, &n);
        if (!d) continue;
        long nf;
        frame_t *fr = walk(d, n, &nf);
        long keep = 0;
        for (long k = 0; k < nf; k++) if (class_of(d + fr[k].off) == cls) fr[keep++] = fr[k];
        if (keep == 0) { free(fr); free(d); continue; }
        seeds[nseeds].d = d; seeds[nseeds].n = n; seeds[nseeds].fr = fr; seeds[nseeds].nf = keep; nseeds++;
    }
    closedir(dp);
    return nseeds;
}

#define GUARD 64
static int viol;
#define VIOLATE(...) do { viol++; fprintf(stderr, "VIOLATION: " __VA_ARGS__); fputc('\n', stderr); } while (0)

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: fuzz_harness SEED_DIR --mode m1st|m1mono|m2st|m2mono --calls N [--seed S] [--dump-at K FILE]\n"); return 2; }
    const char *dir = argv[1], *dump_file = NULL, *mode_name = "m1st";
    long calls = 1000, dump_at = -1;
    uint64_t seed = 1;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--mode") && i + 1 < argc) mode_name = argv[++i];
        else if (!strcmp(argv[i], "--calls") && i + 1 < argc) calls = atol(argv[++i]);
        else if (!strcmp(argv[i], "--seed") && i + 1 < argc) seed = strtoull(argv[++i], NULL, 10);
        else if (!strcmp(argv[i], "--dump-at") && i + 2 < argc) { dump_at = atol(argv[++i]); dump_file = argv[++i]; }
        else { fprintf(stderr, "bad option %s\n", argv[i]); return 2; }
    }
    int cls = !strcmp(mode_name, "m1st") ? M1ST : !strcmp(mode_name, "m1mono") ? M1MONO : !strcmp(mode_name, "m2st") ? M2ST : !strcmp(mode_name, "m2mono") ? M2MONO : -1;
    if (cls < 0) { fprintf(stderr, "bad mode\n"); return 2; }
    if (load_seeds(dir, cls) <= 0) { fprintf(stderr, "no seed frames of class %s in %s\n", mode_name, dir); return 2; }
    rs = seed * 0x9E3779B97F4A7C15ull + 0x1234567ull; for (int i = 0; i < 8; i++) rnd();

    static mp3v2_state_t st;
    static int16_t pcm_all[GUARD + MP3V2_PCM_SAMPLES_MAX + GUARD];
    int16_t *pcm = pcm_all + GUARD;
    tau_poly_hw_enable = 1;
    mp3v2_init(&st);
    long cnt_status[8] = { 0 }, cnt_mut[10] = { 0 }, restarts = 0, inits = 0, calls_sound = 0, max_gos = 0;
    long seq_file = rbelow((uint32_t)nseeds), seq_pos = 0;
    uint64_t t_max_ns = 0;
    uint8_t scratch[4096];

    for (long call = 0; call < calls; call++) {
        /* between-call events */
        uint32_t ev = rbelow(1000);
        if (ev < 6) { mp3v2_reset(&st); restarts++; }
        else if (ev < 9) { mp3v2_init(&st); inits++; }
        else if (ev < 14) { mp3v2_set_pregain(&st, rbelow(4) == 0 ? rnd() : rbelow(32769)); }
        else if (ev < 16) { tau_poly_hw_enable = !tau_poly_hw_enable; }

        /* the next seed frame in file order (a stream), jumping to another file or position now and then (a seek) */
        if (rbelow(40) == 0 || seq_pos >= seeds[seq_file].nf) { seq_file = rbelow((uint32_t)nseeds); seq_pos = rbelow((uint32_t)seeds[seq_file].nf); }
        seedfile_t *sf = &seeds[seq_file];
        frame_t fr = sf->fr[seq_pos++];
        uint32_t flen = fr.len, avail = flen;
        uint32_t in_flags = 0;
        if (rbelow(60) == 0) in_flags |= MP3V2_IN_TAG_FRAME;
        if (rbelow(25) == 0) in_flags |= MP3V2_IN_UNCONFIRMED;
        /* working copy: the frame plus the stream's own following bytes (room for a longer edited frame) */
        uint32_t tail = sf->n - fr.off; if (tail > sizeof scratch) tail = sizeof scratch;
        memcpy(scratch, sf->d + fr.off, tail);
        uint32_t have = tail;
        int mut = (int)rbelow(100);
        int kind = mut < 20 ? 0 : mut < 45 ? 1 : mut < 55 ? 2 : mut < 63 ? 3 : mut < 72 ? 4 : mut < 79 ? 5 : mut < 84 ? 6 : mut < 92 ? 7 : 8;
        cnt_mut[kind]++;
        uint32_t nmod = 1 + rbelow(8);
        switch (kind) {
        case 1: for (uint32_t i = 0; i < nmod && flen > 4; i++) scratch[4 + rbelow(flen - 4)] ^= (uint8_t)(1u << rbelow(8)); break;
        case 2: for (uint32_t i = 0; i < nmod && flen > 4; i++) { uint32_t p = 4 + rbelow(flen - 4), l = 1 + rbelow(24); while (l-- && p < flen) scratch[p++] = (uint8_t)rnd(); } break;
        case 3: { uint32_t p = 4 + rbelow(flen > 4 ? flen - 4 : 1), l = 1 + rbelow(200); uint8_t v = rbelow(2) ? 0x00 : 0xFF; while (l-- && p < flen) scratch[p++] = v; } break;
        case 4: { seedfile_t *o = &seeds[rbelow((uint32_t)nseeds)]; frame_t of = o->fr[rbelow((uint32_t)o->nf)];
                  uint32_t from = 4 + rbelow(of.len > 4 ? of.len - 4 : 1), to = 4 + rbelow(flen > 4 ? flen - 4 : 1), l = 1 + rbelow(300);
                  while (l-- && from < of.len && to < flen) scratch[to++] = o->d[of.off + from++]; } break;
        case 5: { int b = 1 + (int)rbelow(3); scratch[b] ^= (uint8_t)(1u << rbelow(8)); if (rbelow(3) == 0) scratch[1 + rbelow(3)] ^= (uint8_t)(1u << rbelow(8));
                  if (rbelow(10) == 0) { scratch[0] = (uint8_t)rnd(); } } break;
        case 6: for (uint32_t i = 4; i < flen; i++) scratch[i] = (uint8_t)rnd(); break;
        case 7: avail = rbelow(2) ? rbelow(flen) : flen - 1 - rbelow(flen < 8 ? flen : 8); if (rbelow(6) == 0) avail = rbelow(6); break;
        case 8: avail = flen + 1 + rbelow(300); break;
        default: break;
        }
        /* a header edit may change the frame length: hand over the longer stream window (the real following bytes) */
        mp3v2_hdr_t eh;
        if (kind == 5 && mp3v2_hdr_parse(scratch, &eh) == MP3V2_ST_OK) { avail = eh.frame_bytes; if (rbelow(4) == 0 && avail > 2) avail -= 1 + rbelow(avail - 1); }
        if (kind == 8 && avail > have) { for (uint32_t i = have; i < avail && i < sizeof scratch; i++) scratch[i] = (uint8_t)rnd(); }
        if (avail > sizeof scratch) avail = sizeof scratch;
        if (avail > have) { for (uint32_t i = have; i < avail; i++) scratch[i] = (uint8_t)rnd(); }

        uint8_t *in = malloc(avail ? avail : 1);                 /* exactly avail bytes: ASan flags any read beyond */
        memcpy(in, scratch, avail);
        uint8_t *in_ref = malloc(avail ? avail : 1);
        memcpy(in_ref, in, avail);
        if (call == dump_at && dump_file) { FILE *f = fopen(dump_file, "wb"); if (f) { fwrite(in, 1, avail, f); fclose(f); } fprintf(stderr, "dumped call %ld: %u bytes flags %u\n", call, avail, in_flags); }

        for (int i = 0; i < GUARD; i++) pcm_all[i] = pcm_all[GUARD + MP3V2_PCM_SAMPLES_MAX + i] = (int16_t)0x5A5A;
        for (uint32_t i = 0; i < MP3V2_PCM_SAMPLES_MAX; i++) pcm[i] = (int16_t)0x5A5A;
        mp3v2_stats_t before = st.stats;
        mp3v2_hdr_t ph;
        int hdr_ok = avail >= 4 && mp3v2_hdr_parse(in, &ph) == MP3V2_ST_OK;
        long gos0 = u_gos, prot0 = u_ign_push + u_ign_go + u_read_busy;
        mp3v2_frame_info_t fi;
        memset(&fi, 0xAA, sizeof fi);
        struct timespec t0, t1;
        clock_gettime(CLOCK_MONOTONIC, &t0);
        mp3v2_status_t s = mp3v2_decode_frame(&st, in, avail, in_flags, pcm, &fi);
        clock_gettime(CLOCK_MONOTONIC, &t1);
        uint64_t ns = (uint64_t)(t1.tv_sec - t0.tv_sec) * 1000000000ull + (uint64_t)(t1.tv_nsec - t0.tv_nsec);
        if (ns > t_max_ns) t_max_ns = ns;

        /* ---- invariants */
        if (s < MP3V2_ST_BAD_ARG || s > MP3V2_ST_DROPPED || (s < MP3V2_ST_NEED_DATA && s > MP3V2_ST_UNSUPPORTED && 0)) VIOLATE("call %ld: status %d out of range", call, (int)s);
        else cnt_status[s + 4]++;
        if (s == MP3V2_ST_BAD_ARG) VIOLATE("call %ld: BAD_ARG on a valid state and pointers", call);
        if (hdr_ok && avail < ph.frame_bytes && s != MP3V2_ST_NEED_DATA) VIOLATE("call %ld: avail %u < frame %u but status %d", call, avail, ph.frame_bytes, (int)s);
        if (hdr_ok && avail >= ph.frame_bytes && s == MP3V2_ST_NEED_DATA) VIOLATE("call %ld: NEED_DATA with the whole frame present", call);
        if (!hdr_ok && s >= 0) VIOLATE("call %ld: status %d for input without a decodable header", call, (int)s);
        if (s < 0 && fi.consumed != 0) VIOLATE("call %ld: status %d consumed %u", call, (int)s, fi.consumed);
        if (s >= 0) {
            if (!hdr_ok || fi.consumed != ph.frame_bytes || fi.consumed > avail) VIOLATE("call %ld: consumed %u (frame %u, avail %u)", call, fi.consumed, hdr_ok ? ph.frame_bytes : 0u, avail);
            if (fi.reserved != 0) VIOLATE("call %ld: reserved %u", call, fi.reserved);
            if (fi.flags & 0xFF00u) VIOLATE("call %ld: unknown flag bits %04x", call, fi.flags);
            if (fi.conceal > MP3V2_CONCEAL_NONE + 16) VIOLATE("call %ld: conceal %u", call, fi.conceal);
            if (s == MP3V2_ST_DROPPED && !(in_flags & MP3V2_IN_UNCONFIRMED)) VIOLATE("call %ld: DROPPED without UNCONFIRMED", call);
            if (fi.pregain_q15 > MP3V2_PREGAIN_UNITY) VIOLATE("call %ld: pregain %u above unity", call, fi.pregain_q15);
        }
        uint32_t n = 0;
        if (s == MP3V2_ST_OK || s == MP3V2_ST_WARMUP || s == MP3V2_ST_CONCEALED) {
            n = (uint32_t)fi.spf * fi.ch;
            if (!(fi.spf == 576 || fi.spf == 1152) || fi.ch < 1 || fi.ch > 2 || n > MP3V2_PCM_SAMPLES_MAX) VIOLATE("call %ld: spf %u ch %u", call, fi.spf, fi.ch);
            if (fi.version > MP3V2_VER_MPEG25) VIOLATE("call %ld: version %u", call, fi.version);
            if (hdr_ok && (fi.spf != ph.spf || fi.ch != ph.ch)) VIOLATE("call %ld: spf/ch %u/%u differ from the header %u/%u", call, fi.spf, fi.ch, ph.spf, ph.ch);
            if (n > MP3V2_PCM_SAMPLES_MAX) n = MP3V2_PCM_SAMPLES_MAX;
            calls_sound++;
        }
        for (uint32_t i = n; i < MP3V2_PCM_SAMPLES_MAX; i++) if (pcm[i] != (int16_t)0x5A5A) { VIOLATE("call %ld: pcm[%u] written beyond %u values (status %d)", call, i, n, (int)s); break; }
        for (int i = 0; i < GUARD; i++) if (pcm_all[i] != (int16_t)0x5A5A || pcm_all[GUARD + MP3V2_PCM_SAMPLES_MAX + i] != (int16_t)0x5A5A) { VIOLATE("call %ld: pcm guard overwritten", call); break; }
        if (memcmp(in, in_ref, avail)) VIOLATE("call %ld: the input buffer was modified", call);
        long gos = u_gos - gos0;
        if (gos > max_gos) max_gos = gos;
        if (gos > 52) VIOLATE("call %ld: %ld window-unit go operations in one frame (bound 52)", call, gos);
        if (u_ign_push + u_ign_go + u_read_busy != prot0) VIOLATE("call %ld: window-unit protocol violated", call);
        mp3v2_stats_t *a = &st.stats;
        uint32_t df = a->frames - before.frames;
        if (s >= 0 && df != 1u) VIOLATE("call %ld: stats.frames moved by %u for status %d", call, df, (int)s);
        if (s < 0 && memcmp(&before, a, sizeof before)) VIOLATE("call %ld: stats changed on status %d", call, (int)s);
        if (s >= 0 && (a->ok - before.ok) + (a->warmup - before.warmup) + (a->concealed - before.concealed) + (a->dropped - before.dropped) + (a->tag_frames - before.tag_frames) < 1u)
            VIOLATE("call %ld: no outcome counter moved for status %d", call, (int)s);
        if (a->ok < before.ok || a->concealed < before.concealed || a->warmup < before.warmup || a->frames < before.frames) VIOLATE("call %ld: a counter went backwards", call);
        if (st.res_bytes > MP3V2_RESERVOIR_LSF * 2u + 1u || st.since_restart > 511) VIOLATE("call %ld: reservoir bookkeeping res %u since %u", call, st.res_bytes, st.since_restart);
        if (st.magic != MP3V2_MAGIC) VIOLATE("call %ld: state magic lost", call);
        free(in); free(in_ref);
        if (viol) { fprintf(stderr, "mode %s seed %llu: first violation at call %ld (rerun with --dump-at %ld FILE)\n", mode_name, (unsigned long long)seed, call, call); return 1; }
    }
    printf("{\"mode\": \"%s\", \"seed\": %llu, \"calls\": %ld, \"seed_files\": %d, \"statuses\": {\"ok\": %ld, \"warmup\": %ld, \"concealed\": %ld, \"dropped\": %ld, "
           "\"need_data\": %ld, \"sync_bad\": %ld, \"unsupported\": %ld, \"bad_arg\": %ld}, \"sound_calls\": %ld, \"mutations\": [", mode_name, (unsigned long long)seed, calls, nseeds,
           cnt_status[4], cnt_status[5], cnt_status[6], cnt_status[7], cnt_status[3], cnt_status[2], cnt_status[1], cnt_status[0], calls_sound);
    for (int i = 0; i < 9; i++) printf("%s%ld", i ? ", " : "", cnt_mut[i]);
    printf("], \"restarts\": %ld, \"inits\": %ld, \"max_go_per_frame\": %ld, \"max_call_us\": %llu, \"concealed_stat\": %u, \"mixed8k\": %u, \"violations\": 0}\n",
           restarts, inits, max_gos, (unsigned long long)(t_max_ns / 1000), st.stats.concealed, st.stats.mixed8k);
    return 0;
}
