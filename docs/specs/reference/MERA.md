# Mera: the MP3 decoder

Mera decodes every MP3 that Tau plays. It is Tau's own code, written from the MPEG audio standards (ISO 11172-3 and 13818-3) for a
small processor without floating point, with the last and heaviest step done by a hardware unit in the FPGA. Its structure follows
minimp3 (public domain, CC0), which also serves as a reference in the tests.

| Part | Where |
|---|---|
| Header, side information, bit reservoir, scale factors | `fw2/decode/mp3v2/front_a.c` |
| Huffman decoding, fused with requantisation | `fw2/decode/mp3v2/front_b.c` |
| Stereo (mid/side, intensity), short-block reorder | `fw2/decode/mp3v2/front_c.c` |
| Alias reduction, inverse MDCT, block windows, overlap | `fw2/decode/mp3v2/imdct.c` |
| 32-point DCT | `fw2/decode/mp3v2/dct32.c` |
| Synthesis window (hardware) and its driver | `src/fpga/core/tau_mp3_poly.sv`, `fw2/decode/mp3v2/unit_glue.c` |
| The frame loop and damaged-frame handling | `fw2/decode/mp3v2/mp3v2_decode.c` |
| Finding frames, tags, gapless trim, seek plan | `fw2/cores/mp3_frames_core.h`, `fw2/cores/mp3_trim.h` |
| The rules it must keep | [MP3_V2_CONTRACT.md](MP3_V2_CONTRACT.md) |

## What it plays

- MPEG-1, MPEG-2 and MPEG-2.5 **Layer III**, 8 to 48 kHz, constant or variable bitrate.
- Mono, stereo, dual mono and joint stereo (mid/side and intensity), with long, short and mixed blocks.
- **Gapless**: the encoder's delay and padding (the LAME tag) are cut off, so albums play without a pause between tracks.
- **Exact seeking**: it starts decoding a few frames before the target, so the sound is right from the first sample you hear. Files
  with variable bitrate use the table that the sync tools put in the library.

Not supported: free-format streams, and Layers I and II.

## How it works

1. The frame driver finds the next whole frame in the compressed ring. A sync word counts only if the frame after it agrees.
2. The front end unpacks the frame into a spectrum of fixed-point numbers. Huffman decoding and requantisation happen in one pass, so
   each value is touched once.
3. The back end turns the spectrum into 32 subbands: inverse MDCT, overlap with the previous block, then a 32-point DCT.
4. The hardware unit applies the 512-tap window and produces the samples, while the processor goes on.

Everything is integer arithmetic on the RV32IM processor: no floating point and no heap. The state is about 10 KB.

**Damaged files.** A frame that cannot be decoded becomes silence of the same length, and the next good frames continue in place, so
the clock and the seek bar stay right.

**Without the hardware unit** the player falls back to software: the unit is tested at start and used only when it answers correctly.

## How accurate it is

The 16-bit output is never more than one step (1 LSB) away from a 64-bit floating-point reference. This is a test, not an estimate:
it runs over a set of generated streams that covers every block type, table, sample rate and stereo mode, and over real files.

## Verification

- `sim/test_mp3v2_*.py`: each stage against an independent model or the reference decoder, then the whole decoder; `make test-rtl-mp3-poly`
  for the hardware unit, with deliberately broken variants that must fail.
- `sim/test_mp3v2_fuzz.py`: damaged and random input under memory and arithmetic checkers.
- It has been the MP3 decoder of every release since 0.8, on real Pockets.

Design notes: [features/mera/](../features/mera/). FLAC has its own decoder: [FLAC.md](../features/flac/FLAC.md).
