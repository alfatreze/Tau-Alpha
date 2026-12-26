// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness for fw2/cores/ustate_file_core.h: the firmware's user-state code against a RAM model of the 131,072-byte slot. usage:
 *   harness <file.bin|-> <out.bin> <tear_after_writes|-1> commit <lib_build> <plst: hex|-(empty)|=(keep)> [edit ...]   edits F:track:on  P:track:day  L:secs  S:key:plays:flag:day ; prints "ret="
 *   harness <file.bin|-> <out.bin> -1 get <lib_build> <track> [track ...]      prints "active= locked= stale= listen=" then one "track:fav:count:day" per track
 * tear_after_writes models a Quit or power cut in the middle of the update: later writes are dropped. An address outside the slot is an error. sim/test_p2_ustate_file.py drives it. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#define US_FN static
#include "../fw2/cores/ustate_file_core.h"
#define WORDS (2u * US_BANK_WORDS)
static uint32_t mem[WORDS]; static uint32_t idx_; static long writes, tear = -1;
static void io_seek(uint32_t w) { if (w >= WORDS) { fprintf(stderr, "seek out of range %u\n", w); exit(9); } idx_ = w; }
static uint32_t io_rd(void) { if (idx_ >= WORDS) { fprintf(stderr, "read out of range\n"); exit(9); } return mem[idx_++]; }
static void io_wr(uint32_t v) { if (idx_ >= WORDS) { fprintf(stderr, "write out of range\n"); exit(9); } if (tear < 0 || writes < tear) mem[idx_] = v; writes++; idx_++; }
static uint8_t raw[WORDS * 4], plst[2u * US_BANK_BYTES]; static us_edit_t ed[8192];
static uint32_t num(char **s) { const uint32_t v = (uint32_t)strtoul(*s, s, 0); if (**s == ':') (*s)++; return v; }
int main(int argc, char **argv)
{
    if (argc < 6) return 2;
    if (strcmp(argv[1], "-")) { FILE *f = fopen(argv[1], "rb"); if (!f) return 3; if (fread(raw, 1, sizeof raw, f) != sizeof raw) return 3; fclose(f); }
    for (uint32_t i = 0; i < WORDS; i++) mem[i] = raw[4*i] | raw[4*i+1] << 8 | raw[4*i+2] << 16 | (uint32_t)raw[4*i+3] << 24;
    tear = atol(argv[3]);
    const us_io_t io = { io_seek, io_rd, io_wr };
    us_scan_t s; us_scan(&io, &s);
    const uint32_t lib = (uint32_t)strtoul(argv[5], 0, 0);
    if (!strcmp(argv[4], "commit") && argc >= 7) {
        const uint8_t *pl = 0; uint32_t plen = 0, n = 0;
        if (strcmp(argv[6], "=")) {
            const char *h = strcmp(argv[6], "-") ? argv[6] : "";
            plen = (uint32_t)strlen(h) / 2u;
            for (uint32_t i = 0; i < plen; i++) { unsigned v; sscanf(h + 2u * i, "%2x", &v); plst[i] = (uint8_t)v; }
            pl = plst;
        }
        for (int a = 7; a < argc && n < 8192u; a++, n++) {
            char *p = argv[a] + 2; us_edit_t *e = &ed[n]; memset(e, 0, sizeof *e);
            if (argv[a][0] == 'F') { e->kind = US_E_FAV; e->a = num(&p); e->flag = (uint8_t)num(&p); }
            else if (argv[a][0] == 'P') { e->kind = US_E_PLAY; e->a = num(&p); e->day = (uint16_t)num(&p); }
            else if (argv[a][0] == 'L') { e->kind = US_E_LISTEN; e->a = num(&p); }
            else { e->kind = US_E_SOVF; char *end; const unsigned long long k = strtoull(p, &end, 0); p = *end ? end + 1 : end; e->a = (uint32_t)k; e->b = num(&p) | (uint32_t)(k >> 32) << 16; e->flag = (uint8_t)num(&p); e->day = (uint16_t)num(&p); }
        }
        printf("ret=%d\n", us_commit(&io, &s, lib, ed, n, pl, plen));
    } else if (!strcmp(argv[4], "get")) {
        printf("active=%d locked=%d stale=%d listen=%u", s.active, s.locked, us_stale(&s, lib), us_listen_get(&io, &s));
        for (int a = 6; a < argc; a++) {
            const uint32_t t = (uint32_t)strtoul(argv[a], 0, 0); uint32_t c, d; us_stat_get(&io, &s, t, &c, &d);
            printf(" %u:%d:%u:%u", t, us_fav_get(&io, &s, t), c, d);
        }
        printf("\n");
    } else return 2;
    for (uint32_t i = 0; i < WORDS; i++) { raw[4*i] = mem[i]; raw[4*i+1] = mem[i] >> 8; raw[4*i+2] = mem[i] >> 16; raw[4*i+3] = mem[i] >> 24; }
    FILE *o = fopen(argv[2], "wb"); if (!o) return 3; fwrite(raw, 1, sizeof raw, o); fclose(o);
    return 0;
}
