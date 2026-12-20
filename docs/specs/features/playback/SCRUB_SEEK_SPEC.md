# Scrub seek (Now Playing, hold Left/Right)

Status: **core and wiring written and host-tested (B-1318, B-1320); not run on a Pocket.** Owner defaults chosen 2026-12-17: the old audio keeps playing during a scrub, a scrub clamps at the end, SEEK STEP stays as the single-step size.

## 1. Why

Today a held Left/Right (after 0.4 s) makes a **real seek every 250 ms** (`fw2/app/main_player.c`, 5 s, then 10 s, then 30 s a step). Each one is a full `do_seek` in `fw2/transport/mp3play.c`: wait for the output to mute, flush the audio and the timeline, reopen the SD stream, let the decoder pre-roll 3 to 24 frames (D-C08, D-C10), fade in. Four of those a second starve the stream, so playback stalls until it recovers. Four more faults:

1. A request that arrives before the previous seek has settled is dropped (`mp.seek_ign`), so the jumps are uneven.
2. The target is `cur_pos` plus the step, and `cur_pos` is the *heard* position, which lags right after a seek: repeated seeks start from a stale point.
3. The step does not depend on the track: 30 s is slow in a 3 hour book and large in a 2 minute track.
4. Seeking forward past the end wraps to 0 (`seek_target`), which is surprising in the middle of a hold.
5. Settings > PLAYBACK > SEEK STEP (10 / 30 / 60 / 120 s) is stored (`mp.seek_idx`) but nothing reads it.

## 2. Behaviour

| Key action on Now Playing | Result |
|---|---|
| Tap Left/Right (release before 400 ms) | previous / next track, unchanged |
| Hold 400 ms to 1 s, release | **one** seek of SEEK STEP in that direction (the bar jumps at 400 ms, the seek happens at release); the jump is capped at one eighth of the track, never below 3 s (`SCRUB_STEP_DIV`, `SCRUB_STEP_MIN`; owner, 2026-12-20: 30 s was too much on a 70 s track), so a 4 minute or longer track keeps the full step |
| Hold longer than 1 s | the bar keeps moving, slowly at first, faster the longer the key is held; **one** seek to where it stopped, at release |
| Select + Left/Right | unchanged: 1 s (`MPA_SEEK`, relative) |

While the key is down **nothing touches the decoder or the SD stream**: the old audio keeps playing, the bar and the clock show the virtual position (`scrub_pos`). At release one absolute seek goes to the transport. Holding Left or Right is one hold: the other direction is ignored until release.

### 2.1 Timeline (ms from the key press)

| 0 | 400 | 1000 | 4000 |
|---|---|---|---|
| press | `scrub_begin`: step jump (position = heard position ± SEEK STEP, clamped) | position starts to move (`SCRUB_DELAY_MS` 600 after the begin) | speed reaches this track's top speed (`SCRUB_RAMP_MS` 3000 after first movement) |

### 2.2 Speed

Speed is milliseconds of track per second of real time. It climbs **geometrically** (so it feels even, not a sudden jump) from `SCRUB_VMIN` = 5 s per second to the track's own top speed:

* top speed = track length / 8, at least 10 s per second (`SCRUB_VFLOOR`), at most 8000 s per second (`SCRUB_VCAP`, keeps the integer maths inside 32 bits);
* `speed(t) = 5 s * 2^(t * octs / 3 s)`, clamped to the top speed, where `octs` = ceil(log2(top / 5 s)), at least 1. An integer table of 2^(k/32) replaces `pow`.

| Track | Top speed | Octaves | End to end (forward from 0, ticks of 16 ms) |
|---|---|---|---|
| 1 min | 10 s/s | 1 | 7.3 s |
| 2 min | 15 s/s | 2 | 9.5 s |
| 3 min | 22 s/s | 3 | 9.6 s |
| 10 min | 75 s/s | 4 | 10.5 s |
| 1 h | 450 s/s | 7 | 10.8 s |
| 3 h | 1350 s/s | 9 | 10.8 s |
| 10 h | 4500 s/s | 10 | 11.1 s |

So any track can be crossed in about 7 to 11 s of holding, a short track is not crossed in a flash, and a book is not a crawl. Over about 100 hours the cap applies (about 45 s end to end). A frame longer than 250 ms counts as 250 ms (`SCRUB_DT_MAX`), so one stalled UI frame cannot throw the position.

### 2.2a After the release (B-1346)

