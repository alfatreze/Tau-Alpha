// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The foreground-read guard: the interface a module below the transport (art: the preset files of fw2/art/mpreset_host.c) uses before a BLOCKING card read while music may
 * play. The card command channel and the 4 KB tag zone are shared with the music stream, so such a read first asks whether the audio can spare the time and then lets the
 * stream's read in flight finish. Owned by stream (the card channel's owner) as a port: the music transport implements it (fw2/transport/mp3play.c defines both as aliases of
 * mp3play_degrade_now / mp3play_io_quiesce, zero cost), so art needs no dependency on transport. A host harness provides its own. */
#ifndef P2_IO_GUARD_H
#define P2_IO_GUARD_H
#include <stdint.h>
uint32_t stream_io_degrade(void);    /* the governor's degrade level: 0 = the audio is comfortable, a blocking read may go ahead */
void     stream_io_quiesce(void);    /* let the music stream's read in flight finish and issue nothing new until the next pump */
#endif
