// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness of fw2/cores/lyrics_core.h. argv: FILE KEYHEX [MS...]. Prints "none", or "flags N" then "ms hex" per line and "at MS index" per MS; "even N POS DUR" -> index;
 * "rows FILE KEYHEX MAXW BASE FROM TO" -> "row R line words" for each screen row, the width of a string being its length. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../fw2/cores/lyrics_core.h"
static uint8_t *file; static uint32_t fsz;
static int rd(void *c, uint32_t off, uint8_t *dst, uint32_t len) { (void)c; if ((uint64_t)off + len > fsz) return 0; memcpy(dst, file + off, len); return 1; }
static uint32_t width(const char *s) { return (uint32_t)strlen(s); }
static void load(const char *path)
{
    FILE *f = fopen(path, "rb"); if (!f) exit(2);
    fseek(f, 0, SEEK_END); fsz = (uint32_t)ftell(f); fseek(f, 0, SEEK_SET); file = malloc(fsz ? fsz : 1); if (fread(file, 1, fsz, f) != fsz) exit(2); fclose(f);
}
int main(int argc, char **argv)
{
    if (argc == 8 && !strcmp(argv[1], "rows")) {
        load(argv[2]); ly_ent_t r; uint16_t at[LY_MAX_LINES];
        if (!ly_find(rd, 0, strtoull(argv[3], 0, 16), &r)) return 2;
        uint8_t *p = malloc(r.len); memcpy(p, file + r.off, r.len);
        const uint32_t n = ly_lines(p, r.len, at, LY_MAX_LINES);
        for (int32_t row = atoi(argv[6]); row <= atoi(argv[7]); row++) {
            char t[64]; const int32_t line = ly_row(p, at, n, atoi(argv[5]), row, width, (uint32_t)atoi(argv[4]), t, sizeof t);
            printf("row %d %d %s\n", row, line, t);
        }
        return 0;
    }
    if (argc == 5 && !strcmp(argv[1], "even")) { printf("%d\n", ly_even((uint32_t)atoi(argv[2]), (uint32_t)atoi(argv[3]), (uint32_t)atoi(argv[4]))); return 0; }
    load(argv[1]);
    ly_ent_t e;
    if (!ly_find(rd, 0, strtoull(argv[2], 0, 16), &e) || (uint64_t)e.off + e.len > fsz) { puts("none"); return 0; }      /* (on the card that read fails) */
    uint8_t *p = malloc(e.len); memcpy(p, file + e.off, e.len);                 /* exactly the blob, so the sanitizer sees a read past it */
    uint16_t at[LY_MAX_LINES]; const uint32_t n = ly_lines(p, e.len, at, LY_MAX_LINES);
    printf("flags %u %u\n", e.flags, n);
    for (uint32_t i = 0; i < n; i++) { char t[256]; const uint32_t m = ly_text(p, at, i, t, sizeof t); printf("%u ", ly_ms(p, at, i)); for (uint32_t k = 0; k < m; k++) printf("%02x", (unsigned char)t[k]); puts(""); }
    for (int a = 3; a < argc; a++) printf("at %s %d\n", argv[a], ly_at(p, at, n, (uint32_t)strtoul(argv[a], 0, 10)));
    return 0;
}
