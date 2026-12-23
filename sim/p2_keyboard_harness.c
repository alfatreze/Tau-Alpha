// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Drives fw2/cores/keyboard_core.h: "open LAYOUT [text]" | "key NAME MS" | "tick MS". Prints "ret layout sel pend shift [text]" per command. */
#include <stdio.h>
#include <string.h>
#include "../fw2/cores/keyboard_core.h"
int main(void)
{
    static const char *const names[] = { "up", "down", "left", "right", "press", "del", "space", "case", "layout", "done" };
    static kb_t k; char line[128], cmd[16], arg[64]; unsigned v;
    while (fgets(line, sizeof line, stdin)) {
        int r = 0; arg[0] = 0;
        if (sscanf(line, "%15s", cmd) != 1) continue;
        if (!strcmp(cmd, "open") && sscanf(line, "%*s %u %63[^\n]", &v, arg) >= 1) kb_open(&k, arg, v);
        else if (!strcmp(cmd, "key") && sscanf(line, "%*s %63s %u", arg, &v) == 2) { int i = 0; while (i < 10 && strcmp(arg, names[i])) i++; if (i == 10) return 2; r = kb_key(&k, i, v); }
        else if (!strcmp(cmd, "tick") && sscanf(line, "%*s %u", &v) == 1) r = kb_tick(&k, v);
        else return 2;
        printf("%d %u %u %u %u [%s]\n", r, k.layout, k.sel, k.pend, k.shift, k.text);
    }
    return 0;
}
