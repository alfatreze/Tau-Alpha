// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 report page: the counter registry as a pixel grid (spec P9), so ONE screenshot carries every counter: `python3 tools/decode_tau_suite.py --grid shot.png --table`. */
#ifndef P2_REPORT_PAGE_H
#define P2_REPORT_PAGE_H
#include <stdint.h>
void report_page_set_payload(const uint8_t *p, uint32_t n);   /* the next draw shows this meter config (SR_T_METERCFG) instead of the counters, once */
extern uint32_t report_rows, report_len;   /* the last report: counters in it and its bytes (written by report_page.c only; Info REPORT ROWS / REPORT LEN) */
void report_page_draw(void);        /* snapshots the counters now and draws the whole screen (about 0.3 s) */
#endif
