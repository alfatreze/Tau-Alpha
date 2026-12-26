# Cymo: the audio output engine

Cymo is everything between the decoder and the Pocket's audio output: the buffer, volume, the conversion to 48 kHz and the change of
speed. The Pocket always runs its sound at 48 kHz, and most music is 44.1 kHz, so the conversion decides how clean the music is.

```text
 Mera / FLAC --> speed change --> ring in PSRAM --> FIFO --> gain --> resampler --> Halcyon EQ --> crossfeed --> 48 kHz, 16-bit
                 (firmware)      (about 1.1 s)              \_________________ hardware, in the FPGA _________________/
```

| Part | Where |
|---|---|
| Output ring, its writer and its hardware reader | `fw2/aout/aout.c`, `src/fpga/core/tau_pcm_ring.sv`, `pcm_fifo.v` |
| Volume, ReplayGain, fades | `src/fpga/core/tau_gain_stage.sv`, `fw2/cores/replaygain.h` |
| Resampler, and the logic that feeds it | `src/fpga/core/tau_cymo_resamp.sv`, `tau_cymo_feed.sv` |
| Crossfeed | `src/fpga/core/tau_crossfeed.sv` |
| Speed with the pitch kept | `fw2/cores/wsola_core.h`, `tempo_core.h` |

The equalizer in the middle has its own page: [HALCYON.md](HALCYON.md).

## The resampler

A polyphase filter converts 44.1 kHz to 48 kHz with the exact ratio 160:147: 160 filters of 32 taps each, 16-bit coefficients, one
multiplier. It works at 44.1 kHz and normal speed. Music that is already 48 kHz needs no conversion. Other sample rates, and MP3 played in
PITCH mode, repeat samples instead.

Measured on a Pocket with a 1 kHz tone in a 44.1 kHz file: the tone is 58.2 dB above noise and distortion together with the resampler,
and 27.8 dB with it switched off. The recording chain is part of both numbers.

The output has 18 bits, so peaks that rise above full scale between two samples reach the equalizer whole and are not clipped there.

## The ring

Decoded sound waits in a ring in PSRAM that holds about 1.1 seconds, and the hardware reads it without the processor. That is what
hides a slow card read, and what makes gapless playback possible: the next track is written right behind the last one.

## Volume, ReplayGain and fades

One hardware multiplier sets the level, and every change is a short ramp, so volume, pause, seek and track changes do not click.
ReplayGain comes from the tags in the file, by track or by album. It turns music down, and up by at most 6 dB, and up only when the file
also has a peak tag that shows there is room.

## Crossfeed

For headphones: each side gets a little of the other one, delayed by four samples and without the high notes (a 700 Hz filter), as it
would reach your ears from two speakers. Three strengths: MILD, MEDIUM, STRONG. A mono track passes unchanged. Design:
[CROSSFEED_SPEC.md](../features/audio/CROSSFEED_SPEC.md).

## Speed

For MP3 only.

| Mode | Speeds | How |
|---|---|---|
| PITCH | 0.85, 0.95, 1.10, 1.20, 1.30, 1.50, 1.75, 2.00x | the output rate changes, and the pitch with it |
| STRETCH | 1.10, 1.25, 1.50, 1.75, 2.00x | the pitch stays: overlapping pieces of the sound are joined where they fit best (WSOLA, fixed point) |

STRETCH at 2.00x uses all of the processor and may click.

## Limits

- The output is 48 kHz and 16-bit, which is what the Pocket takes from a core.
- FLAC plays at normal speed only.

## Verification

`make test-rtl-cymo-resamp`, `test-rtl-cymo-feed`, `test-rtl-gain-stage`, `test-rtl-pcm-ring` and `test-rtl-crossfeed` compare the hardware
with reference models, and most have deliberately broken variants that must fail. `sim/test_cymo_*.py` and `sim/test_wsola.py` cover the
models and the firmware side. Measurements on a Pocket are in [AUDIT_TRAIL.md](../../project/AUDIT_TRAIL.md) (B-713, B-717).

Design notes: [CYMO_AUDIO_ENGINE.md](../features/audio/CYMO_AUDIO_ENGINE.md), [CYMO_GAIN_STAGE_DESIGN.md](../features/audio/CYMO_GAIN_STAGE_DESIGN.md),
[PCM_RING_HW_DESIGN.md](../features/audio/PCM_RING_HW_DESIGN.md), [GAPLESS_SPEC.md](../features/audio/GAPLESS_SPEC.md),
[CYMO_TEMPO_INTEGRATION.md](../features/audio/CYMO_TEMPO_INTEGRATION.md).
