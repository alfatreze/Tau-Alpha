// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Loads a library index file with fw2/cores/library_core.h and prints "id key" for every track (fw2/cores/trackkey_core.h); with keys (hex) as more arguments, prints what
 * tk_resolve makes of each instead. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../fw2/cores/trackkey_core.h"
static uint8_t *file_; static uint32_t size_;
static int rd(void *ctx, uint32_t off, uint8_t *dst, uint32_t len) { (void)ctx; if (off + len > size_ || off + len < off) return 0; memcpy(dst, file_ + off, len); return 1; }
int main(int argc, char **argv)
{
    FILE *f = argc > 1 ? fopen(argv[1], "rb") : 0; if (!f) return 2;
    file_ = malloc(1u << 22); size_ = (uint32_t)fread(file_, 1, 1u << 22, f); fclose(f);
    static uint32_t win[LIB_WIN / 4u]; static lib_t l;
    const int e = lib_load(&l, rd, 0, (uint8_t *)win, malloc(1u << 22), 1u << 22);
    if (e) { fprintf(stderr, "load %d\n", e); return 1; }
    if (argc > 2) {
        static uint64_t want[256]; static uint16_t ids[256]; const uint32_t n = (uint32_t)argc - 2u;
        for (uint32_t i = 0; i < n && i < 256u; i++) want[i] = strtoull(argv[i + 2], 0, 16);
        tk_resolve(&l, want, n, ids);
        for (uint32_t i = 0; i < n; i++) printf("%u %u\n", i, ids[i]);
        return 0;
    }
    for (uint32_t i = 0; i < l.n_tracks; i++) printf("%u %012llx\n", i, (unsigned long long)tk_key(&l, i));
    printf("%u %012llx\n", l.n_tracks, (unsigned long long)tk_key(&l, l.n_tracks));   /* past the end: no key */
    return 0;
}
