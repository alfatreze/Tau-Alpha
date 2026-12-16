// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The narrow, read-only view of the music transport that the meter host needs (no types beyond stdint, so a host harness copies this one file). mp3play.h includes it. */
#ifndef P2_MP3PLAY_STATUS_H
#define P2_MP3PLAY_STATUS_H
#include <stdint.h>
uint32_t mp3play_degrade_now(void);   /* the governor's meter degrade level 0..3 (cores/governor_core.h gov_degrade): 0 NORMAL */
uint32_t mp3play_paused_now(void);    /* 1 when nothing is being heard (stopped or held) */
/* Let the media stream's command in flight finish and issue nothing new until the next pump: the one card command channel is then free for a blocking job (the cover load, a preset file). */
void mp3play_io_quiesce(void);
#endif
