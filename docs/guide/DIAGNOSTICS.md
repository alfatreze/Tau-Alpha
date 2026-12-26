# Diagnostics

How Tau reports what it is doing inside, so that a problem can be described with numbers. Checked against Player 2
(`fw2/`, `fw2/diag_features.json`) for TAU 0.9 in B-1522.

Contents: [Two builds](#two-builds) · [The Report](#the-report-both-builds) · [About](#about-both-builds) ·
[Info](#info-diagnostic-build) · [Check](#check-diagnostic-build) · [Other switches](#other-diagnostics-switches) ·
[Sending results](#sending-results)

## Two builds

A release ships two cores on the same FPGA design:

- **TAU**, the normal build (`fw2/build.sh DIAG=0`): the player, the About page and the Report.
- **TAU Diagnostics** (`DIAG=1`; **TAU Preview Diagnostics** in a Preview release): the same player plus
  **Settings > DIAGNOSTICS** and **Settings > INFO**, and more counters in the Report. It shares TAU's music and library
  and keeps its own settings. Use TAU for everyday listening.

There is no Meter Sweep, Meter Trace, Decode Sweep or Stress page in Player 2; those belonged to the retired player.

## The Report (both builds)

**Select + Start** on Now Playing (or Settings > DIAGNOSTICS > REPORT) draws the **Report**: the player's counters packed
into a square grid of pixels in the middle of the screen. Take a Pocket screenshot (**Menu + Start**); the grid is read
exactly from the PNG. Any of A, B, X, Y, Up, Down returns; Select + Start again refreshes it.

```bash
python3 tools/decode_tau_suite.py --grid screenshot.png            # needs numpy and Pillow
python3 tools/decode_tau_suite.py --grid screenshot.png --table    # the counters as a table
```

Use the original PNG from `Memories/Screenshots/`, not a resized or recompressed copy. The grid format is in
`tools/tpg.py`. Tau Omega can decode it too.

## About (both builds)

**Settings > ABOUT** (**Select + B** in TAU): version and build, what is on the card (library, meters, themes, EQ presets), tracks played and time listened, health
(dropouts, errors), the state of the settings file (`ON: SAVED WHEN YOU QUIT`, or why it is not used), credits and licences.
Up/Down scroll, B goes back.

## Info (Diagnostic Build)

**Settings > INFO** or **Select + B**: every counter of the player, one row each (firmware and core version, the MP3 and
FLAC decoders, the audio ring and underruns, the draw engine, art, the library, meters and packs, settings, the SDRAM
soak, the wall clock). Up/Down scroll, B goes back. The rows are defined in `fw2/diagnostics/info_counters.c`; rows
inside `#if P2_DIAG` exist only in this build. The same table goes into the Report.

## Check (Diagnostic Build)

**Settings > DIAGNOSTICS > CHECK.** Start a track first (otherwise it says PLAY A TRACK FIRST), then **A** runs the
tests in order while the music plays. Each row ends PASS, FAIL or SKIP.

| Row | What it checks |
|---|---|
| FONT MEMORY | Glyphs drawn by the engine read back as the loaded font predicts (no audio needed) |
| ICONS | Three icons drawn through the palette blit read back as expected |
| AUDIO 20 S | 20 s of playback with no audio stall |
| TRACK CHANGES X6 | Six track skips land and the reader keeps up |
| STRETCH 1.10X / 1.50X / 2.00X | Time stretch at those speeds without a stall (MP3 only; SKIP on FLAC) |
| PITCH 1.10X / 1.50X / 2.00X | The same for pitch speed |
| GFX ISSUE | Measures how fast commands are issued to the draw engine (always passes; the numbers are in the Report) |
| BLIT OPS | **Blit Check**: rectangle, bar, copy, palette blit, scaled blit, alpha blend, palette reload order and a wide copy are drawn, read back and compared with values computed in the firmware |
| NAME MATRIX | Opens each file of the test set `name-test/matrix.tnm` (made by `tools/name_matrix.py`) by its accented path and checks it opened the right file; without that set it has nothing to run |

Keys: **A** run, **B** stop (or leave), **Y** run only NAME MATRIX (no track needed), **X** the SDRAM soak below. The
result is also in the Report (CHECK MASK).

**SDRAM soak.** **X** on the Check page steps the soak level: off, then 16 k, 64 k or 128 k write-and-read-back operations
a second on a 2 MiB SDRAM block far from the display buffers, beside whatever plays and draws. The bottom line shows
`X SOAK L<level> F<fails> P<passes>`; Info has the SOAK rows (fails must stay 0; the first bad address and values are
kept).

## Other DIAGNOSTICS switches

| Row | What it does |
|---|---|
| CYMO RESAMPLER | Turns the hardware resampler (track rate to the 48 kHz output) on or off |
| 16-BIT I2S SLOT | Switches the I2S output slot to 16 bits |
| ACCEPT ALL RATES | Lets FLAC above 48 kHz decode; it plays at 48 kHz speed (a measurement aid, not a feature) |
| REPORT | The Report, as above |

Test-only firmware, built on request and never shipped: the save probe (`fw2/build.sh SAVE_PROBE=1`,
`tools/package_dev_build.py --save-probe`) and the preset-read probe (`--preset-probe`).

## Sending results

Open an issue at <https://github.com/alfatreze/Tau-Alpha/issues> with:

1. Which core (TAU or TAU Diagnostics) and its version (About), and your Pocket firmware version.
2. What you did and what you expected.
3. Screenshots (**Menu + Start**, saved in `Memories/Screenshots/`): the Report, and for TAU Diagnostics the Check
   result. A screenshot taken while music plays can add one dropout to the counters.
4. The format of the music (MP3 or FLAC, bitrate, sample rate).

## Related

[User guide](USER_GUIDE.md) · [Technical specification](../specs/reference/TECHNICAL_SPEC.md) ·
[Performance](../specs/reference/PERFORMANCE.md) · [Developers](DEVELOPERS.md)
