// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The pack watchdog's assembly entry points in fw2/platform/start.S (platform-internal: only platform.c's wd_run uses them). */
#ifndef P2_START_H
#define P2_START_H
#include <stdint.h>
int  wd_save(uint32_t *jb);          /* a minimal setjmp: saves ra, sp, s0..s11 into jb[14]; returns 0, or 1 when the watchdog interrupt resumed here */
void wd_irq_on(void);                /* open the CPU timer interrupt (the watchdog's) for the guarded window */
void wd_irq_off(void);
#endif
