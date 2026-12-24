// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The menu language's lookup for built-in strings, reachable from layers that may not include gfx/ (a list row is composed before it is drawn). gfx/gfx.c owns
 * the variable; 0 means English. */
#ifndef P2_TRSTR_CORE_H
#define P2_TRSTR_CORE_H
extern const char *(*gfx_tr)(const char *s);
static inline void gfx_set_tr(const char *(*tr)(const char *s)) { gfx_tr = tr; }
static inline const char *gfx_str(const char *s) { return gfx_tr ? gfx_tr(s) : s; }
#endif
