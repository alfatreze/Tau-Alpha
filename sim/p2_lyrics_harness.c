// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness of fw2/cores/lyrics_core.h. argv: FILE KEYHEX [MS...]. Prints "none", or "flags N" then "ms hex" per line and "at MS index" per MS; "even N POS DUR" -> index. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../fw2/cores/lyrics_core.h"
static uint8_t *file; static uint32_t fsz;
static int rd(void *c, uint32_t off, uint8_t *dst, uint32_t len) { (void)c; if ((uint64_t)off + len > fsz) return 0; memcpy(dst, file + off, len); return 1; }
int main(int argc, char **argv)
{
    if (argc == 5 && !strcmp(argv[1], "even")) { printf("%d\n", ly_even((uint32_t)atoi(argv[2]), (uint32_t)atoi(argv[3]), (uint32_t)atoi(argv[4]))); return 0; }
    FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
    fseek(f, 0, SEEK_END); fsz = (uint32_t)ftell(f); fseek(f, 0, SEEK_SET); file = malloc(fsz ? fsz : 1); if (fread(file, 1, fsz, f) != fsz) return 2; fclose(f);
    ly_ent_t e;
    if (!ly_find(rd, 0, strtoull(argv[2], 0, 16), &e) || (uint64_t)e.off + e.len > fsz) { puts("none"); return 0; }      /* (on the card that read fails) */
    uint8_t *p = malloc(e.len); memcpy(p, file + e.off, e.len);                 /* exactly the blob, so the sanitizer sees a read past it */
    uint16_t at[LY_MAX_LINES]; const uint32_t n = ly_lines(p, e.len, at, LY_MAX_LINES);
    printf("flags %u %u\n", e.flags, n);
    for (uint32_t i = 0; i < n; i++) { char t[256]; const uint32_t m = ly_text(p, at, i, t, sizeof t); printf("%u ", ly_ms(p, at, i)); for (uint32_t k = 0; k < m; k++) printf("%02x", (unsigned char)t[k]); puts(""); }
    for (int a = 3; a < argc; a++) printf("at %s %d\n", argv[a], ly_at(p, at, n, (uint32_t)strtoul(argv[a], 0, 10)));
    return 0;
}
