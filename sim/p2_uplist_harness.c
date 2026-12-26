// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Drives fw2/cores/uplist_core.h: "new" | "c NAME" | "r I NAME" | "d I" | "a I KEYHEX" | "x I K" | "m I K D" (D 0 up 1 down) | "v HEXBYTES" (load and validate). Prints "ret HEX valid [default name]". */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../fw2/cores/uplist_core.h"
int main(void)
{
    static uint8_t buf[UL_CAP + 16]; static char line[24000], arg[22000]; ul_t u = { buf, 0 }; unsigned i, k, d; char cmd[8];
    ul_clear(&u);
    while (fgets(line, sizeof line, stdin)) {
        long r = 0;
        if (sscanf(line, "%7s", cmd) != 1) continue;
        if (!strcmp(cmd, "new")) ul_clear(&u);
        else if (!strcmp(cmd, "c") && sscanf(line, "%*s %63[^\n]", arg) == 1) r = ul_create(&u, arg);
        else if (!strcmp(cmd, "r") && sscanf(line, "%*s %u %63[^\n]", &i, arg) == 2) r = ul_rename(&u, i, arg);
        else if (!strcmp(cmd, "d") && sscanf(line, "%*s %u", &i) == 1) r = ul_delete(&u, i);
        else if (!strcmp(cmd, "a") && sscanf(line, "%*s %u %63s", &i, arg) == 2) r = ul_add(&u, i, strtoull(arg, 0, 16));
        else if (!strcmp(cmd, "x") && sscanf(line, "%*s %u %u", &i, &k) == 2) r = ul_remove(&u, i, k);
        else if (!strcmp(cmd, "m") && sscanf(line, "%*s %u %u %u", &i, &k, &d) == 3) r = (long)ul_move(&u, i, k, d ? 1 : -1);
        else if (!strcmp(cmd, "v")) {
            arg[0] = 0; (void)sscanf(line, "%*s %21999s", arg); u.len = (uint32_t)strlen(arg) / 2u;
            for (uint32_t b = 0; b < u.len && b < sizeof buf; b++) { unsigned v; sscanf(arg + 2u * b, "%2x", &v); buf[b] = (uint8_t)v; }
            r = ul_valid(&u);
        } else return 2;
        char name[64] = "";
        if (ul_valid(&u)) ul_default_name(&u, name);
        printf("%ld ", r); for (uint32_t b = 0; b < u.len; b++) printf("%02x", buf[b]); printf(" %d [%s]\n", ul_valid(&u), name);
    }
    return 0;
}
