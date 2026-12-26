# Talos: the drawing engine

Talos is the 2D graphics unit in Tau's FPGA. The processor is busy decoding music, so it leaves the drawing to Talos: it sends short
commands, and Talos fills, copies and writes text in the picture memory. Written for the 0.9 bitstream, from `src/fpga/core/tau_talos.sv`.

| Part | Where |
|---|---|
| The engine | `src/fpga/core/tau_talos.sv`, joined to the picture output by `tau_gfx.sv` |
| Picture output | `tau_scanout_wide.sv` ([TALOS_SCANOUT_CONTRACT.md](TALOS_SCANOUT_CONTRACT.md)) |
| The firmware's drawing calls | `fw2/gfx/gfx.c`, `gfx.h` |
| When to draw, and where | [HELIOS.md](HELIOS.md) |
| Registers | [MMIO_ALLOCATION.md](MMIO_ALLOCATION.md) |

## The picture

- 60 pictures a second, 16-bit colour (RGB565), 360 lines. **400 columns** on the Pocket's screen, exactly a quarter of the panel each way;
  **640 columns** (16:9) in the Dock. The pixel clock is 24 MHz for both, so docking never switches a clock.
- The picture lives in SDRAM twice: one copy is shown while the next is drawn, and they swap between two pictures.
- A row takes 1,024 words of memory. The part that is not shown holds covers, icons and small pictures, ready to be copied in.

## Commands

| Number | Name | What it does |
|---|---|---|
| 0 | RUN | one row in one colour |
| 1 | RECT | a filled rectangle |
| 2 | CHAR | one letter or symbol with smooth edges, at 1x, 1.5x, 2x or 3x |
| 3 | COPY | a block from one place in the picture to another |
| 4 | BLIT | a block between any two places in memory, with an optional transparent colour and blending |
| 5 | BAR | a column with a lit and an unlit part, for meters |
| 6 | SBLIT | a BLIT that also enlarges |
| 7 | CBLIT | a BLIT through a table of 256 colours; changing the table recolours a picture |
| 8 | RRECT | a rectangle with round corners |
| 9 | FENCE | draws nothing; tells the firmware that everything before it is done |

A copied row (3, 4, 6, 7) is at most 127 pixels wide, so the firmware splits wider blocks.

## How it works

1. The firmware writes the position, size and colours to registers, then the command. Up to 255 commands wait in a queue. Settings that
   change rarely (addresses for BLIT, blending, the colour table) stay until they are written again.
2. Talos takes one command at a time and draws it row by row. A row goes to memory as one burst.
3. The picture output always goes first. Between two bursts Talos lets it fetch the next line, so drawing never disturbs the picture.

**One rule for firmware:** settings are read when a command runs, not when it is sent. Before changing one, wait with `gfx_fence()`.

The engine runs at 100 MHz, the processor at 66.7 MHz.

## Meters

Meter packs draw through the same engine, by way of the functions the player gives them. A meter that says it knows the wide picture
(pack ABI 1.4) gets all 640 columns in the Dock; others stay 400 wide in the middle. See the
[meter SDK](https://github.com/alfatreze/tau-alpha-meter-sdk).

## Verification

`make test-rtl` runs the engine and the picture output in simulation, with deliberately broken variants that must fail. The firmware's
screens are compared with stored pictures on the host, over a software model of the engine; the pictures in this documentation come from
the same model.

Earlier notes, with the timing lessons and ideas that were not built:
[TALOS_BUILD_HISTORY_2026-10.md](../../archive/superseded/TALOS_BUILD_HISTORY_2026-10.md).