At the release the seek goes to the transport, which takes a moment (mute, flush, reopen the stream); the heard position stays the old one until the new audio is heard. The bar and the clock therefore **keep showing the scrub target** (`scrub_hold_t`, `cores/scrub_core.h`) until the heard position is within 2 s of it, the track changes or 3 s have passed. Without it they jumped back to the old position for that moment (owner report on DEV 256). While a seek is pending (the scrub and this hold) the progress bar shows **two bars** (B-1351): the playing position keeps moving in the accent (upper half) and the seek target is a second bar in a subdued tone, the accent mixed into the panel colour (lower half), so the two can be told apart; the clock shows the target.

### 2.3 Edges

Forward stops at the end minus 1 s (`SCRUB_END_MS`); backward stops at 0; a track shorter than 1 s stays at 0. A scrub never wraps and never changes track; the seek at release is an ordinary seek, so the track ends by itself afterwards as usual. Select + Right (1 s) keeps its present wrap behaviour until the owner decides otherwise.

## 3. The seek request (transport side)

`seek_req_t` (same header): one slot, **latest wins**. `do_seek` now takes an absolute target and the request is kept while the transport is not ready (not `MPS_DEC`, no current valid track, a gapless boundary), polled once per pump pass, and dropped after `SEEK_REQ_TRIES` (200) polls, counted as `seek_ign`. This removes faults 1 and 2. Absolute target in pairs: `scrub_ms_to_pairs(ms, mp.rate)`; the transport clamps again against its own `pairs_total`.

## 4. Interface (`fw2/cores/scrub_core.h`, pure, host-tested)

`scrub_begin(&s, pos_ms, total_ms, dir, step_ms)`, `scrub_tick(&s, dt_ms)` (each UI frame, returns the position), `scrub_pos(&s)`, `scrub_ms_to_pairs`, `seek_req_post/take`. No clock, no registers, no float. SEEK STEP is read from `mp.seek_idx` (10 / 30 / 60 / 120 s; default index 0 = 10 s (owner, 2026-12-17)).

## 5. Wiring (B-1320)

1. `fw2/cores/scrub_core.h` also holds the Left/Right key state machine `scrub_keys()` (tap, short hold, long hold, cancel, commit), so it is host-tested; `fw2/ui/nowplaying.c` `nowplaying_lr()` calls it once per loop pass (that file is in the cold image, so the hot heap gap pays about 320 B) and `fw2/app/main_player.c` only receives the tap.
2. `fw2/transport/mp3play.c`: `MPA_SEEK_ABS` posts the one-slot request; `seek_req_poll()` sends it in the pump when `seek_ready()`; `seek_apply()` is the old seek body shared by MP3 and FLAC; the request and a scrub in progress are dropped at a track start (`track_start.c`). `mp3play_scrub_set()` publishes the scrub position; `np_info_t` carries `scrub` and `pos_shown`.
3. Now Playing and the fullscreen meter draw the clock and the bar from `pos_shown`; while scrubbing the bar and the clock use the text colour instead of the accent. Settings > Controls says "SCRUB SEEK"; `docs/guide/USER_GUIDE.md` follows.
4. Diagnostic Build counters: `MP SCRUBS`, `MP SEEK WAIT` (next to `MP SEEKS`, `MP SEEK IGN`).

## 6. Hardware test plan (Pocket, judged by feel and by the counters)

Tap; a hold of 0.5 s (a pure step, each SEEK STEP value); a hold of 3 s and of 10 s on a 3 minute CBR MP3, a VBR MP3 without a Xing table (does the sound land where the bar stopped?), a FLAC, a 3 hour audiobook; reverse mid-track; hold to the start and to the end; 20 scrubs in a row (no stall, no `ACCT ERR/BAD` growth); tempo 1.5x; pause and scrub; a seek in the last seconds then the natural track end. Measure the time from release to sound, and compare `seek_to` with the heard position.

## 7. Risks and open points

* MP3 without a seek table: the time-to-byte mapping is approximate, so the landing point may differ from the bar by a second or two on VBR files. Measured in the Pocket test.
* The audible-preview variant (a short seek every 0.5 to 1 s while scrubbing) was left out because it brings back the stream load that caused the stalls; it can be added later behind the same core.
* Whether Select + Right keeps its wrap, and whether L1/R1 should get a fixed 30 s / 1 min jump for audiobooks: owner's call, not part of this change.
