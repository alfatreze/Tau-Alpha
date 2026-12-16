// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/flac2_core.h -- the Player 2 FLAC decoder core (spec: docs/specs/features/flac/FLAC_DECODER_V2_REVIEW.md section 5), written from RFC 9639, NOT from fw/flac.c. Pure (no I/O, no malloc, no globals) and
 * host-tested (sim/test_p2_flac2.py) against independent encoders/oracles.
 *
 * Shape: a RESUMABLE decoder. The caller owns the input. Every call is given a window of bytes and returns how far it consumed; the decoder keeps only a small bit reservoir between calls, so the
 * input may arrive in pieces of any size. Every unit of work is ATOMIC: it either completes or returns F2_NEED having consumed NOTHING (the reservoir and window pointer are restored), so the caller
 * can present more bytes and call again. Output is identical for any slicing of the work and any chunking of the input (the property sim/test_p2_flac2.py proves with random sequences).
 *
 * The core is four headers, each including the one before: flac2_bits.h (bit reader, Rice residual), flac2_frame.h (predictors, CRCs, STREAMINFO, frame header,
 * frame decoder), flac2_open.h (frame search, timeline, recovery, file open), flac2_seek.h (seek table, seeking). Include this one. */
#ifndef FLAC2_CORE_H
#define FLAC2_CORE_H
#include "flac2_seek.h"
#endif
