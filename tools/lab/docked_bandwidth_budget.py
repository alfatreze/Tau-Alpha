#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""SDRAM and clock budget of the docked 16:9 raster (0.9 goal 9.9 stage B, docs/specs/features/graphics/DOCKED_16_9_SPEC.md, RTL bundle R2).

An ANALYTICAL budget, not a measurement: it takes the figures this project already measured in simulation (docs/specs/features/memory/SDRAM_SCHED_A_NOTES.md section 4: a row
write costs about w + 11 controller cycles; the refresh interval of 780 cycles at 100 MHz from SDRAM_CONTROLLER_CONTRACT.md) and the clocks the PLL can make (mf_pllbase: one
600 MHz VCO shared by clk_sys 66.67, clk_sdram 100 and clk_vid 12, so a pixel clock is 600 / N), and answers: can the controller feed a 640 x 360 scan-out AND redraw it?
  python3 tools/lab/docked_bandwidth_budget.py [--json]
Assumptions (all named, change them here): SDRAM clock 100 MHz, 16-bit words; the scan-out fills one line per line period with a burst of `width` words plus FILL_OVERHEAD cycles
(activate, CAS latency, the row crossing every 1,024 words); refresh takes REFRESH_PCT; the CPU and the other ports take CPU_PCT; a full-frame clear is `rows * (w + ROW_COST)` cycles; a
glyph is 16 rows of 8 pixels (`16 * (8 + ROW_COST)` cycles); a 1:1 image copy is `rows * (w + ROW_COST)`. What it cannot know: the real scheduler's arbitration under load, the
SBLIT (scaled blit) cost of a different raster, timing closure at a faster pixel clock. Those need the simulation of the real engine or a fit."""
import json, sys
SDR_HZ = 100_000_000
ROW_COST = 11            # cycles per row write beyond the w data cycles (SDRAM_SCHED_A_NOTES.md section 4)
FILL_OVERHEAD = 40       # activate + CAS + a page crossing per scan-out line (estimate)
REFRESH_PCT = 1.0        # REF_BURST_N 1: about 1 % at 100 MHz (SDRAM_CONTROLLER_CONTRACT.md 3.6)
CPU_PCT = 10.0           # the CPU and the other ports (estimate: the sim's hammer took far more at its worst)
VCO_HZ = 600_000_000     # mf_pllbase: the shared VCO


def mode(name, w, h, htot, vtot, pix_hz):
    return dict(name=name, w=w, h=h, htot=htot, vtot=vtot, pix_hz=pix_hz)


MODES = [
    mode("today 400x360", 400, 360, 500, 400, 12_000_000),
    mode("640x360 at 24 MHz", 640, 360, 800, 500, 24_000_000),
    mode("640x360 at 21.43 MHz", 640, 360, 750, 476, 600_000_000 // 28),
    mode("480x270 on the 12 MHz clock", 480, 270, 600, 333, 12_000_000),
]


def budget(m):
    frame_hz = m["pix_hz"] / (m["htot"] * m["vtot"])
    line_us = m["htot"] / m["pix_hz"] * 1e6
    line_cyc = line_us * 1e-6 * SDR_HZ
    fill_cyc = m["w"] + FILL_OVERHEAD
    scan_pct = 100.0 * fill_cyc / line_cyc * (m["h"] / m["vtot"])           # lines are filled only in the active part of the frame
    free_pct = 100.0 - scan_pct - REFRESH_PCT - CPU_PCT
    frame_cyc = SDR_HZ / frame_hz
    avail = frame_cyc * free_pct / 100.0
    clear = m["h"] * (m["w"] + ROW_COST)
    cols, rows = m["w"] // 8, m["h"] // 16
    text = cols * rows * 16 * (8 + ROW_COST)
    image = 256 * (256 + ROW_COST)
    full = clear + text + image
    vco_ok = abs(VCO_HZ / m["pix_hz"] - round(VCO_HZ / m["pix_hz"])) < 1e-6
    return dict(mode=m["name"], frame_hz=round(frame_hz, 3), line_us=round(line_us, 2), scan_pct=round(scan_pct, 1), free_pct=round(free_pct, 1), clear_cycles=clear, full_text_cycles=text,
                image_cycles=image, redraw_total=full, redraw_ms=round(full / SDR_HZ * 1e3, 2), frame_ms=round(1e3 / frame_hz, 2), redraw_pct_of_free_frame=round(100.0 * full / avail, 1),
                pixel_clock_from_600MHz_vco_integer=vco_ok, framebuffer_words_stride=(1024 if m["w"] > 512 else 512) * m["h"])


def main(argv):
    rows = [budget(m) for m in MODES]
    if "--json" in argv:
        print(json.dumps(rows, indent=1)); return 0
    for r in rows:
        print(f"{r['mode']}: {r['frame_hz']} Hz, line {r['line_us']} us, scan-out takes {r['scan_pct']} % of the SDRAM, {r['free_pct']} % left for drawing; a worst redraw "
              f"(clear + full text + one 256 x 256 image) is {r['redraw_total']} cycles = {r['redraw_ms']} ms = {r['redraw_pct_of_free_frame']} % of the free cycles of one {r['frame_ms']} ms frame; "
              f"pixel clock {'is' if r['pixel_clock_from_600MHz_vco_integer'] else 'is NOT'} 600 MHz / integer; framebuffer {r['framebuffer_words_stride']} words per buffer")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
