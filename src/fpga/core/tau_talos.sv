// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_talos: the Talos 2D drawing engine of the Tau Alpha player.
//
// What it does. The CPU pushes small drawing commands (one per FB_GO write) into a queue; this module
// executes them one after another against the framebuffer that lives in SDRAM, through ONE memory master
// port, and reports idle / fence / queue-space / overflow status back to the CPU. It also serves the
// scan-out's line fills, which always go ahead of drawing, and it holds the colour palette (CLUT) and a
// writable glyph memory (font) that the CPU loads.
//
// Clock domains. clk_sys (the CPU clock) owns the queue's write side, the status outputs and the CLUT /
// font write ports. clk_sdram owns everything that executes: the queue's read side, the row buffer, the
// SDRAM port, the line-buffer write port. clk_vid only originates the scan-out's fill-request and
// vertical-blank toggles. Every crossing is one of: a Gray-coded pointer or counter through two flops, a
// toggle sampled through a short shifter, a dual-clock memory, or a quasi-static level (the sticky blit
// fields, the corner table) that software only changes while the engine is idle.
//
// Data flow. A command is popped from the queue, its fields are copied into working registers, and the
// engine then draws one ROW at a time: the row is first built in a 128-entry row buffer (so a COPY, BLIT
// or CBLIT row is at most 127 words), and is then streamed to SDRAM as a single write burst whose data
// the memory side pulls from that buffer. A flat fill (RUN, RECT, BAR, the RRECT body and its corners)
// needs no row buffer: it is a constant-data write per row. Between any two memory transactions the
// engine is back in its idle state, which is the one point where a pending scan-out fill can take the
// memory port, so a long command never delays a scanline. A command is retired when everything it chained
// has finished and its last write is in memory; the retired count (Gray-coded across to clk_sys) is what
// gfx_idle compares with the accepted pushes, and FENCE bumps its own counter at retirement.
//
// Addressing. Commands the original frame uses (RUN, RECT, CHAR, COPY, BAR, RRECT) take a 19-bit word
// offset into the frame, 512 words per row, and are subject to the double-buffer swap below. The blit
// class (BLIT, SBLIT, CBLIT) takes 25-bit sticky base addresses and 10-bit sticky strides that the CPU
// writes beforehand, and is never touched by the swap.
//
// Double buffering. With DBUF_ENABLE, an ordinary command's address is moved to the second copy of the
// VISIBLE framebuffer when the CPU's drawing buffer is 1, and a scan-out fill reads whichever copy is
// displayed; the displayed copy only changes at a vertical blank. Only addresses inside the visible area
// are moved. The off-screen stash rows above it hold art and scratch data at fixed places that firmware
// addresses directly, so an unconditional offset would send those reads and writes to the wrong copy.
//
// Commands (cmd_op). The opcode numbers are fixed by the firmware and by the register packing:
//
//   RUN (0)   one row of w pixels in the foreground colour; the height is ignored
//   RECT (1)  a w x h rectangle in the foreground colour, one constant-data burst per row
//   CHAR (2)  one glyph cell: the glyph's 4-bit coverage is mixed between foreground and background per
//             colour field, the horizontal and vertical scale selectors (1x, 1.5x, 2x, 3x) pick the cell
//             size, and every row is composed pixel by pixel in the row buffer and then sent as one streamed
//             write (varying data via tau_sdram_ctrl's wsrc port), 16*sy rows
//   COPY (3)  a w x h block inside the frame, source offset packed in the colour fields; rows read as
//             one burst each, then written back as one streamed burst
//   BLIT (4)  COPY with sticky source/destination bases and strides, an optional colour key (a source
//             word equal to the key leaves the destination alone) and an optional blend with the old
//             destination word (alpha mode or the shift-add modes)
//   BAR (5)   a w x h span whose lower 'lit' rows take the foreground and the rest the background: two
//             chained flat fills, the second queued while the first runs
//   SBLIT (6) a scaled BLIT: one source read per output pixel at the column a Bresenham step picks
//   CBLIT (7) a BLIT that looks every source byte up in the CLUT (offset by the sticky re-index value)
//   RRECT (8) a rounded rectangle: the body as a RECT, then a bounded run of one-row corner segments
//             in the background colour, driven by a 16-entry cut table the CPU loads; rows whose cut is
//             zero cost no memory access, and a radius of 0 is just a RECT
//   FENCE (9) draws nothing; retires after every earlier command and bumps the fence counter
module tau_talos #(
    // Mutation-test hook only (sim/tb_mp3_fb.v's -PBUG_IGNORE_BLIT_STRIDE=1 target
    // in make test-rtl-fb-mutation): 1 makes OP_BLIT step by the fixed 512 stride
    // COPY uses instead of the sticky blt_*_stride registers, reproducing the exact
    // hardcoded-stride bug B1 exists to fix. Never set outside that test.
    parameter BUG_IGNORE_BLIT_STRIDE = 0,
    // Mutation-test hook only (-PBUG_IGNORE_KEY=1, make test-rtl-fb-mutation): 1
    // disables B2's colour-key compare in A_COPYRD, so a keyed source pixel
    // always overwrites the destination instead of being dropped. Never set
    // outside that test.
    parameter BUG_IGNORE_KEY = 0,
    // Mutation-test hook only (-PBUG_SBLIT_NO_SCALE=1, make test-rtl-fb-mutation):
    // 1 forces B4's X-Bresenham to advance the source column on every output
    // pixel, ignoring char_num/char_den -- a naive 1:1 copy instead of a real
    // scaled blit. Never set outside that test.
    parameter BUG_SBLIT_NO_SCALE = 0,
    // Phase F B5, per PHASE_F_SPEC.md section 10's build plan: kept behind its
    // own parameter, separate from BLIT_ENABLE, specifically so it is droppable
    // on its own if it tips the compose pipeline into the documented -1.888 ns
    // timing cliff -- the rest of the blit engine (B1/B2/B4/B6) must not have
    // to come out with it. Inert (blend logic provably dead, same convention
    // as every other *_ENABLE parameter here) when 0.
    parameter BLIT_BLEND_ENABLE = 0,
    // Mutation-test hook only (-PBUG_BLEND_ALWAYS_SRC=1, make test-rtl-fb-mutation):
    // 1 makes a blended blit silently behave like a plain one (always write the
    // source pixel, ignoring blend_active entirely). Never set outside that test.
    parameter BUG_BLEND_ALWAYS_SRC = 0,
    // Mutation-test hook only (-PBUG_CBLIT_NO_LOOKUP=1, make test-rtl-fb-mutation):
    // 1 makes OP_CBLIT write the raw palette INDEX (zero-extended) instead of
    // looking it up in the CLUT -- proves the test actually exercises the CLUT
    // mechanism, not just that some value lands at the right address. Never set
    // outside that test.
    parameter BUG_CBLIT_NO_LOOKUP = 0,
    // Mutation-test hook only (-PBUG_IGNORE_REINDEX=1, make test-rtl-fb-mutation):
    // 1 forces the CLUT read address to the raw source index always, ignoring
    // the sticky blt_reindex offset -- proves B9's own test actually exercises
    // the offset add, not just that a CBLIT with reindex=0 still works. Never
    // set outside that test.
    parameter BUG_IGNORE_REINDEX = 0,
    // Mutation-test hook only (-PBUG_IGNORE_TEXT_LIGHT=1, make test-rtl-fb-mutation): 1 ignores
    // the text_light input and always uses the dark-polarity weight table -- proves the scene test
    // really exercises the second table. Never set outside that test.
    parameter BUG_IGNORE_TEXT_LIGHT = 0,
    // Mutation-test hook only (-PBUG_IGNORE_RC_CUT=1, make test-rtl-fb-mutation): 1 forces
    // rrect_cut to always read 0, degenerating B11's rounded-rect into a square rect (the LUT
    // mechanism is never actually exercised) -- proves the test catches a corner-cut table that
    // silently does nothing, not just that an RRECT with a real table still draws a fill. Never
    // set outside that test.
    parameter BUG_IGNORE_RC_CUT = 0,
    // Mutation-test hook only (-PBUG_IGNORE_BAR_HI=1, make test-rtl-fb-mutation): 1 forces
    // pre_bar_lit_raw's high 2 bits (cmd_glyph_hi) to always read 0, degenerating BAR's lit-row
    // count back to its old 7-bit-only behaviour -- proves the test actually exercises a lit count
    // above 127, not just that BAR with a small lit count still draws correctly. Never set outside
    // that test.
    parameter BUG_IGNORE_BAR_HI = 0,
    // Helios H2 (docs/HELIOS_SPEC.md section 5, B-340): double buffering via base-pointer swap.
    // Inert (dbuf_addr() is a no-op, byte-identical to today) when 0.
    parameter DBUF_ENABLE = 0,
    // Writable font memory (docs/features/FONT_SPEC.md, TAU_FONT_RAM): the glyph atlas is a RAM the CPU
    // loads (Latin-1, 6,112 words, 13-bit address) instead of the 3,040-word ASCII ROM. Inert (the old ROM,
    // byte-identical behaviour) when 0. FONT_BUG_* are mutation hooks for sim/tb_font_ram.v.
    parameter FONT_RAM_ENABLE = 0,
    parameter BUG_FONT_NO_HI = 0,        // 1: glyph bit 7 (cmd_glyph_hi[0]) ignored -> 0x80.. codes read the ASCII range
    parameter BUG_FONT_RANGE = 0,        // 1: the 0xA0.. range starts one glyph too high
    parameter BUG_FONT_STAR = 0,         // 1: the star (code 0x80) reads one glyph too low (the last Latin-1 glyph)
    parameter BUG_FONT_NO_WRITE = 0,     // 1: the CPU write port is ignored
    // Mutation-test hook only (sim/tb_tau_gfx_t3.v MUT=1): 1 bumps the fence counter when ANY command retires, not
    // only FENCE. Never set outside that test.
    parameter BUG_FENCE_ANY = 0,
    // The command-pop race (fixed, see pop_d below): 1 restores the ORIGINAL behaviour (a pop in the cycle right after a pop
    // reads the previous entry through cmd_q: after a no-work command the next queued command is lost and a FENCE repeats).
    // Only for sim/tb_tau_gfx_diff.v (bug-compatible against the frozen oracle) and the t3 mutant. Never set in a build.
    parameter BUG_POP_STALE = 0,
    // Talos 2 T3b (docs/research/TALOS_T4_MEASUREMENT_RESULT_2026-10-27.md): 1 reads a CBLIT source row as ONE SDRAM burst and looks each word up in the CLUT as it
    // arrives (the Waterfall's colour-mapped blit spent 95% of a fullscreen tick waiting for the one-transaction-per-pixel path); 0 keeps that per-pixel path (the
    // old behaviour, cycle for cycle, for the differential test and as the A/B).
    parameter CBLIT_BURST = 1,
    // Mutation-test hooks only (sim/tb_tau_gfx_cblit.v): BUG_CBLIT_EARLY 1 ends the burst one pixel short (the row's last pixel is never written) / BUG_CBLIT_SHIFT 1 writes every pixel one column to the left.
    parameter BUG_CBLIT_EARLY = 0,
    parameter BUG_CBLIT_SHIFT = 0,
    // Talos 2 T3b: the number of words a scanout fill reads per line. The picture is 400 pixels wide; the old engine read the whole 512-word stride (a fill every
    // scanline, about a fifth of its cycles wasted). 512 = the old behaviour (the differential test with the pre-split original runs with it), 400 = the picture only.
    // (tb_tau_gfx_fill.v drives 399 as a mutant.)
    parameter FILL_WORDS = 400,
    // Docked 16:9 (DOCKED_16_9_SPEC.md section 12). 0 = 512 words per framebuffer row, as always. 1 = 1,024 words per row (exactly one SDRAM row), 20-bit frame offsets
    // (cmd_addr bit 19, source offset bit 3 of cmd_fg), 11-bit blit strides, and a scanout fill of 640 words while fill_wide is 1. DBUF_BASE1 is unchanged: the 1,024 rows
    // of picture and stash end exactly there. Widths stay 9 bits: a fill wider than 511 is two commands (the memory port takes at most 512 words a write anyway).
    parameter WIDE_DRAW = 0
) (
    // Clocks and reset. reset is treated as synchronous in each domain it reaches.
    input  wire        reset,
    input  wire        clk_sys,         // CPU side: queue writes, status, CLUT and font writes
    input  wire        clk_sdram,       // everything that executes
    input  wire        clk_vid,         // not used inside the engine (the scan-out toggles are sampled in clk_sdram)
    // Command push (clk_sys): one cycle of cmd_push appends the command carried on the cmd_* inputs.
    input  wire        cmd_push,
    input  wire [3:0]  cmd_op,      // 0=RUN 1=RECT 2=CHAR 3=COPY 4=BLIT 5=BAR 6=SBLIT 7=CBLIT 8=RRECT (B11)
    input  wire [19:0] cmd_addr,    // destination word offset (frame offset; the blit class adds its sticky base)
    input  wire [8:0]  cmd_w,       // width in words
    input  wire [8:0]  cmd_h,       // height in rows
    input  wire [15:0] cmd_fg,      // foreground colour; for the blit class and COPY its low 3 bits are source offset bits [18:16]
    input  wire [15:0] cmd_bg,      // background colour; for the blit class and COPY the source offset bits [15:0]
    input  wire [6:0]  cmd_glyph,   // CHAR: ASCII code; BAR: lit-row count, LOW 7 bits (see cmd_glyph_hi)
    input  wire [1:0]  cmd_sx,      // horizontal scale selector: 0=1x 1=1.5x 2=2x 3=3x (CHAR and SBLIT)
    input  wire [1:0]  cmd_sy,      // vertical scale selector, same map
    // B12 (docs/AUDIT_TRAIL.md B-454): BAR's lit-row count widened 7->9 bits (max 127 -> 511), enough
    // for the tallest fullscreen bar (FS_FIG_H=323). A NEW, separate field rather than widening
    // cmd_glyph itself -- CHAR (ASCII, 7 bits is exactly right) and OP_RRECT (radius, clamped to 15)
    // both keep reading cmd_glyph's original 7-bit [14:8] slice completely unchanged; only BAR's own
    // lit-count math additionally consults this. Claims 2 of the FIFO word's 4 remaining padding bits
    // (CW stays 88) and 2 of R_FB_GO's genuinely-unused bits (15:16) at the tau_soc.v boundary -- see
    // that file's own comment. On any bitstream without this port at all (old RTL), the write simply
    // has nowhere to land; BAR_WIDE_READY() (fw/blit_probe.inc) is the runtime test that tells firmware
    // which behaviour it is actually talking to, so old and new bitstreams both behave safely.
    input  wire [1:0]  cmd_glyph_hi,
    // Writable font memory, clk_sys domain (tau_soc.v registers FONT_IDX/FONT_DATA); ignored when FONT_RAM_ENABLE = 0.
    input  wire        font_we,
    input  wire [12:0] font_waddr,
    input  wire [31:0] font_wdata,
    output wire        cmd_full,    // the queue cannot take a push (255 commands held); a push while this is 1 is dropped and counted in gfx_ovf
    // Theme step 0b/gamma (docs/THEME_SPEC.md, tools/gen_text_gamma.py): 0 = the text weight table
    // fitted for light text on a dark ramp (cov_weight), 1 = the table fitted for dark text on a
    // light ramp (cov_weight_light). Already in the clk_sdram domain (the caller synchronises it);
    // quasi-static, changed only by the theme switch which repaints everything afterwards.
    input  wire        text_light,
    input  wire        sdram_init_complete,   // clk_sdram: the SDRAM may be used; nothing is dispatched before it is 1
    // Phase F B1 (section 9): sticky blit addressing state, from tau_soc.v's
    // R_BLT_IDX/R_BLT_DATA registers. Read only by OP_BLIT below; RUN/RECT/
    // CHAR/COPY are entirely unaffected (unchanged FB_BASE/512-stride math).
    input  wire [24:0] blt_src_base,
    input  wire [10:0] blt_src_stride,
    input  wire [24:0] blt_dst_base,
    input  wire [10:0] blt_dst_stride,
    // Phase F B2: colour-key transparency. Read only when blit_mode (OP_BLIT);
    // OP_COPY is untouched and never keys, matching B1's own precedent of
    // leaving COPY as the simple, unmodified case.
    input  wire        blt_key_en,
    input  wire [15:0] blt_key,
    // Phase F B5: alpha blend. Also read only when blit_mode; also shares B2's
    // destination pre-read phase (A_KEYDST), generalised below to trigger on
    // "blt_key_en OR blt_blend_en" instead of key alone.
    input  wire        blt_blend_en,
    input  wire [2:0]  blt_blend_mode,   // 0=DSP alpha, 1-4=PSX shift-add ratios
    input  wire [7:0]  blt_blend_alpha,  // DSP mode only, 0-255

    // B11 (section 5): the corner-cut lookup table, loaded by the CPU (clk_sys) through
    // tau_soc.v's R_RC_IDX/R_RC_DATA -- a bulk table load, own register pair (not folded into
    // R_BLT_IDX/DATA, same reasoning B8's own CLUT-vs-sticky-field split already gives). 16
    // entries x 5 bits, indexed by dy = r - row (never by the row itself -- see the module-header
    // comment on OP_RRECT). Plain flops (80 bits, no M10K), informal CDC: CPU-paced configuration
    // loaded once per radius change, not sampled every cycle, same precedent blt_src_base etc.
    // already use.
    input  wire [79:0] rc_cut_lut,

    // Phase F B9 (section 5, Tier 2): palette re-index for dim/highlight. An
    // 8-bit offset added to OP_CBLIT's palette index before the CLUT lookup --
    // the Genesis shadow/highlight trick (re-index, don't blend). Read only
    // when cblit_mode; every other opcode is unaffected. Default 0 is a true
    // no-op (index + 0 = index), so this needs no separate enable bit the way
    // B2/B5 do.
    input  wire [7:0]  blt_reindex,

    // Phase F B8 (section 5, "B8 detailed design"): 256-entry CLUT, loaded by
    // the CPU (clk_sys) through tau_soc.v's R_CLUT_IDX/R_CLUT_DATA. Independent
    // write (clk_sys) / read (clk_sdram) ports, a standard dual-clock M10K --
    // no synchronizer needed for the block RAM itself, and the write side is
    // CPU-paced configuration (a palette load, not a value sampled every
    // cycle), the same informal-CDC precedent blt_src_base etc. already use.
    input  wire        clut_wr,
    input  wire [7:0]  clut_waddr,
    input  wire [15:0] clut_wdata,

    // Helios H2 (B-340): double buffering. `dbuf_cpu_buf` is a plain port, but it is read on EVERY
    // ordinary (non-blit) dispatch -- as frequent as `text_light` -- so, like `text_light`, it arrives
    // here already synchronised into clk_sdram by the caller (`tau_cdc_sync1`, core_game.vh), never a
    // raw clk_sys level. It selects which physical copy of the VISIBLE framebuffer (row < V_ACT, i.e.
    // word address < DBUF_VISIBLE_WORDS) ordinary RECT/CHAR/COPY(non-blit) commands read and write;
    // every blit-mode opcode (BLIT/BAR/SBLIT/CBLIT/RRECT) already has fully firmware-programmable
    // addressing via the sticky blt_*_base fields and is untouched by this, and any address
    // >= DBUF_VISIBLE_WORDS (the packed off-screen stash region: art/thumbnail/Chladni/TIM1/probe rows)
    // is untouched regardless of dbuf_cpu_buf -- see the module-header note on why an unconditional
    // offset would corrupt that region. `dbuf_flip_req_tgl` toggles once per requested flip (clk_sys);
    // the flip itself is only ever applied during vertical blanking (clk_vid's own vs_pulse window),
    // synchronised into clk_sdram the same toggle-and-sample way `fill_req_tgl` already is below --
    // never a raw level crossing a clock domain. `dbuf_disp_buf`/`dbuf_flip_pending` are read back by
    // tau_soc for its status register; both are clk_sdram registers, informally sampled by clk_sys the
    // same way blt_* fields are sampled the other direction (a status bit changing at most once every
    // ~16.7 ms is not a hazard worth a formal synchroniser).
    input  wire        dbuf_cpu_buf,
    input  wire        dbuf_flip_req_tgl,
    output wire        dbuf_disp_buf,
    output wire        dbuf_flip_pending,

    // SDRAM master port (clk_sdram) -> wired to tau_sdram_ctrl in core_game.vh ----
    output reg  [24:0] p0_addr,                 // first word address of the request
    output reg         p0_rd_req,                // one-cycle read request (valid with p0_addr, p0_rd_len, p0_is_fill)
    output reg         p0_wr_req,                // one-cycle write request (valid with p0_addr, p0_wr_len, p0_wr_stream)
    output reg  [10:0] p0_wr_len,               // words this write will carry (1..512)
    output reg         p0_wr_stream,             // 1: data comes from the streaming-write source port, 0: p0_data repeated
    output reg  [1:0]  p0_byte_en,              // byte enables of a write: both bytes, the engine writes whole words
    output reg  [15:0] p0_data,                 // constant write data, held until the write completes
    output reg         p0_end_burst_req,         // raised in the cycle the last word of a read is taken
    input  wire        p0_available,                    // the port can take a request
    input  wire        p0_ready,                        // a write has finished (one-cycle pulse)
    input  wire        p0_data_available,               // a read word is present on p0_q this cycle
    input  wire [15:0] p0_q,                            // the read word
    // Streaming-write source port: tau_sdram_ctrl pulls one word per burst beat from
    // the engine's row buffer, wsrc_addr cycles through 0,1,2,... within the write and the word for that index
    // must be on wsrc_q one clk_sdram cycle later (a registered read).
    input  wire [10:0] wsrc_addr,
    output wire [15:0] wsrc_q,
    // Sideband for the scheduler path (tau_sdram_sched_a, D-T08): valid in the cycle p0_rd_req is high. The old controller
    // ends a read burst on p0_end_burst_req; a scheduler needs the length up front. Unused (left open) by the old path.
    output wire        p0_is_fill,           // this read is a scanout FILL (the urgent client)
    output wire [9:0]  p0_rd_len,            // words this read burst will consume (1..512)

    // Scanout handshake (tau_scanout): the fill request and vblank toggles arrive from clk_vid and are
    // sampled here with the same toggle-and-sample technique as before the split; the line-buffer write
    // port goes to the scanout's linebuf (clk_sdram write side).
    input  wire        fill_req_tgl,
    input  wire [9:0]  fill_line_req,
    input  wire        vblank_tgl,
    output reg         lb_we,
    input  wire        fill_wide,           // clk_sdram: the picture being scanned is 640 wide (WIDE_DRAW only; changes in vertical blanking)
    output reg  [10:0] lb_waddr,            // {half, column}
    output reg  [15:0] lb_wdata,
    // Talos 2 T3: the completion of each scanout fill (for tau_scanout's underflow check) ...
    output reg         fill_done_inc,        // clk_sdram pulse: one fill finished
    output reg  [9:0]  fill_done_line = 10'd0,       // clk_sdram: the line of the last finished fill
    output reg         fill_seen = 1'b0,            // clk_sdram, sticky: at least one fill has finished
    // ... and the status the CPU reads (all clk_sys): idle = every pushed command has retired,
    // fence = FENCE commands retired (monotonic), free = queue slots left, ovf = pushes dropped
    // because the queue was full (saturating), see docs/features/TALOS_T3_SPEC.md
    output wire        gfx_idle,
    output wire [31:0] gfx_fence,
    output reg  [8:0]  gfx_free,
    output reg  [15:0] gfx_ovf
);
    // Picture geometry the double-buffer boundary below is derived from: visible rows and words per row.
    localparam V_ACT = 11'd360;
    wire [10:0] src_stride_w = {(WIDE_DRAW != 0) && blt_src_stride[10], blt_src_stride[9:0]};     // the new top bit counts only with WIDE_DRAW
    wire [10:0] dst_stride_w = {(WIDE_DRAW != 0) && blt_dst_stride[10], blt_dst_stride[9:0]};
    localparam SL = (WIDE_DRAW != 0) ? 10 : 9;              // log2 of the words per framebuffer row
    localparam [19:0] ROW = 20'd1 << SL;                   // words per framebuffer row: 512 or 1,024
    // Helios H2 (B-340): buffer 1 sits 2 MiB (1,048,576 words) above buffer 0 -- comfortably clear of
    // every off-screen stash row packed just above V_ACT (the highest in use today, TIMG_PROBE_ROW=1023,
    // is 1023*512=523,776 words, about half this margin), so the two visible-framebuffer copies and the
    // untouched stash all coexist with room to spare (64 MiB SDRAM total). DBUF_VISIBLE_WORDS is exactly
    // V_ACT*STRIDE -- the address boundary between "a genuine on-screen row" (gets the buffer swap) and
    // "off-screen scratch" (never does, regardless of dbuf_cpu_buf/dbuf_disp_buf).
    localparam [24:0] DBUF_BASE1        = 25'd1048576;
    localparam [19:0] DBUF_VISIBLE_WORDS = 20'd360 << SL;   // V_ACT * ROW

    // Applies the buffer-1 offset to an ordinary (non-blit) FB_BASE-relative address, only when it is
    // inside the visible framebuffer and only when DBUF_ENABLE is actually built -- both false by
    // construction on every bitstream shipped before this, so this function is a byte-for-byte no-op
    // (`dbuf_addr(a, sel) == {6'd0, a}` always) unless DBUF_ENABLE=1 AND sel=1 AND a is on-screen.
    function [24:0] dbuf_addr(input [19:0] a, input sel);
        dbuf_addr = (DBUF_ENABLE != 0 && sel && a < DBUF_VISIBLE_WORDS) ? ({5'd0, a} + DBUF_BASE1) : {5'd0, a};
    endfunction

    // Opcode numbers below are the cmd_op field values, see the cmd_op port comment.
    localparam [3:0] OP_FENCE = 4'd9;   // Talos 2 T3: retires when every earlier command has; bumps the fence counter
    localparam [3:0] OP_RUN = 4'd0, OP_RECT = 4'd1, OP_CHAR = 4'd2, OP_COPY = 4'd3,
                     OP_BLIT = 4'd4, OP_BAR = 4'd5, OP_SBLIT = 4'd6, OP_CBLIT = 4'd7,
                     OP_RRECT = 4'd8;
    // B11 (PHASE_F_SPEC.md section 5): hardware rounded-rect, the first opcode past the original
    // 3-bit field's 0-7 range -- cmd_op widened to 4 bits (the FIFO word already reserved 5 bits
    // of padding, see the cmd_mem pack below; this claims one of them, purely additive, every
    // existing value 0-7 keeps its exact meaning). Same shape as OP_RECT (fills cmd_addr/cmd_w/
    // cmd_h in cmd_fg), then a sequencer chains a bounded run of 1-row corner segments behind it
    // -- generalising OP_BAR's own one-shot bar2_pending to a counted, LUT-driven sequence. The
    // firmware-computed corner geometry (a data-dependent iterative search, exactly the kind of
    // live-in-RTL arithmetic this session has repeatedly found timing-marginal -- B-109/B-111/
    // B-150/B-157) is never computed here: R_RC_IDX/R_RC_DATA load a 16-entry cut(dy) table once
    // per radius change, and dispatch only ever reads it.
    // Corner rows are visited outermost first (row 0 is the extreme edge); a row whose cut is 0 draws
    // nothing and is skipped without spending a write. The radius is clamped to 15 before it gets here,
    // so dy = r - row always indexes inside the 16-entry table, and entry 0 (dy = 0) is never read for
    // a row that is drawn. Corner pixels are written in the background colour on top of the finished
    // fill, so the rectangle itself needs no knowledge of the rounding and a radius of 0 is just a RECT.
    //
    //
    // BLIT (Phase F B1, PHASE_F_SPEC.md section 5) generalises COPY: same w x h
    // block move, same row-at-a-time streaming-write datapath, but source and
    // destination are each `sticky_base + flat_offset`, advancing by the sticky
    // STRIDE per row instead of COPY's fixed FB_BASE=0/512. This is genuinely
    // cheap -- the per-row step was already a plain add, so swapping the
    // hardcoded 512 for a register costs nothing extra. What is NOT generalised
    // here (deliberately, a follow-up not this delivery): the row-buffer width
    // limit COPY already has (`glyphbuf` is 128 entries, so widths above 127
    // silently truncate) -- fixing that needs a wider row buffer, which is an
    // M10K/MLAB cost decision of its own, not bundled into an addressing change.
    //
    // BAR (Phase F B6, section 5): "A bar is (x, base_y, height, lit, unlit)."
    // Reuses RECT's exact single-row-per-cycle write loop TWICE per command --
    // no new burst mechanism -- chained by the existing rect_rows==1 completion
    // check in A_WRWAIT. cmd_addr is the top-left of the whole height-row span
    // (same top-left convention every other opcode uses); cmd_w/cmd_h are the
    // span's width/height exactly as RECT; cmd_glyph (otherwise unused outside
    // CHAR) carries the LIT row count, clamped to cmd_h. Convention, since nothing
    // upstream pins one down: lit rows are the BOTTOM of the span (the usual
    // meter-fills-from-the-floor reading of "base_y"), unlit rows the top. Colours
    // reuse cmd_fg (lit) / cmd_bg (unlit), the same "no other use for these
    // fields" reasoning COPY's source-address packing already established.
    //
    // B3 (sub-pixel skew + first/last-column masks): NOT built here, on purpose,
    // after real analysis rather than being skipped quietly. The Amiga mechanism
    // section 5 describes is bit-level -- a barrel shifter and word masks for a
    // format that packs many 1bpp pixels per word. This engine is one pixel per
    // SDRAM word; there is no sub-word packing here to mask or shift, so the
    // literal mechanism does not translate. What it WOULD buy -- an arbitrary
    // source column offset and an output width independent of the source
    // rectangle -- OP_BLIT already has, from B1's own generalised addressing; no
    // new hardware is needed for blits. The one real gap is CHAR-specific: the
    // marquee's own comment ("does not clip one partially off the left edge") is
    // about sub-GLYPH clipping, and retrofitting cmd_w/cmd_h onto CHAR to carry
    // clip fields is NOT safe without a firmware change first -- fw/player.c's
    // fb_char() never writes R_FB_SIZE at all, so cmd_w/cmd_h at CHAR dispatch
    // time is whatever an unrelated earlier fb_rect()/fb_copy_span() left there.
    // Confirmed by reading the source, not assumed. Needs firmware coordination
    // (new, dedicated clip fields firmware actually sets before every fb_char()
    // call), which is out of scope for an RTL-only delivery.
    //
    // B4 (scaled blit, nearest): OP_SBLIT. Reuses CHAR's own Bresenham
    // machinery -- literally the same char_num/char_den/acc_x/char_numy/
    // char_deny/acc_y registers, since CHAR and a blit are never in flight at
    // the same time -- against a variable SOURCE width/height (cmd_w/cmd_h,
    // safe here because OP_SBLIT is a brand new opcode with no existing caller
    // to break) instead of the fixed 16px font cell. Per the section 5 finding
    // ("no line buffer needed... one read per output pixel"): every output
    // pixel issues its OWN single-word SDRAM read at the Bresenham-selected
    // source column, going back through A_IDLE between pixels like every other
    // transaction here -- scanout can still preempt between ANY two words, not
    // just between rows. Destination still advances by the sticky DST_STRIDE
    // every output row (reusing blit_dst_addr/blit_mode from B1 unchanged);
    // only the SOURCE row advances, and only when the Y-Bresenham says to.
    // Same 128-entry glyphbuf/127-word limit as OP_COPY/OP_BLIT, same reason,
    // same "not silently fixed here" note.
    // CHAR and SBLIT share one selector-to-ratio map; only CHAR also needs a fixed cell extent.
    // Declared before the scale helpers consume them. Quartus accepted the
    // former declaration-after-use ordering, but standards-strict simulators
    // could not elaborate the module.
    wire [1:0] q_sx;
    wire [1:0] q_sy;

    // Per-axis scale selector for CHAR and SBLIT: 0 = 1x, 1 = 1.5x, 2 = 2x, 3 = 3x. scale_nd() returns
    // the Bresenham step as {num, den}, output column i takes source column floor(i * num / den), so
    // the ratios are 1/1, 2/3, 1/2 and 1/3. Kept as two small constants per selector, not a divider.
    function [5:0] scale_nd(input [1:0] sel);
        case (sel)
            2'd0:    scale_nd = {3'd1, 3'd1};
            2'd1:    scale_nd = {3'd2, 3'd3};
            2'd2:    scale_nd = {3'd1, 3'd2};
            default: scale_nd = {3'd1, 3'd3};
        endcase
    endfunction

    // Extent of a CHAR cell along one axis for the same selector: the 16 pixel font cell at 1x, 1.5x,
    // 2x and 3x (16, 24, 32, 48). The cell is fixed, so this is a plain table, never clamped.
    function [5:0] scale_ext(input [1:0] sel);
        case (sel)
            2'd0:    scale_ext = 6'd16;
            2'd1:    scale_ext = 6'd24;
            2'd2:    scale_ext = 6'd32;
            default: scale_ext = 6'd48;
        endcase
    endfunction

    // The two axes decode independently from the command's own selectors. The extents are widened to
    // 7 bits (the row buffer index width) with bit 6 always 0, since the largest cell is 48.
    wire [5:0] nd_x  = scale_nd(q_sx);
    wire [5:0] nd_y  = scale_nd(q_sy);
    wire [6:0] ext_x = {1'b0, scale_ext(q_sx)};
    wire [6:0] ext_y = {1'b0, scale_ext(q_sy)};
    // B4: the same scale_nd() ratios as CHAR/scale_ext, but against a variable
    // SOURCE width instead of a fixed 16px cell. Multiply-by-small-constant
    // (x3) plus a shift, not a general divider -- cheap, matching section 5's
    // "0 M10K" for this feature (this is ALM cost, a different budget, but
    // still small: a 9-bit-by-3 multiply is adds, not a DSP block). Clamped to
    // 127 -- the same glyphbuf-width limit OP_COPY/OP_BLIT already carry,
    // documented there and not silently widened here either.
    function [8:0] sblit_ext(input [8:0] src, input [1:0] sel);
        reg [10:0] scaled;
        begin
            case (sel)
                2'd0: scaled = {2'd0, src};
                2'd1: scaled = ({2'd0, src} * 11'd3) >> 1;
                2'd2: scaled = {2'd0, src} << 1;
                default: scaled = {2'd0, src} * 11'd3;
            endcase
            sblit_ext = (scaled > 11'd127) ? 9'd127 : scaled[8:0];
        end
    endfunction

    // ---- Command queue: clk_sys pushes, clk_sdram pops ------------------------------------------------
    // One entry per command, CW bits wide (the pack is written below). FAW address bits give 256 slots, but
    // cmd_full rises when 255 commands are held, so the slot under the write pointer is always free when
    // a push is accepted. Both pointers carry one extra top bit: that bit is what tells a full queue from an
    // empty one. A command is "held" from its push until the dispatch pops it; a popped command keeps no slot.
    localparam FAW = 8;
    localparam CW  = 88;
    reg [CW-1:0] cmd_mem [0:(1<<FAW)-1];
    reg [FAW:0]  wr_ptr  = 0;       // clk_sys: pushes accepted since reset (binary)
    reg [FAW:0]  wr_gray = 0;       // the same count in Gray code, registered, so the crossing only ever sees one bit change
    reg [FAW:0]  rd_ptr  = 0;       // clk_sdram: commands popped since reset (binary); the dispatch steps it
    reg [FAW:0]  rd_ptr_g = 0;      // the same count in Gray code, registered; the pop and the reset step it with rd_ptr, and it crosses back to clk_sys
    wire [FAW:0] wr_next = wr_ptr + 1'b1;

    // Binary to Gray, for the pointers on both sides of the crossing.
    // A Gray code only changes one bit per step, so a pointer crossing a clock domain through two flops
    // is read either as its old or its new value, never as garbage. Decoding to binary happens after the
    // crossing, where the value is already stable.
    function [FAW:0] b2g(input [FAW:0] b);
        b2g = b ^ (b >> 1);
    endfunction
    function [FAW:0] gray2bin(input [FAW:0] g);
        reg [FAW:0] b;
        integer i;
        begin
            b[FAW] = g[FAW];
            for (i = FAW - 1; i >= 0; i = i - 1) b[i] = b[i+1] ^ g[i];
            gray2bin = b;
        end
    endfunction

    // The read pointer as clk_sys sees it lags the real one by a few clocks, so the held count seen here
    // can only be too high, never too low: the queue may report full a little late to drain, never lose a command.
    reg [FAW:0] rd_gray_s1 = 0, rd_gray_s2 = 0;
    always @(posedge clk_sys)
        if (reset) begin rd_gray_s1 <= 0; rd_gray_s2 <= 0; end
        else begin rd_gray_s1 <= rd_ptr_g; rd_gray_s2 <= rd_gray_s1; end
    wire [FAW:0] fifo_fill = wr_ptr - gray2bin(rd_gray_s2);   // commands held, 0..255 in use
    assign cmd_full = (fifo_fill >= {1'b0, {FAW{1'b1}}});
    // T3 status (clk_sys). A push while full is dropped by the FIFO; count those so firmware that forgets
    // its poll is visible. gfx_free registered, so a status read is a flop, not a Gray-to-binary decode.
    always @(posedge clk_sys) begin
        if (reset) begin gfx_ovf <= 16'd0; gfx_free <= 9'd255; end
        else begin
            if (cmd_push && cmd_full && gfx_ovf != 16'hFFFF) gfx_ovf <= gfx_ovf + 1'b1;
            gfx_free <= (fifo_fill >= {1'b0, {FAW{1'b1}}}) ? 9'd0 : (9'd255 - fifo_fill);
        end
    end
    // accepted pushes, counted modulo 2^16 and compared with the retired count from clk_sdram (gfx_idle)
    reg [15:0] push_cnt = 0;
    always @(posedge clk_sys)
        if (reset) begin wr_ptr <= 0; wr_gray <= 0;
            push_cnt <= 0;
        end else if (cmd_push && !cmd_full) begin   // a push into a full queue is dropped (and counted in gfx_ovf)
            wr_ptr <= wr_next; wr_gray <= b2g(wr_next);
            push_cnt <= push_cnt + 1'b1;   // T3: accepted pushes (idle = retired count has caught up)
            // B11: cmd_op widened 3->4 bits, taking one of the FIFO word's own 5 padding bits
            // (now 4) -- every other field shifts down by exactly 1 bit, purely mechanical, no
            // width changes to any of them.
            // B12 (B-454): cmd_glyph_hi (2 bits) claims 2 of those 4 remaining padding bits (now 2)
            // -- every field before it (op/addr/fg/bg/w/h/glyph/sx/sy) keeps its EXACT existing bit
            // position; only the tail padding shrinks 4->2 to make room.
            cmd_mem[wr_ptr[FAW-1:0]] <= {cmd_op, cmd_addr[18:0], cmd_fg, cmd_bg, cmd_w, cmd_h,
                                         cmd_glyph,
                                         cmd_sx, cmd_sy, cmd_glyph_hi, 1'b0, (WIDE_DRAW != 0) && cmd_addr[19]};
        end

    // The write pointer as clk_sdram sees it, two flops behind, so the queue looks empty a little longer than it is
    // and never shows an entry before its data is in the memory (the data is written on the same edge wr_gray moves).
    reg [FAW:0] wr_gray_s1 = 0, wr_gray_s2 = 0;
    always @(posedge clk_sdram) begin
        if (reset) begin wr_gray_s1 <= 0; wr_gray_s2 <= 0; end
        else begin wr_gray_s1 <= wr_gray; wr_gray_s2 <= wr_gray_s1; end
    end
    wire fifo_empty = (rd_ptr_g == wr_gray_s2);   // compared at once after a pop, so the next pop sees the new head
    wire [CW-1:0] cmd_mem_rd = cmd_mem[rd_ptr[FAW-1:0]];
    reg  [CW-1:0] cmd_q;     // the queue head, registered one clk_sdram cycle after rd_ptr names it (hence pop_d)
    always @(posedge clk_sdram) cmd_q <= cmd_mem_rd;
    wire [3:0]  q_op    = cmd_q[87:84];
    wire [19:0] q_addr  = {cmd_q[0], cmd_q[83:65]};           // bit 19 rides in the last padding bit, so no other field moved
    wire [15:0] q_fg    = cmd_q[64:49];
    wire [15:0] q_bg    = cmd_q[48:33];
    wire [19:0] q_src   = {(WIDE_DRAW != 0) && q_fg[3], q_fg[2:0], q_bg};      // COPY and the blit class: the source offset
    wire [8:0]  q_w     = cmd_q[32:24];
    wire [8:0]  q_h     = cmd_q[23:15];
    assign q_sx = cmd_q[7:6];
    assign q_sy = cmd_q[5:4];
    // (cmd_q[3:0] is cmd_glyph_hi and padding: read straight from cmd_mem_rd below, never through the head)
    // BAR (B6): lit-row count from cmd_glyph, clamped to the span height.
    // Retimed (B-110): computed off cmd_mem_rd -- the same raw BRAM read data
    // cmd_q itself registers from -- on the SAME clock edge as cmd_q, instead
    // of combinationally from cmd_q afterward. This was found to be the tail
    // of the worst setup path once TAU_BLIT_BLEND's congestion was removed
    // (a clamp compare + subtract feeding straight into the char_fg register
    // in the same cycle as cmd_q's own BRAM-output register): q_bar_lit/
    // q_bar_unlit are already valid registers by the time cmd_q is used for
    // dispatch, so the OP_BAR mux below only sees a plain 2:1 select, not the
    // compare/subtract chain. Same function of the same source data, so BAR
    // command behaviour is bit-for-bit unchanged -- only the pipeline stage
    // the arithmetic sits in moved.
    // B12 (B-454): the 2 new high bits (cmd_glyph_hi, packed at cmd_mem_rd[3:2]) concatenated with
    // cmd_glyph's original 7 low bits ([14:8]) -- BAR-only; CHAR's pre_glyph and RRECT's pre_rrect_r
    // below still read [14:8] alone, unaffected, since 7 bits is exactly right for both of them.
    wire [8:0] pre_bar_lit_raw = {BUG_IGNORE_BAR_HI ? 2'd0 : cmd_mem_rd[3:2], cmd_mem_rd[14:8]};   // cmd_glyph_hi : cmd_glyph
    wire [8:0] pre_bar_h       = cmd_mem_rd[23:15];          // cmd_h field
    wire [8:0] pre_bar_lit     = (pre_bar_lit_raw > pre_bar_h) ? pre_bar_h : pre_bar_lit_raw;
    reg  [8:0] q_bar_lit, q_bar_unlit;
    always @(posedge clk_sdram) begin
        q_bar_lit   <= pre_bar_lit;
        q_bar_unlit <= pre_bar_h - pre_bar_lit;
    end
    wire [8:0] bar_lit   = q_bar_lit;
    wire [8:0] bar_unlit = q_bar_unlit;

    // B4 (OP_SBLIT): output extent from source width/height (q_w/q_h) and scale.
    // Retimed (B-113, following the audit that found this has the identical shape
    // to the BAR bug B-111 fixed): computed off cmd_mem_rd -- the same raw BRAM
    // read cmd_q itself registers from -- on the SAME clock edge as cmd_q, instead
    // of combinationally after it (multiply/shift + compare + clamp, chained
    // straight into char_w/char_rows_left in OP_SBLIT's dispatch). Same function
    // of the same source data, so SBLIT output-extent behaviour is unchanged.
    reg [8:0] q_sblit_out_w, q_sblit_out_h;
    always @(posedge clk_sdram) begin
        q_sblit_out_w <= sblit_ext(cmd_mem_rd[32:24], cmd_mem_rd[7:6]);   // q_w, q_sx
        q_sblit_out_h <= sblit_ext(cmd_mem_rd[23:15], cmd_mem_rd[5:4]);   // q_h, q_sy
    end
    wire [8:0] sblit_out_w = q_sblit_out_w;
    wire [8:0] sblit_out_h = q_sblit_out_h;

    // OP_CHAR: glyph-atlas base offset, retimed the same way (B-113) -- a milder
    // instance of the same shape (two compares, a subtract, a mux) off raw
    // cmd_q/q_glyph, chained into char_base in the dispatch cycle. Computed off
    // cmd_mem_rd on cmd_q's own clock edge instead.
    wire [6:0] pre_glyph = cmd_mem_rd[14:8];
    reg [12:0] q_char_base;
    generate if (FONT_RAM_ENABLE != 0) begin : g_char_base
        // Latin-1: the glyph code is 8 bits, bit 7 is cmd_glyph_hi[0] (R_FB_GO bit 15, packed at cmd_mem_rd[2]).
        // Atlas order: 0x20..0x7E are glyphs 0..94, 0xA0..0xFF are glyphs 95..190 (0x7F..0x9F: the blank glyph 0).
        // Code 0x80 is the favourites star (glyph 191, RAM words 6112..6143); the other C1 codes stay blank.
        // A glyph below 0x80 is sent exactly as before, so the old firmware's CHAR commands (bit 15 = 0) are unchanged.
        wire        hi    = (BUG_FONT_NO_HI != 0) ? 1'b0 : cmd_mem_rd[2];
        wire [7:0]  g8    = {hi, pre_glyph};
        wire [7:0]  gidx_lo = g8 - 8'h20;                                  // 0..94 for 0x20..0x7E
        wire [7:0]  gidx_hi = g8 - 8'hA0 + 8'd95 + ((BUG_FONT_RANGE != 0) ? 8'd1 : 8'd0);   // 95..190 for 0xA0..0xFF
        always @(posedge clk_sdram)
            q_char_base <= ((g8 >= 8'h20) && (g8 <= 8'h7E)) ? {gidx_lo, 5'd0}
                         : (g8 == 8'h80)                    ? {((BUG_FONT_STAR != 0) ? 8'd190 : 8'd191), 5'd0}
                         : (g8 >= 8'hA0)                    ? {gidx_hi, 5'd0}
                         : 13'd0;
    end else begin : g_char_base_rom
        always @(posedge clk_sdram)
            q_char_base <= ((pre_glyph >= 7'h20) && (pre_glyph <= 7'h7E))
                         ? {2'b00, (pre_glyph - 7'h20), 5'd0}
                         : 13'd0;
    end endgenerate

    // B11: radius from cmd_glyph (the same field BAR reuses for its own lit-row count), clamped
    // to 15 -- the 16-entry cut(dy) LUT's own range, comfortably above every radius this project's
    // UI actually uses (max 8). Retimed off cmd_mem_rd on cmd_q's own clock edge, same convention
    // as pre_glyph/pre_bar_lit above (a clamp compare feeding straight into a dispatch register,
    // the exact shape B-109/B-111/B-114 found timing-marginal when left combinational after cmd_q).
    wire [6:0] pre_rrect_r = cmd_mem_rd[14:8];
    reg  [3:0] q_glyph_r;
    always @(posedge clk_sdram)
        q_glyph_r <= (pre_rrect_r > 7'd15) ? 4'd15 : pre_rrect_r[3:0];

    // ---- Row buffer (glyphbuf) ----------------------------------------------------
    // Every command that draws pixels builds one finished output row here first and then lets the
    // memory side pull it out as a single streaming write. Each entry is one RGB565 pixel, 128
    // entries deep, which is also why COPY/BLIT rows stop at 127 words. Not to be confused with the
    // scan-out line buffer:
    // (the line buffer array itself lives in tau_scanout; the engine only drives its write port)
    // glyphbuf holds one row of finished pixels: the engine writes it a pixel per cycle through the
    // single write port below, and it is read back (registered, one cycle later) by
    // tau_sdram_ctrl's streaming-write port one word per burst beat. 64 entries =
    // a full 16 pixel glyph row at 3x is 48 pixels, so 64 entries was ample for text alone; the array
    // is 128 deep so a COPY or BLIT row up to 127 words fits as well.
    //
    // T2-00 (docs/research/TALOS_REVIEW_2026-09-28.md section 1a): the B-327 blend pipeline gave
    // this buffer a SECOND read (bl_bg, in A_COPYRD) and a SECOND write site (the blend write-back
    // below, textually outside the astate case) -- one write port + one read port is MLAB-legal,
    // but two of either is a shape no memory primitive supports, so Quartus fell back to a full
    // register file with mux'd read/write (about 6,500 ALMs instead of about 80 ALMs of MLAB: 7,800
    // ALMs for this whole module with TAU_BLIT_BLEND on, measured, vs 1,313 without). Fix: exactly
    // ONE registered write port (gb_we/gb_addr/gb_data below, computed once per cycle regardless of
    // which site wants to write -- every site that used to write glyphbuf directly now sets these
    // three via blocking assignment instead, so only one non-blocking write statement exists for the
    // whole module), fanned out to TWO identical MLAB copies so each of the two readers gets its own
    // read port. Functionally a no-op: the sites were always mutually exclusive already (one command
    // in flight at a time; the blend write-back only fires while astate is idling or mid-scanline-
    // fill, never while another site's case arm is also writing -- see the comment above bl_v1's
    // declaration).
`ifdef TAU_MLAB_MIGRATE
    // PHASE_F_SPEC.md section 2: every saved fit report shows zero MLAB
    // usage despite the comment above hoping for it -- Quartus was not
    // inferring MLAB on its own, so this forces it explicitly. Simple-dual-
    // port (one write port, one read port), so it is MLAB-legal.
    (* ramstyle = "MLAB, no_rw_check" *) reg [15:0] glyphbuf_a [0:127];
    (* ramstyle = "MLAB, no_rw_check" *) reg [15:0] glyphbuf_b [0:127];
`else
    reg [15:0] glyphbuf_a [0:127];
    reg [15:0] glyphbuf_b [0:127];
`endif
    reg        gb_we;
    reg [6:0]  gb_addr;
    reg [15:0] gb_data;
    reg [15:0] glyph_q;
    always @(posedge clk_sdram) glyph_q <= glyphbuf_a[wsrc_addr[6:0]];
    // The streamed-write data is that registered read, so the memory side sees the word for wsrc_addr
    // exactly one cycle after it asked.
    assign wsrc_q = glyph_q;
    reg  [12:0] font_addr;
    wire [31:0] font_q;                 // two 4-bit-per-pixel coverage words' worth of font: one 8-pixel half row
    generate if (FONT_RAM_ENABLE != 0) begin : g_font_ram
        font_ram u_font (.clk_r(clk_sdram), .raddr(font_addr), .q(font_q),
                         .clk_w(clk_sys), .we(font_we && (BUG_FONT_NO_WRITE == 0)), .waddr(font_waddr), .wdata(font_wdata));
    end else begin : g_font_rom
        font_rom u_font (.clk(clk_sdram), .addr(font_addr[11:0]), .q(font_q));
    end endgenerate
    // Both the ROM and the RAM answer font_addr one clk_sdram cycle later, so font_q is always the registered read.
    // ---- Phase F B8: 256-entry CLUT (one M10K, per PHASE_F_SPEC.md's budget) --
    // Independent write (clk_sys) / read (clk_sdram) ports -- a standard
    // dual-clock block RAM, same registered-read idiom as glyph_q above.
    reg [15:0] clut [0:255];
    always @(posedge clk_sys) if (clut_wr) clut[clut_waddr] <= clut_wdata;
    // clut_raddr is COMBINATIONAL (p0_q's low byte, valid whenever a source word
    // is present), not a register: clut_q's own update below fires on the SAME
    // clk_sdram edge A_CBLIT_RD captures p0_q, so it needs the address available
    // that same cycle to land in clut_q one cycle later, in A_CBLIT_WAIT. A
    // registered clut_raddr (set <= this edge, valid only NEXT edge) would put
    // the CLUT's answer a cycle later than A_CBLIT_WAIT expects it -- found by
    // simulation (an 'x' in the dump), not spotted in review.
    //
    // B9 (Tier 2, section 5): blt_reindex is added here, not looked up as a
    // second table -- "re-index, don't blend" means firmware pre-bakes a
    // shadow/highlight variant of a palette into a different 8-byte-aligned
    // CLUT segment and this offset just selects which one, at zero extra
    // read-port cost (one 8-bit adder, same as B1's addressing already pays).
    // Wraps naturally (8-bit add, no overflow check), same "near free" reasoning
    // as every other sticky field here. BUG_IGNORE_REINDEX forces the plain
    // add away for the mutation test.
    wire [7:0] clut_raddr = p0_q[7:0] + (BUG_IGNORE_REINDEX ? 8'd0 : blt_reindex);
    reg [15:0] clut_q;
    always @(posedge clk_sdram) clut_q <= clut[clut_raddr];
    // B-151: cblit_wval used to be an inline ternary (BUG_CBLIT_NO_LOOKUP ? ... : clut_q) at the
    // glyphbuf write site itself -- B-150's fit found a new setup violation there, on the exact
    // shared glyphbuf write-data network this phase has hit marginal three times before (B-109,
    // B-111, B-116), and it wasn't clear whether the ternary itself (relying on Quartus folding a
    // parameter-constant condition, never actually verified for any of this file's mutation hooks)
    // was contributing extra width there. `generate` gives a HARD elaboration-time guarantee the
    // alternate branch doesn't exist in the netlist at all when off, stronger than hoping a ternary
    // folds -- cheapest possible experiment to isolate that one variable before assuming a real
    // retiming fix (B-111/B-114's own technique) is needed instead.
    wire [15:0] cblit_wval;
    generate
        if (BUG_CBLIT_NO_LOOKUP) begin : g_cblit_bug
            assign cblit_wval = {8'd0, clut_raddr};
        end else begin : g_cblit_ok
            assign cblit_wval = clut_q;
        end
    endgenerate

    // Dispatch state of the drawing engine. One command is in flight at a time:
    // A_IDLE waits for a command, A_FILL serves a scan-out line fill, the ROWFETCH/COMPOSE/
    // COMPOSE_WR states build a CHAR row pixel by pixel, A_COPYRD/A_KEYDST/A_SBLIT/A_CBLIT_*
    // read source (and destination) words into glyphbuf, and A_WRWAIT streams the finished row
    // out to SDRAM before the next row or the retirement.
    localparam A_IDLE=4'd0, A_FILL=4'd1, A_FILL_END=4'd2, A_WRWAIT=4'd3,
               A_ROWFETCH=4'd4, A_COMPOSE=4'd5, A_COPYRD=4'd6, A_KEYDST=4'd7,
               A_SBLIT=4'd8, A_CBLIT_RD=4'd9, A_CBLIT_WAIT=4'd10,
               A_COMPOSE_WR=4'd11, A_CBLIT_BURST=4'd12;
    reg [3:0]  astate = A_IDLE;
    // Scan-out fill request: fill_req_tgl (clk_vid toggle) is sampled through a 3-stage shifter and a change
    // between the last two stages is one request; fill_pending marks a fill in progress, fill_cnt counts its words.
    reg [2:0] fill_req_s  = 0;
    wire      fill_req_edge = (fill_req_s[2] ^ fill_req_s[1]);
    reg       fill_pending = 0;
    reg [9:0] fill_cnt     = 10'd0;
    reg       fill_w640    = 1'b0;       // this fill reads 640 words (sampled when it is issued)
    wire [9:0] fill_words  = fill_w640 ? 10'd640 : FILL_WORDS[9:0];
    reg [9:0] fill_line    = 10'd0;      // the line of the request being served; fill_line_req is stable while its toggle is seen
    always @(posedge clk_sdram) if (fill_req_edge) fill_line <= fill_line_req;

    // Helios H2 (B-340): the flip request (clk_sys -> clk_sdram) and the "it's safe now" vblank pulse
    // (clk_vid -> clk_sdram) each cross with the same toggle-and-sample technique fill_req_tgl/fill_req_s
    // already use just above -- never a raw level. disp_buf only ever changes on a detected vblank edge
    // AND a pending flip; with neither, or with DBUF_ENABLE=0 (flip_req_s tied off below), it stays 0
    // forever, so disp_buf/dbuf_cpu_buf's dbuf_addr() calls above are the same no-op as always.
    reg [2:0] flip_req_s  = 0;
    wire      flip_req_edge = (flip_req_s[2] ^ flip_req_s[1]);
    reg [2:0] vblank_s    = 0;
    wire      vblank_edge = (vblank_s[2] ^ vblank_s[1]);
    reg       flip_pending_r = 0;
    reg       disp_buf_r     = 0;
    assign    dbuf_disp_buf     = disp_buf_r;
    assign    dbuf_flip_pending = flip_pending_r;
    // Command latches. Dispatch copies the fields of the popped command into the registers below and the
    // drawing states run from them alone, so the queue entry is free to be overwritten while a command draws.
    // char_fg is the fill/foreground colour of every command that draws (RECT, BAR, RRECT corners, CHAR),
    // char_bg is the CHAR background; char_addr is the frame offset of the next row to write (19-bit word offset).
    reg [15:0] char_fg = 16'd0, char_bg = 16'd0;
    reg [19:0] char_addr = 20'd0;
    // Cell extent across (7 bits, the row buffer index width), rows still to write, and the two flags that
    // say a row is wanted (char_rows_left_nz) and that the finished row is waiting to be streamed out.
    reg [6:0]  char_w = 7'd0;
    reg [8:0]  char_rows_left = 9'd0;
    reg        char_rows_left_nz = 1'b0, char_row_ready = 1'b0;
    // Scale ratio per axis as a Bresenham step: the source column (row) advances once the accumulator
    // plus num reaches den. SBLIT borrows the X pair and both accumulators. All 3 bits: the largest
    // sum, acc + num, is 2 + 2.
    reg [2:0]  char_num = 3'd1, char_den = 3'd1, char_numy = 3'd1, char_deny = 3'd1;
    reg [2:0]  acc_x = 3'd0, acc_y = 3'd0;
    // Cell position: ox is the output column being composed (0..47) and also its row buffer index, ex the
    // source pixel it samples (0..15), ey the font row of the row being composed (0..15).
    reg [6:0]  ox = 7'd0;
    reg [3:0]  ex = 4'd0, ey = 4'd0;
    // RECT-shaped fills (RUN, RECT, BAR segments, RRECT corners): next row address, rows left, row width.
    reg        rect_active = 1'b0;
    reg [19:0] rect_addr = 20'd0;
    reg [8:0]  rect_rows = 9'd0, rect_w = 9'd0;
    // COPY/BLIT row read: copy_mode picks the burst read path, copy_src is the COPY source row (19-bit
    // word offset), copy_cnt counts the words of the row read so far (and is the glyphbuf write index).
    reg        copy_mode = 1'b0;
    reg [19:0] copy_src = 20'd0;
    reg [7:0]  copy_cnt = 8'd0;
    reg [12:0] char_base;               // glyph index * 32 (ASCII: (glyph - 0x20) * 32)
    // The font row of a CHAR cell is 16 pixels x 4 bits = 64 bits, held as two 32-bit words (pixels 0..7 and
    // 8..15). rowlo is latched during the row fetch; the second word is read straight from font_q when the row is
    // sampled (see rowbits below), rowhi is the matching latch for the second word, should the fetch sequence need it.
    reg [31:0] rowlo = 32'd0, rowhi = 32'd0;
    // Scheduler sideband: astate has already moved to the read's state in the cycle p0_rd_req is high, and char_w is stable
    // for the whole row, so these are combinational decodes (the old path leaves them open and synthesis removes them).
    // A_COPYRD / A_KEYDST / A_CBLIT_BURST end at copy_cnt == char_w[6:0]-1 in 8-bit arithmetic: char_w[6:0] == 0 reads 256.
    assign p0_is_fill = (astate == A_FILL);
    assign p0_rd_len  = (astate == A_FILL) ? fill_words
                      : (astate == A_SBLIT || astate == A_CBLIT_RD) ? 10'd1
                      : (char_w[6:0] == 7'd0) ? 10'd256 : {3'd0, char_w[6:0]};
    reg [1:0]  rowf_cnt = 2'd0;   // row fetch sequencer step: the font memory answers one cycle after its address
    // Line buffer half a scan-out fill writes (bit 0 of the line being served, C-FILL-1): the scan-out reads
    // the other half meanwhile. Captured with the request elsewhere; declared here.
    reg        fill_lb = 1'b0;
    // CHAR's scale selectors and its "this command's row write is a CHAR glyph row" flag, latched from the
    // queue head. They follow it while the engine is idle and freeze once the command has work in flight
    // (dispatch sets char_rows_left_nz on the same edge), so q_sx/q_sy of the NEXT queue entry never reach a
    // CHAR still drawing. One driver, this block.
    reg [1:0]  char_sx = 2'd0, char_sy = 2'd0;
    reg        wr_is_char = 1'b0;
    always @(posedge clk_sdram)
        if (!(rect_active || char_rows_left_nz || char_row_ready)) begin
            char_sx    <= q_sx;
            char_sy    <= q_sy;
            wr_is_char <= (q_op == OP_CHAR);
        end
    // BLIT state (Phase F B1). Full 25-bit addresses (base + offset already
    // summed at dispatch), so it can reach anywhere in SDRAM, not just the
    // FB_BASE-relative 19-bit window COPY is confined to. blit_mode selects
    // this address pair over char_addr/copy_src at every site that drives
    // p0_addr or steps to the next row; everything else (A_COPYRD, A_WRWAIT,
    // the glyphbuf streaming write) is shared, unmodified COPY logic.
    reg        blit_mode;
    reg [24:0] blit_dst_addr, blit_src_addr;

    // BAR state (Phase F B6). A second, queued RECT segment: when the first
    // segment's last row retires in A_WRWAIT, if bar2_pending is set, the
    // engine re-arms rect_active with these values instead of going idle --
    // the width (rect_w) is shared between both segments and untouched.
    reg        bar2_pending;
    reg [19:0] bar2_addr;
    reg [8:0]  bar2_rows;
    reg [15:0] bar2_fg;

    // B11 state (hardware rounded-rect). Generalises bar2_pending from ONE queued follow-up
    // segment to a bounded, LUT-driven SEQUENCE: after the main w x h fill (armed exactly like
    // OP_RECT) retires, rrect_pending hands off into rrect_active mode, which A_IDLE drives one
    // decision at a time -- either skip a whole row with no burst at all (cut(dy)==0, one A_IDLE
    // cycle, matching the design's "bounded skip that cannot delay a pending scanline fill"
    // requirement, since A_IDLE is the single point scanout FILL can always preempt from), or arm
    // rect_active for exactly one 1-row corner segment (TL/TR/BL/BR, rrect_seg 0..3) and let the
    // ordinary A_WRWAIT one-row-burst path carry it, same as every other opcode's row write.
    // rrect_x0/rrect_w/rrect_h/rrect_bg are captured at dispatch (same convention as bar2_*);
    // rrect_r is the radius (cmd_glyph, clamped to the 16-entry LUT's own range, matching BAR's
    // own clamp-at-dispatch precedent for the same field).
    reg        rrect_pending;    // set at dispatch: the main fill about to run is an OP_RRECT's
    reg        rrect_active;     // true from the main fill's retirement until the last corner
    reg [3:0]  rrect_r;          // radius, 0..15 (dy = r - row is looked up in rc_cut_lut)
    reg [19:0] rrect_x0;         // word address of the rect's top-left corner
    reg [8:0]  rrect_w, rrect_h;
    reg [15:0] rrect_bg;
    reg [3:0]  rrect_row;        // 0..r-1
    reg [1:0]  rrect_seg;        // 0=TL 1=TR 2=BL 3=BR

    // dy = r - row (never row itself -- fw/player.c's fb_round_rect_on() computes cut() as a
    // function of distance from the corner CENTRE, dy = r - i, not the row index). One subtract,
    // one 16-entry LUT read, both combinational -- a 16-entry read is a small mux, nothing like
    // the iterative multiply-compare search this table exists specifically to avoid computing here.
    //
    // B-211/B-231: this used to be plain combinational wires read directly by A_IDLE's dispatch
    // (rrect_row -> dy -> cut -> two address adders -> straight into rect_addr, all in the SAME
    // cycle as the dispatch decision) -- 8 logic levels, -2.366 ns worst setup slack, the same
    // *shape* of bug already fixed three times elsewhere (B-111 BAR, B-114 SBLIT/CHAR): a multi-
    // stage arithmetic chain feeding an address register combinationally instead of a cycle ahead.
    // Fixed the same way: turned into functions, called at each of the three points rrect_row/
    // rrect_seg is actually decided (dispatch, the A_IDLE skip-advance, and WRWAIT retirement) to
    // register q_rrect_cut/q_rrect_seg_addr for the row/segment ABOUT TO become current, one cycle
    // before A_IDLE's dispatch needs them -- dispatch then just reads the registers directly, zero
    // extra logic. Same total work, computed a cycle ahead of consumption instead of on the same
    // edge as the wide case-priority decision that also has to select what feeds rect_addr.
    function [4:0] f_rrect_cut(input [3:0] r, input [3:0] row);
        reg [3:0] dy;
        begin
            dy = r - row;
            f_rrect_cut = BUG_IGNORE_RC_CUT ? 5'd0 : rc_cut_lut[dy*5 +: 5];
        end
    endfunction

    // Segment address: TL/BL start at column x0 (rrect_x0's own low bits), TR/BR start cut words
    // short of the right edge (x0 + w - cut); TL/TR read row (y0 + row), BL/BR read the mirrored
    // row (y0 + h - 1 - row). STRIDE (512) per row is a plain left-shift, no multiplier -- the
    // same "cheap because STRIDE is a power of two" property every other opcode's row step relies on.
    function [19:0] f_rrect_seg_addr(input [19:0] x0, input [8:0] w, input [8:0] h,
                                      input [3:0] row, input [1:0] seg, input [4:0] cut);
        reg [19:0] row_addr, mirror_addr;
        begin
            row_addr    = x0 + ({16'd0, row} << SL);
            mirror_addr = x0 + ({11'd0, h - 9'd1 - {5'd0, row}} << SL);
            f_rrect_seg_addr = (seg[1] ? mirror_addr : row_addr)
                             + (seg[0] ? {11'd0, w - {4'd0, cut}} : 20'd0);
        end
    endfunction

    reg [4:0]  q_rrect_cut;         // cut for the row/seg about to be current (registered ahead)
    reg [19:0] q_rrect_seg_addr;    // address for the row/seg about to be current (registered ahead)

    // B2 state: whether THIS row's destination has already been pre-read into
    // glyphbuf. Set when A_KEYDST's burst completes, cleared at the end of
    // every A_COPYRD (so it is always fresh 0 at the start of a new row/command
    // regardless of what the previous command left it at).
    reg        key_dst_done = 1'b0;
    // ---- B5 blend pipeline (B-327) --------------------------------------
    // The old single-cycle read-modify-write (MLAB read -> DSP multiply -> mode
    // mux -> MLAB write, ~12.8 ns vs ~10 ns, B-326) is split in three:
    //   S0 (A_COPYRD): capture source word, read destination word from glyphbuf
    //   S1           : blend_px() from registers only -> bl_r
    //   S2           : write bl_r into glyphbuf
    // Words of one row have distinct indices, so no read-after-write hazard.
    // The row is only released (char_row_ready) once the pipe has drained;
    // bl_drain also blocks new dispatch meanwhile.
    reg        bl_v0 = 1'b0, bl_v1 = 1'b0, bl_drain = 1'b0;
    reg [15:0] bl_fg, bl_bg, bl_r;
    reg [6:0]  bl_i0, bl_i1;

    // B4 (OP_SBLIT) state. sblit_mode selects the conditional (Y-Bresenham-
    // gated) source row step in A_WRWAIT over BLIT's own unconditional one;
    // blit_dst_addr/blit_mode are reused unchanged for the destination side.
    // char_num/char_den/acc_x (X) and char_numy/char_deny/acc_y (Y) are
    // CHAR's own Bresenham registers, reused here rather than duplicated --
    // CHAR and a blit are never in flight at the same time.
    reg        sblit_mode;
    reg [8:0]  sblit_ex;              // current source column, 0..source_w-1
    reg [24:0] sblit_src_row_addr;    // current source ROW's base address

    // B8 (Phase F, section 5 detailed design) state. cblit_mode selects the
    // one-pixel-at-a-time read path (A_CBLIT_RD/A_CBLIT_WAIT below) over
    // COPY/BLIT's multi-word A_COPYRD burst -- deliberately, so the CLUT's own
    // one-cycle M10K read latency never has to be pipelined into that shared,
    // already-hardware-verified burst loop. blit_mode is ALSO set (reused,
    // exactly as OP_SBLIT already does) purely to get blit_dst_addr/
    // blit_src_addr's existing per-row sticky-stride step in A_WRWAIT for free.
    reg        cblit_mode;
    reg        cb_v = 1'b0;          // T3b: a looked-up CBLIT pixel is in clut_q this cycle and is written into glyphbuf at cb_i
    reg [6:0]  cb_i = 7'd0;

    // CHAR coverage: the whole 16 pixel glyph row as 64 bits, 4 bits per pixel. rowlo is the row's first
    // word (pixels 0..7), latched during the row fetch; font_q is the live font output, which is the
    // second word (pixels 8..15) when the row is sampled. Pixel 0 sits in the lowest bits.
    wire [63:0] rowbits = {font_q, rowlo};
    // ex is the source pixel of the cell (0..15): the scale ratio is already applied by the Bresenham
    // step that advances it, so the nibble is picked straight from it, all four bits of ex.
    wire [3:0] cov = rowbits[{ex, 2'b00} +: 4];

    // Coverage 0..15 -> blend weight 0..16 out of 16 (16 needs 5 bits). Straight c/15*16 looks too thin
    // on a dark ground, because the panel's light-on-dark edges are perceived through a gamma curve, so
    // the weights are lifted at the low end. Coverage 0 is exactly the background, 15 exactly the
    // foreground. Light text on a dark ramp (the default polarity). Fitted by tools/gen_text_gamma.py
    // (DARK_TABLE). The contract's derived table (D-T28): it differs from the table shipped up to
    // v0.7.5 in one entry (coverage 5 now gives 9, was 10).
    function [4:0] cov_weight(input [3:0] c);
        case (c)
            4'd0 : cov_weight = 5'd0;
            4'd1 : cov_weight = 5'd4;
            4'd2 : cov_weight = 5'd6;
            4'd3 : cov_weight = 5'd7;
            4'd4 : cov_weight = 5'd8;
            4'd5 : cov_weight = 5'd9;
            4'd6 : cov_weight = 5'd10;
            4'd7 : cov_weight = 5'd11;
            4'd8 : cov_weight = 5'd12;
            4'd9 : cov_weight = 5'd13;
            4'd10: cov_weight = 5'd13;
            4'd11: cov_weight = 5'd14;
            4'd12: cov_weight = 5'd15;
            4'd13: cov_weight = 5'd15;
            4'd14: cov_weight = 5'd16;
            4'd15: cov_weight = 5'd16;
        endcase
    endfunction
    // Light polarity: dark text on a light ramp. Fitted by tools/gen_text_gamma.py (LIGHT_TABLE); the
    // dark table above serves it about 9x worse (RMS 0.17 against 0.02), which reads as heavy, blobby text.
    function [4:0] cov_weight_light(input [3:0] c);
        case (c)
            4'd0 : cov_weight_light = 5'd0;
            4'd1 : cov_weight_light = 5'd0;
            4'd2 : cov_weight_light = 5'd1;
            4'd3 : cov_weight_light = 5'd2;
            4'd4 : cov_weight_light = 5'd2;
            4'd5 : cov_weight_light = 5'd3;
            4'd6 : cov_weight_light = 5'd4;
            4'd7 : cov_weight_light = 5'd4;
            4'd8 : cov_weight_light = 5'd5;
            4'd9 : cov_weight_light = 5'd6;
            4'd10: cov_weight_light = 5'd7;
            4'd11: cov_weight_light = 5'd8;
            4'd12: cov_weight_light = 5'd9;
            4'd13: cov_weight_light = 5'd11;
            4'd14: cov_weight_light = 5'd13;
            4'd15: cov_weight_light = 5'd16;
        endcase
    endfunction

    wire [4:0] cov16 = (text_light && !BUG_IGNORE_TEXT_LIGHT) ? cov_weight_light(cov) : cov_weight(cov);
    // The CHAR pixel: each colour field is mixed on its own value, wt/16 foreground plus (16-wt)/16
    // background, rounded down (R and B are 5 bits, G is 6; all go through 6 bits). The weights sum to 16
    // so the shift by 4 is the exact division; weight 0 or 16 returns the background or foreground.
    function [5:0] mix_ch(input [5:0] f, input [5:0] b, input [4:0] wt);
        reg [10:0] s;
        begin s = f * wt + b * (5'd16 - wt); mix_ch = s[9:4]; end
    endfunction
    wire [5:0] px_r = mix_ch({1'b0, char_fg[15:11]}, {1'b0, char_bg[15:11]}, cov16);
    wire [5:0] px_g = mix_ch(char_fg[10:5], char_bg[10:5], cov16);
    wire [5:0] px_b = mix_ch({1'b0, char_fg[4:0]}, {1'b0, char_bg[4:0]}, cov16);
    wire [15:0] px_color = {px_r[4:0], px_g, px_b[4:0]};
    // Phase F B8 (PHASE_F_SPEC.md section 5, B-157): px_color's own multiply-add
    // used to feed glyphbuf's write-data port combinationally in the same cycle
    // as A_COMPOSE's address/write-select logic -- fine on its own, but B8's
    // OP_CBLIT adds a fourth write source into that same shared network, and
    // quartus_sta traced the resulting violation to exactly this chain (not to
    // anything CBLIT computes). Registering px_color one state earlier
    // (A_COMPOSE_WR below) breaks the combinational chain the same way B-111/
    // B-114 retimed BAR/SBLIT/CHAR's address computes -- here there is no
    // existing earlier register to reuse, so it costs one extra cycle per
    // composed pixel (64 -> 128 worst case for a 4x glyph, ~1.5% -> ~3% of a
    // scanline's slack -- still cheap against the ~4,167-cycle budget).
    reg [15:0] px_color_r;

    // ---- B5: alpha blend (combinational) ---------------------------------
    // One function, reused for R/G/B by passing the channel's own max value --
    // cheaper than three near-identical copies. DSP mode approximates /255 as
    // >>8 (weight 256, not 255), the same pragmatic trade CHAR's own cov_weight
    // above already makes (documented there); at alpha=255 the destination
    // still contributes 1/256, a known, accepted artifact of this common
    // approximation, not an oversight. PSX modes are exactly the shift-add
    // ratios section 5 lists: B/2+F/2 (average), B+F and B+F/4 (saturating
    // add), B-F (saturating subtract, clamped to 0 not wrapped).
    function [7:0] blend_ch(input [7:0] b, input [7:0] f, input [2:0] mode,
                             input [7:0] alpha, input [7:0] chmax);
        reg [15:0] dsp;
        reg [8:0]  sum;
        begin
            case (mode)
                3'd0: begin
                    dsp = f * {1'b0, alpha} + b * (9'd256 - {1'b0, alpha});
                    blend_ch = dsp[15:8];
                end
                3'd1: blend_ch = (b + f) >> 1;
                3'd2: begin sum = {1'b0,b} + {1'b0,f};      blend_ch = (sum > {1'b0,chmax}) ? chmax : sum[7:0]; end
                3'd3: blend_ch = (f > b) ? 8'd0 : (b - f);
                default: begin sum = {1'b0,b} + {1'b0,(f >> 2)}; blend_ch = (sum > {1'b0,chmax}) ? chmax : sum[7:0]; end
            endcase
        end
    endfunction

    // B (destination, already sitting in glyphbuf from the A_KEYDST pre-read)
    // and F (source, the word A_COPYRD just read) -- see that state below for
    // where this is actually used. Channels zero-extended to 8 bits so one
    // function serves the 5-bit R/B and 6-bit G channels alike.
    function [15:0] blend_px(input [15:0] bg, input [15:0] fg, input [2:0] mode, input [7:0] alpha);
        reg [7:0] r, g, b;
        begin
            r = blend_ch({3'd0,bg[15:11]}, {3'd0,fg[15:11]}, mode, alpha, 8'd31);
            g = blend_ch({2'd0,bg[10:5]},  {2'd0,fg[10:5]},  mode, alpha, 8'd63);
            b = blend_ch({3'd0,bg[4:0]},   {3'd0,fg[4:0]},   mode, alpha, 8'd31);
            blend_px = {r[4:0], g[5:0], b[4:0]};
        end
    endfunction

    // B2/B5: whether the word A_COPYRD just read is keyed out. Explicitly
    // checks blt_key_en, not just key_dst_done -- key_dst_done alone used to
    // imply blt_key_en (the only thing that could trigger a pre-read), but
    // now blt_blend_en can trigger one too, so without this check a blend-only
    // blit could accidentally treat a pixel equal to a stale/leftover blt_key
    // value as keyed, even with keying never enabled.
    wire pixel_keyed = key_dst_done && blt_key_en && (p0_q == blt_key) && !BUG_IGNORE_KEY;

    // B5: gated separately from blt_blend_en's own sticky enable bit, per
    // BLIT_BLEND_ENABLE's own comment above.
    wire blend_active = (BLIT_BLEND_ENABLE != 0) && blt_blend_en;

    // A transaction may start only while the port is free and the SDRAM is initialised.
    wire can_sdram = p0_available && sdram_init_complete;
    wire engine_busy = rect_active || char_rows_left_nz || char_row_ready || bl_drain;
    // engine_busy: a command still has rows or a write to do (the blend pipeline counts until it has drained).
    // T3: a command is RETIRED when the engine is back at A_IDLE with nothing chained or in flight. One
    // command is in flight at a time (dispatch below requires chain_idle), so the retire pulse and the
    // dispatch of the next command may fall in the same cycle.
    wire chain_idle  = !engine_busy && !bar2_pending && !rrect_pending && !rrect_active;
    reg  inflight = 1'b0, cur_is_fence = 1'b0, retire_inc = 1'b0, fence_inc = 1'b0;
    reg  pop_d = 1'b0;   // a command was popped in the previous cycle: cmd_q (registered cmd_mem_rd) still holds that entry
    wire retire_now  = (astate == A_IDLE) && inflight && chain_idle;
    wire [15:0] retired_sys;
    tau_cdc_gray_ctr #(.WIDTH(16)) u_retired (.clk_src(clk_sdram), .rst_src(reset), .inc(retire_inc),
                                               .clk_dst(clk_sys), .rst_dst(reset), .count_dst(retired_sys));
    assign gfx_idle = (push_cnt == retired_sys);
    tau_cdc_gray_ctr #(.WIDTH(32)) u_fence (.clk_src(clk_sdram), .rst_src(reset), .inc(fence_inc),
                                             .clk_dst(clk_sys), .rst_dst(reset), .count_dst(gfx_fence));
    // The engine: one clk_sdram state machine that owns the memory port, the row buffer's write port and every
    // one-cycle strobe. The strobes default to 0 each cycle; the arm that wants one raises it.
    always @(posedge clk_sdram) begin
        p0_rd_req        <= 1'b0;
        p0_wr_req        <= 1'b0;
        p0_end_burst_req <= 1'b0;
        p0_wr_stream     <= 1'b0;   // a one-cycle strobe with p0_wr_req; the streamed row write raises it
        lb_we            <= 1'b0;
        fill_done_inc    <= 1'b0;
        pop_d            <= 1'b0;
        retire_inc       <= retire_now;
        fence_inc        <= retire_now && (cur_is_fence || BUG_FENCE_ANY != 0);
        if (retire_now) inflight <= 1'b0;
        // Scan-out fill request: the toggle goes through the three-stage shifter and a change between its last two
        // stages is one request. While a request is waiting or being served the second stage holds, so a further
        // toggle stays in the first stage and is taken only after this fill is done: it is then served on its own,
        // with its own line (fill_line only changes on a request that is taken).
        fill_req_s <= {fill_req_s[1], (fill_pending || astate == A_FILL_END) ? fill_req_s[1] : fill_req_s[0], fill_req_tgl};
        if (fill_req_edge) fill_pending <= 1'b1;
        // Helios H2 (B-340): latch a requested flip, apply it only on the next detected vblank edge --
        // never mid-frame, and never more than once per vblank even if flip_req_edge and vblank_edge
        // land in the same cycle by coincidence (the flip_pending_r check makes a spurious second
        // flip_req_edge before the next vblank simply extend the wait, not double-apply).
        flip_req_s <= {flip_req_s[1:0], dbuf_flip_req_tgl};
        vblank_s   <= {vblank_s[1:0], vblank_tgl};
        // DBUF_ENABLE gates this explicitly (not just trusting the caller to tie dbuf_flip_req_tgl to 0
        // when unbuilt, the way core_game.vh does at the macro level) -- same defensive convention
        // blend_active/pixel_keyed already apply to THEIR enable parameters at the point of use.
        if (DBUF_ENABLE != 0) begin
            if (flip_req_edge) flip_pending_r <= 1'b1;
            if (vblank_edge && flip_pending_r) begin
                disp_buf_r     <= ~disp_buf_r;
                flip_pending_r <= 1'b0;
            end
        end

        // An engine reset abandons whatever is running and empties the queue. A scan-out fill request that is
        // pending stays pending, and fill_seen / fill_done_line are not touched: the scan-out keeps working.
        if (reset) begin
            astate            <= A_IDLE;
            rd_ptr            <= 0;
            rd_ptr_g          <= 0;
            rect_active       <= 1'b0;
            char_rows_left_nz <= 1'b0;
            char_row_ready    <= 1'b0;
            copy_mode         <= 1'b0;
            blit_mode <= 1'b0;
            bar2_pending <= 1'b0;
            rrect_pending <= 1'b0;
            rrect_active  <= 1'b0;
            key_dst_done <= 1'b0;
            bl_v0 <= 1'b0; bl_v1 <= 1'b0; bl_drain <= 1'b0;
            sblit_mode   <= 1'b0;
            cblit_mode   <= 1'b0;
            cb_v <= 1'b0;
            p0_wr_stream <= 1'b0;   // defined (constant-data) after reset, like the other strobes
            inflight <= 1'b0; cur_is_fence <= 1'b0;
        end else begin
            // T2-00: exactly one glyphbuf write port for the whole module (see the comment above
            // glyphbuf_a/glyphbuf_b's declaration). Default "no write"; every site below that used
            // to write glyphbuf directly sets these three via BLOCKING assignment instead (so the
            // value is available this same delta, in program order, before the single non-blocking
            // write at the bottom of this block schedules it) -- everything else about each site is
            // unchanged.
            gb_we = 1'b0;
            // B5 blend pipeline stages S1/S2 (S0 is in A_COPYRD below)
            bl_v0 <= 1'b0;
            bl_v1 <= bl_v0;
            if (bl_v0) begin
                bl_r  <= blend_px(bl_bg, bl_fg, blt_blend_mode, blt_blend_alpha);
                bl_i1 <= bl_i0;
            end
            if (bl_v1) begin gb_we = 1'b1; gb_addr = bl_i1; gb_data = bl_r; end
            cb_v <= 1'b0;
            if (cb_v) begin gb_we = 1'b1; gb_addr = cb_i; gb_data = cblit_wval; end   // T3b: the word read last cycle has been through the CLUT
            if (bl_drain && !bl_v0 && !bl_v1 && !cb_v) begin
                bl_drain       <= 1'b0;
                char_row_ready <= 1'b1;
            end
            // One command's work at a time. A_IDLE is the only state that starts a memory transaction, and so the
            // one place where a waiting scan-out fill goes ahead of any drawing.
            case (astate)
                A_IDLE: begin
                    if (fill_pending && can_sdram) begin
                        p0_addr   <= dbuf_addr({10'd0, fill_line} << SL, dbuf_disp_buf);   // * ROW; H2 (B-340): buffer-1 offset if that's what's displayed
                        p0_rd_req <= 1'b1;
                        fill_cnt  <= 10'd0;
                        fill_w640 <= (WIDE_DRAW != 0) && fill_wide;
                        fill_lb   <= fill_line[0];   // the half of the line buffer is the line's parity
                        astate    <= A_FILL;
                    // A finished row is streamed out before anything else is started for the command.
                    end else if (char_row_ready && can_sdram) begin
                        p0_addr      <= blit_mode ? blit_dst_addr : dbuf_addr(char_addr, dbuf_cpu_buf);   // H2 (B-340)
                        p0_wr_req      <= 1'b1;
                        p0_wr_len      <= {4'd0, char_w};
                        p0_wr_stream   <= 1'b1;
                        p0_byte_en     <= 2'b11;
                        char_row_ready <= 1'b0;
                        astate         <= A_WRWAIT;
                    // A flat fill row (RUN, RECT, BAR, RRECT body and corner segments): constant data, one burst.
                    end else if (rect_active && can_sdram) begin
                        p0_addr      <= dbuf_addr(rect_addr, dbuf_cpu_buf);   // H2 (B-340): also covers BAR/RRECT, which reuse rect_addr
                        p0_wr_req    <= 1'b1;
                        p0_wr_len    <= {2'd0, rect_w};
                        p0_wr_stream <= 1'b0;
                        p0_byte_en   <= 2'b11;
                        p0_data      <= char_fg;
                        astate       <= A_WRWAIT;
                    // B11: the corner sequence, one row/segment decision per A_IDLE cycle -- the
                    // single dispatch point scanout FILL can always preempt from, matching the
                    // design's "skipping only ever happens between bursts" requirement. A row
                    // whose cut(dy) is 0 is skipped with no SDRAM traffic at all (just advancing
                    // rrect_row here, or finishing); a nonzero cut arms rect_active for exactly
                    // ONE 1-row segment and lets the branch above issue it the following cycle,
                    // the same one-cycle-later pattern bar2_pending's own re-arm already uses.
                    end else if (rrect_active && !rect_active && can_sdram) begin
                        if (q_rrect_cut == 5'd0) begin
                            if (rrect_row + 4'd1 >= rrect_r) rrect_active <= 1'b0;
                            else begin
                                rrect_row        <= rrect_row + 4'd1;
                                // B-231: still on the skip path, so seg stays 0 -- register cut/
                                // addr for the NEXT row now, a cycle ahead of needing them again.
                                q_rrect_cut      <= f_rrect_cut(rrect_r, rrect_row + 4'd1);
                                q_rrect_seg_addr <= f_rrect_seg_addr(rrect_x0, rrect_w, rrect_h,
                                                        rrect_row + 4'd1, 2'd0,
                                                        f_rrect_cut(rrect_r, rrect_row + 4'd1));
                            end
                        end else begin
                            rect_addr   <= q_rrect_seg_addr;
                            rect_w      <= {4'd0, q_rrect_cut};
                            rect_rows   <= 9'd1;
                            rect_active <= 1'b1;
                            char_fg     <= rrect_bg;
                        end

                        // The segment itself is written by the flat-fill branch above on the next pass, and its
                        // retirement in A_WRWAIT picks the next segment or row.
                    // B2/B5: a keyed or blended BLIT pre-reads the destination
                    // row into glyphbuf before the source row, so A_COPYRD's
                    // per-word compare/blend below has something to work with.
                    // Every other case (COPY, a plain BLIT) goes straight to
                    // A_COPYRD exactly as before -- key_dst_done starts each
                    // row/command at 0, so this adds nothing unless one of the
                    // two sticky enables is set.
                    end else if (copy_mode && char_rows_left_nz
                                 && !char_row_ready && !bl_drain && can_sdram
                                 && blit_mode && (blt_key_en || blend_active) && !key_dst_done) begin
                        p0_addr   <= blit_dst_addr;
                        p0_rd_req <= 1'b1;
                        copy_cnt  <= 8'd0;
                        astate    <= A_KEYDST;
                    end else if (copy_mode && char_rows_left_nz
                                 && !char_row_ready && !bl_drain && can_sdram) begin
                        p0_addr   <= blit_mode ? blit_src_addr : dbuf_addr(copy_src, dbuf_cpu_buf);   // H2 (B-340)
                        p0_rd_req <= 1'b1;
                        copy_cnt  <= 8'd0;
                        astate    <= A_COPYRD;
                    // B4: one source-pixel read per output column, each its own
                    // transaction back through A_IDLE (see the module-header
                    // comment) -- scanout can preempt between any two pixels,
                    // not just between rows.
                    end else if (sblit_mode && char_rows_left_nz
                                 && !char_row_ready && !bl_drain && can_sdram) begin
                        p0_addr   <= sblit_src_row_addr + {16'd0, sblit_ex};
                        p0_rd_req <= 1'b1;
                        astate    <= A_SBLIT;

                    // Phase F B8: one source word per pixel, same shape as SBLIT's own
                    // one-word-per-transaction read above -- copy_cnt tracks the column
                    // within the row (reset at dispatch, and again per row in A_WRWAIT).
                    end else if (cblit_mode && CBLIT_BURST != 0 && char_rows_left_nz
                                 && !char_row_ready && !bl_drain && can_sdram) begin
                        // T3b: the whole source row in one burst (COPY's shape); copy_cnt is 0 here (reset at dispatch and after every row)
                        p0_addr   <= blit_src_addr;
                        p0_rd_req <= 1'b1;
                        astate    <= A_CBLIT_BURST;
                    end else if (cblit_mode && char_rows_left_nz
                                 && !char_row_ready && !bl_drain && can_sdram) begin
                        p0_addr   <= blit_src_addr + {17'd0, copy_cnt};
                        p0_rd_req <= 1'b1;
                        astate    <= A_CBLIT_RD;

                    end else if (!copy_mode && !sblit_mode && !cblit_mode && char_rows_left_nz && !char_row_ready && !bl_drain) begin
                        // CHAR: start the font fetch of the next cell row. The first font word of font row ey is
                        // 2*ey words into the glyph, and the cell scan of the row starts at its left edge.
                        font_addr <= char_base + {ey, 1'b0};
                        rowf_cnt  <= 2'd0;
                        ox <= 7'd0; ex <= 4'd0; acc_x <= 3'd0;
                        astate    <= A_ROWFETCH;
                    end else if (!fifo_empty && chain_idle && can_sdram && (BUG_POP_STALE != 0 || !pop_d)) begin   // pop_d: cmd_q lags rd_ptr by one cycle; no pop in the cycle right after a pop (a no-work command would otherwise let the next pop read the PREVIOUS entry)
                        pop_d    <= 1'b1;
                        rd_ptr   <= rd_ptr + 1'b1;               // the head is taken; cmd_q holds it for this cycle
                        rd_ptr_g <= b2g(rd_ptr + 1'b1);
                        inflight     <= 1'b1;
                        cur_is_fence <= (q_op == OP_FENCE);
                        case (q_op)
                            OP_FENCE: begin end   // T3: nothing to draw; retires like any command, bumping the fence counter
                            OP_RUN: begin
                                copy_mode <= 1'b0;
                                rect_addr <= q_addr;
                                rect_w    <= q_w;
                                blit_mode <= 1'b0;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode   <= 1'b0;
                                cblit_mode   <= 1'b0;
                                rect_rows   <= 9'd1;                 // one row, the height is ignored
                                rect_active <= (q_w != 9'd0);
                                char_fg     <= q_fg;
                            end
                            OP_CHAR: begin
                                copy_mode     <= 1'b0;
                                blit_mode     <= 1'b0;
                                bar2_pending  <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode    <= 1'b0;
                                cblit_mode    <= 1'b0;
                                char_addr     <= q_addr;
                                char_fg       <= q_fg;
                                char_bg       <= q_bg;
                                char_w        <= ext_x;              // the cell is a fixed 16/24/32/48 words wide
                                char_rows_left    <= {2'd0, ext_y};
                                char_rows_left_nz <= 1'b1;
                                {char_num, char_den}   <= scale_nd(q_sx);
                                {char_numy, char_deny} <= scale_nd(q_sy);
                                // The first row starts its font fetch right at dispatch (ey is 0), one cycle sooner than via A_IDLE.
                                font_addr <= q_char_base;
                                rowf_cnt  <= 2'd0;
                                astate    <= A_ROWFETCH;
                                char_base <= q_char_base;
                                acc_x <= 3'd0; acc_y <= 3'd0;
                                ox <= 7'd0; ex <= 4'd0; ey <= 4'd0;
                            end
                            OP_RECT: begin
                                copy_mode   <= 1'b0;
                                rect_addr   <= q_addr;
                                rect_w      <= q_w;
                                rect_rows   <= q_h;
                                rect_active <= (q_w != 9'd0) && (q_h != 9'd0);
                                char_fg     <= q_fg;
                                blit_mode   <= 1'b0;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode   <= 1'b0;
                                cblit_mode   <= 1'b0;
                            end
                            // B11: identical arm to OP_RECT above (the main w x h fill, cmd_fg) --
                            // rrect_pending is the only difference, handing off into the corner
                            // sequencer (A_WRWAIT's tail, below) once this fill's last row retires.
                            // Radius (cmd_glyph, "otherwise unused outside CHAR", already reused by
                            // BAR for the lit-row count) is clamped to 15, the LUT's own range --
                            // no UI radius this project uses is anywhere near that (max is 8).
                            OP_RRECT: begin
                                copy_mode   <= 1'b0;
                                rect_addr   <= q_addr;
                                rect_w      <= q_w;
                                rect_rows   <= q_h;
                                rect_active <= (q_w != 9'd0) && (q_h != 9'd0);
                                char_fg     <= q_fg;
                                blit_mode   <= 1'b0;
                                bar2_pending <= 1'b0;
                                sblit_mode   <= 1'b0;
                                cblit_mode   <= 1'b0;
                                rrect_pending <= (q_h != 9'd0) && (q_w != 9'd0) && (q_glyph_r != 4'd0);
                                rrect_active  <= 1'b0;
                                rrect_r    <= q_glyph_r;
                                rrect_x0   <= q_addr;
                                rrect_w    <= q_w;
                                rrect_h    <= q_h;
                                rrect_bg   <= q_bg;
                                rrect_row  <= 4'd0;
                                rrect_seg  <= 2'd0;
                            end
                            OP_COPY: begin
                                copy_mode <= 1'b1;
                                char_addr <= q_addr;
                                blit_mode <= 1'b0;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode   <= 1'b0;
                                cblit_mode   <= 1'b0;
                                copy_src          <= q_src;
                                char_w            <= q_w[6:0];   // the low 7 bits, as the row buffer index
                                char_rows_left    <= q_h;
                                char_rows_left_nz <= (q_w != 9'd0) && (q_h != 9'd0);
                                copy_cnt          <= 8'd0;
                            end
                            // Phase F B1: same shape as OP_COPY, but source and destination
                            // are each `sticky_base + flat_offset` rather than FB_BASE/0.
                            // q_addr is the dest offset (as COPY's dest always was); the
                            // source offset reuses the exact {q_fg[2:0],q_bg} packing COPY
                            // already established. Per-row stepping (A_WRWAIT below) adds
                            // the sticky STRIDE instead of a fixed 512.
                            OP_BLIT: begin
                                copy_mode <= 1'b1;
                                blit_mode <= 1'b1;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode   <= 1'b0;
                                cblit_mode   <= 1'b0;
                                blit_dst_addr <= blt_dst_base + {5'd0, q_addr};
                                blit_src_addr <= blt_src_base + {5'd0, q_src};
                                char_w            <= q_w[6:0];   // the low 7 bits, as the row buffer index
                                char_rows_left    <= q_h;
                                char_rows_left_nz <= (q_w != 9'd0) && (q_h != 9'd0);
                                copy_cnt          <= 8'd0;
                            end
                            // Phase F B6: two chained RECT fills (see the module-header
                            // comment above for the field convention). Phase 1 fires now
                            // (unlit, top of the span, if any rows); phase 2 (lit, bottom)
                            // is queued and fires from A_WRWAIT when phase 1's last row
                            // retires. If there is no unlit segment, skip straight to lit.
                            OP_BAR: begin
                                blit_mode  <= 1'b0;
                                sblit_mode <= 1'b0;
                                cblit_mode <= 1'b0;
                                copy_mode  <= 1'b0;
                                rect_addr  <= q_addr;  rect_w <= q_w;   // both segments share the span's top-left and width
                                if (bar_unlit != 9'd0) begin
                                    rect_rows    <= bar_unlit;
                                    rect_active  <= (q_w != 9'd0);
                                    char_fg      <= q_bg;   // unlit colour first
                                    bar2_addr    <= q_addr + ({11'd0, bar_unlit} << SL);
                                    bar2_rows    <= bar_lit;
                                    bar2_fg      <= q_fg;   // lit colour, queued
                                    bar2_pending <= (bar_lit != 9'd0) && (q_w != 9'd0);
                                    rrect_pending <= 1'b0;
                                    rrect_active  <= 1'b0;
                                end else begin
                                    rect_rows    <= bar_lit;
                                    rect_active  <= (bar_lit != 9'd0) && (q_w != 9'd0);
                                    char_fg      <= q_fg;   // fully-lit bar, no phase 2
                                    bar2_pending <= 1'b0;
                                    rrect_pending <= 1'b0;
                                    rrect_active  <= 1'b0;
                                end
                            end
                            // Phase F B4: see the module-header comment above. Output
                            // extent (sblit_out_w/h) and the Bresenham ratios (nd_x/nd_y,
                            // shared with CHAR) are computed once here; A_IDLE issues one
                            // source-pixel read per output column from here on.
                            OP_SBLIT: begin
                                copy_mode  <= 1'b0;   // NOT the COPY/BLIT burst-read path
                                blit_mode  <= 1'b1;   // reuse blit_dst_addr's per-row dest step
                                sblit_mode <= 1'b1;
                                cblit_mode <= 1'b0;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                blit_dst_addr      <= blt_dst_base + {5'd0, q_addr};
                                sblit_src_row_addr <= blt_src_base + {5'd0, q_src};
                                {char_num, char_den}   <= scale_nd(q_sx);
                                {char_numy, char_deny} <= scale_nd(q_sy);
                                char_w            <= sblit_out_w[6:0];
                                char_rows_left    <= sblit_out_h;
                                char_rows_left_nz <= (sblit_out_w != 9'd0) && (sblit_out_h != 9'd0);
                                sblit_ex <= 9'd0; acc_x <= 3'd0; acc_y <= 3'd0;
                                copy_cnt <= 8'd0;
                            end
                            // Phase F B8 ("B8 detailed design", PHASE_F_SPEC.md section 5): CLUT
                            // blit. Reuses OP_BLIT's own addressing (blit_dst_addr/blit_src_addr,
                            // sticky base+stride via blit_mode) but reads ONE source word per
                            // pixel (A_CBLIT_RD/A_CBLIT_WAIT below), like OP_SBLIT's single-word
                            // transactions -- not OP_COPY/OP_BLIT's multi-word A_COPYRD burst --
                            // specifically so the CLUT's one-cycle M10K read latency never has to
                            // be pipelined into that shared, already-hardware-verified burst loop.
                            OP_CBLIT: begin
                                copy_mode  <= 1'b0;
                                blit_mode  <= 1'b1;   // reuse blit_dst_addr/blit_src_addr's per-row stride step
                                sblit_mode <= 1'b0;
                                cblit_mode <= 1'b1;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                blit_dst_addr <= blt_dst_base + {5'd0, q_addr};
                                blit_src_addr <= blt_src_base + {5'd0, q_src};
                                char_w            <= q_w[6:0];   // the low 7 bits, as the row buffer index
                                char_rows_left    <= q_h;
                                char_rows_left_nz <= (q_w != 9'd0) && (q_h != 9'd0);
                                copy_cnt  <= 8'd0;
                            end
                            default: begin
                                // Reserved opcodes: nothing to draw, retire without touching memory.
                                copy_mode     <= 1'b0;
                                cblit_mode  <= 1'b0;
                                blit_mode   <= 1'b0;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                                sblit_mode   <= 1'b0;
                            end
                        endcase
                    end
                end
                A_FILL: begin
                    if (p0_data_available) begin
                        lb_we    <= 1'b1;                      // one word of the scan-out line per beat
                        lb_waddr <= {fill_lb, fill_cnt};
                        lb_wdata <= p0_q;
                        fill_cnt <= fill_cnt + 10'd1;
                        if (fill_cnt == fill_words - 10'd1) begin
                            p0_end_burst_req <= 1'b1;
                            astate           <= A_FILL_END;   // one more cycle, so the last word is in the line buffer
                        end
                    end
                end
                A_FILL_END: begin
                    if (fill_pending) begin fill_done_inc <= 1'b1; fill_done_line <= fill_line; fill_seen <= 1'b1; end
                    fill_pending <= fill_req_edge;           // a request seen this very cycle stays pending
                    if (can_sdram) astate <= A_IDLE;          // leave only once the port is free again
                end
                // The row (or flat fill) just sent: wait for the memory to say it is written, then step the rows.
                A_WRWAIT: begin
                    if (p0_ready) begin
                        astate         <= A_IDLE;
                        char_addr      <= char_addr + ROW;   // next row (CHAR/COPY)
                        copy_src       <= copy_src + ROW;
                        // BLIT's own address pair steps by the sticky stride instead
                        // (dead but harmless for every other op, same as ey/acc_y below).
                        blit_dst_addr  <= blit_dst_addr + (BUG_IGNORE_BLIT_STRIDE ? {5'd0, ROW} : {14'd0, dst_stride_w});
                        blit_src_addr  <= blit_src_addr + (BUG_IGNORE_BLIT_STRIDE ? {5'd0, ROW} : {14'd0, src_stride_w});
                        char_rows_left <= char_rows_left - 9'd1;
                        if (char_rows_left == 9'd1) begin
                            char_rows_left_nz <= 1'b0;       // that was the command's last row
                            blit_mode         <= 1'b0;
                            sblit_mode        <= 1'b0;
                            cblit_mode        <= 1'b0;
                        end
                        // B4: reset the per-row pixel scan for the NEXT output row.
                        // Dead but harmless for every other op (same reasoning as the
                        // char_addr/copy_src/blit_*_addr steps above, which SBLIT
                        // itself never reads).
                        if (sblit_mode) begin
                            copy_cnt <= 8'd0;
                            sblit_ex <= 9'd0;
                            acc_x    <= 3'd0;
                        end
                        // B8: same per-row reset, cblit's own column counter only
                        // (it has no source-column Bresenham state to reset).
                        if (cblit_mode) copy_cnt <= 8'd0;
                        // Horizontally the source column follows a Bresenham accumulator (the scan above), and
                        // vertical scaling can be fractional too. SBLIT steps its
                        // OWN source-row address (sblit_src_row_addr, by the sticky
                        // STRIDE) instead of CHAR's font-cell row index (ey).
                        if (acc_y + char_numy >= char_deny) begin
                            acc_y <= acc_y + char_numy - char_deny;
                            if (sblit_mode)
                                sblit_src_row_addr <= sblit_src_row_addr + {14'd0, src_stride_w};
                            else
                                ey <= ey + 4'd1;
                            end else begin
                                acc_y <= acc_y + char_numy;
                            end
                        // Flat fills: next row address and rows left (the retirement test below overrides them).
                        rect_addr <= rect_addr + ROW;
                        rect_rows <= rect_rows - 9'd1;
                        if (rect_rows == 9'd1) begin
                            // Phase F B6: the last row of the current segment just
                            // retired. If a second (lit) segment is queued, re-arm
                            // rect_active with it instead of going idle -- these
                            // overrides win over the two lines above (same cycle,
                            // same always block: last non-blocking assign to a
                            // signal wins).
                            if (bar2_pending) begin
                                rect_addr    <= bar2_addr;
                                rect_rows    <= bar2_rows;
                                rect_active  <= 1'b1;
                                char_fg      <= bar2_fg;
                                bar2_pending <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b0;
                            end else if (rrect_pending) begin
                                // B11: the main w x h fill just retired -- hand off into the
                                // corner sequence. A_IDLE drives every subsequent step (skip or
                                // arm one segment) one decision at a time from here.
                                // B-231: register q_rrect_cut/q_rrect_seg_addr for row0/seg0 HERE,
                                // the real hand-off point, one cycle ahead of A_IDLE's first read --
                                // not at OP_RRECT dispatch, which could be many rows-of-the-main-
                                // fill earlier and would be stale by the time this fires.
                                rect_active   <= 1'b0;
                                rrect_pending <= 1'b0;
                                rrect_active  <= 1'b1;
                                rrect_row     <= 4'd0;
                                rrect_seg     <= 2'd0;
                                q_rrect_cut      <= f_rrect_cut(rrect_r, 4'd0);
                                q_rrect_seg_addr <= f_rrect_seg_addr(rrect_x0, rrect_w, rrect_h,
                                                        4'd0, 2'd0, f_rrect_cut(rrect_r, 4'd0));
                            end else if (rrect_active) begin
                                // B11: one corner segment (TL/TR/BL/BR) just retired. Advance to
                                // the next segment of the same row, or -- after BR -- to the next
                                // row (A_IDLE re-checks cut(dy) for it; a row whose cut is 0 is
                                // skipped there with no burst at all). Finish once every row 0..r-1
                                // has been visited.
                                rect_active <= 1'b0;
                                if (rrect_seg == 2'd3) begin
                                    if (rrect_row + 4'd1 >= rrect_r) rrect_active <= 1'b0;
                                    else begin
                                        rrect_row <= rrect_row + 4'd1;
                                        rrect_seg <= 2'd0;
                                        rrect_active <= 1'b1;
                                        // B-231: new row -- cut may change, recompute both.
                                        q_rrect_cut      <= f_rrect_cut(rrect_r, rrect_row + 4'd1);
                                        q_rrect_seg_addr <= f_rrect_seg_addr(rrect_x0, rrect_w, rrect_h,
                                                                rrect_row + 4'd1, 2'd0,
                                                                f_rrect_cut(rrect_r, rrect_row + 4'd1));
                                    end
                                end else begin
                                    rrect_seg    <= rrect_seg + 2'd1;
                                    rrect_active <= 1'b1;
                                    // B-231: same row -- cut is unchanged, reuse the already-
                                    // registered q_rrect_cut rather than recomputing it.
                                    q_rrect_seg_addr <= f_rrect_seg_addr(rrect_x0, rrect_w, rrect_h,
                                                            rrect_row, rrect_seg + 2'd1, q_rrect_cut);
                                end
                            end else begin
                                rect_active <= 1'b0;
                            end
                        end
                    end
                end

                // ------------------------------------------ COPY / BLIT row read --
                A_COPYRD: begin
                // B2: when this row's destination was pre-read (key_dst_done),
                // a source word equal to the sticky KEY colour is dropped --
                // glyphbuf already holds that destination pixel from A_KEYDST,
                // so simply not overwriting it IS the "show destination
                // through" behaviour. B5: otherwise, if blending is enabled,
                // combine the just-read source with the destination pixel
                // A_KEYDST already left sitting in this same glyphbuf slot --
                // an ordinary read-then-write of one memory word, not a
                // same-cycle read/write race (the read reflects A_KEYDST's
                // write from several cycles earlier, not this one). Key takes
                // priority over blend: a keyed pixel is fully transparent, so
                // blending it would be wrong, not just redundant.
                    // One source word per cycle while the burst runs; copy_cnt is its column in the row.
                    if (p0_data_available) begin
                        if (!pixel_keyed) begin
                            if (key_dst_done && blend_active && !BUG_BLEND_ALWAYS_SRC) begin
                                bl_fg <= p0_q;
                                bl_bg <= glyphbuf_b[copy_cnt[6:0]];
                                bl_i0 <= copy_cnt[6:0];
                                bl_v0 <= 1'b1;
                            end else begin
                                gb_we = 1'b1; gb_addr = copy_cnt[6:0]; gb_data = p0_q;
                            end
                        end
                        if (copy_cnt == char_w[6:0] - 7'd1) begin   // last word of the row (a width of 0 reads 256 words)
                            p0_end_burst_req <= 1'b1;
                            if (key_dst_done && blend_active && !BUG_BLEND_ALWAYS_SRC)
                                bl_drain <= 1'b1;      // released once S1/S2 drain
                            else
                                char_row_ready <= 1'b1;
                            key_dst_done     <= 1'b0;   // fresh for the next row
                            copy_cnt         <= 8'd0;      // the next row starts at column 0
                            astate           <= A_IDLE;
                        end else begin
                            copy_cnt <= copy_cnt + 8'd1;
                        end
                    end
                end
                // -------------------------------- B2: destination pre-read --
                // Structurally identical to A_COPYRD's own read loop (same
                // burst-into-glyphbuf shape), but unconditional -- every
                // destination pixel is kept until the source phase decides
                // whether to overwrite it.
                A_KEYDST: begin
                    if (p0_data_available) begin
                        gb_we = 1'b1; gb_addr = copy_cnt[6:0]; gb_data = p0_q;
                        if (copy_cnt == char_w[6:0] - 7'd1) begin   // last word of the destination row
                            p0_end_burst_req <= 1'b1;
                            key_dst_done     <= 1'b1;
                            copy_cnt         <= 8'd0;      // the source read of this same row starts at column 0
                            astate           <= A_IDLE;
                        end else begin
                            copy_cnt <= copy_cnt + 8'd1;
                        end
                    end
                end
                // -------------------------------------- B4: one-pixel read --
                // Response to the single-word read A_IDLE just issued. Stores
                // it, ends that one-word transaction, and either marks the row
                // done (char_row_ready, same write path every other opcode
                // uses) or steps the X-Bresenham and goes back to A_IDLE for
                // the NEXT pixel's read -- never chains a second request
                // directly from here.
                A_SBLIT: begin
                    if (p0_data_available) begin
                        gb_we = 1'b1; gb_addr = copy_cnt[6:0]; gb_data = p0_q;
                        p0_end_burst_req <= 1'b1;
                        if (copy_cnt == char_w[6:0] - 7'd1) begin   // last output column of the row
                            char_row_ready <= 1'b1;
                        end else begin
                            copy_cnt <= copy_cnt + 8'd1;
                            if (BUG_SBLIT_NO_SCALE || (acc_x + char_num >= char_den)) begin
                                acc_x    <= acc_x + char_num - char_den;
                                sblit_ex <= sblit_ex + 9'd1;
                            end else begin
                                acc_x <= acc_x + char_num;
                            end
                        end
                        astate <= A_IDLE;
                    end
                end

                // -------------------------------------- B8: CLUT blit read --
                // Two cycles per pixel, same "one word, its own transaction"
                // shape as A_SBLIT above: A_CBLIT_RD ends the single-word burst
                // the instant the source word arrives (clut_raddr, a wire, is
                // already presenting p0_q's low byte to the CLUT that same
                // cycle); A_CBLIT_WAIT is the one cycle clut_q's registered
                // (M10K) output needs to become valid, then writes it into
                // glyphbuf exactly where every other opcode's per-pixel write
                // lands.
                // T3b: the burst version. Every cycle a source word is present (p0_data_available) clut_raddr already shows its index, so clut_q holds the
                // looked-up colour the NEXT cycle, when cb_v writes it into glyphbuf at the pixel's own column; the row is released (bl_drain, the blend's
                // existing hold) only after that last write.
                A_CBLIT_BURST: begin
                    if (p0_data_available) begin
                        cb_v <= 1'b1;
                        cb_i <= (BUG_CBLIT_SHIFT != 0) ? (copy_cnt[6:0] - 7'd1) : copy_cnt[6:0];
                        if (copy_cnt == char_w[6:0] - 7'd1 - ((BUG_CBLIT_EARLY != 0) ? 7'd1 : 7'd0)) begin
                            p0_end_burst_req <= 1'b1;
                            bl_drain <= 1'b1;
                            astate <= A_IDLE;
                        end else copy_cnt <= copy_cnt + 8'd1;
                    end
                end
                A_CBLIT_RD: begin
                    if (p0_data_available) begin
                        p0_end_burst_req <= 1'b1;
                        astate           <= A_CBLIT_WAIT;
                    end
                end
                A_CBLIT_WAIT: begin
                    gb_we = 1'b1; gb_addr = copy_cnt[6:0]; gb_data = cblit_wval;
                    if (copy_cnt == char_w[6:0] - 7'd1) begin   // last pixel of the row
                        char_row_ready <= 1'b1;
                    end else begin
                        copy_cnt <= copy_cnt + 8'd1;
                    end
                    astate <= A_IDLE;
                end

                // ---------------------------------------- CHAR: font row fetch --
                // The font memory answers an address one clk_sdram cycle after it is presented, so the two 32-bit
                // words of this cell row (pixels 0..7, then 8..15) take four steps: present the first address,
                // wait, latch the first word into rowlo while presenting the second address, wait. The second word
                // is then simply font_q when A_COMPOSE samples pixels 8..15: font_addr stays on it for the row.
                A_ROWFETCH: begin
                    case (rowf_cnt)
                        2'd0: begin
                            font_addr <= char_base + {8'd0, ey, 1'b0};
                            rowf_cnt  <= 2'd1;
                        end
                        2'd1: rowf_cnt <= 2'd2;
                        2'd2: begin
                            rowlo     <= font_q;
                            font_addr <= char_base + {8'd0, ey, 1'b1};
                            rowf_cnt  <= 2'd3;
                        end
                        default: begin
                            rowf_cnt <= 2'd0;
                            astate   <= A_COMPOSE;
                        end
                    endcase
                end
                // B-157: split into two states so px_color's multiply-add
                // settles into a register (px_color_r) before anything writes
                // glyphbuf, instead of feeding the write port combinationally
                // in the same cycle as A_COMPOSE_WR's address/advance logic.
                // ox/ex/acc_x are unchanged here -- px_color is computed for
                // THIS ox, and A_COMPOSE_WR uses the same ox to write it, then
                // advances for the next pixel. Two cycles per pixel now, worst
                // case 128 for a 4x glyph -- still ~3% of a scanline's slack.
                A_COMPOSE: begin
                    px_color_r <= px_color;
                    astate     <= A_COMPOSE_WR;
                end
                A_COMPOSE_WR: begin
                    gb_we = 1'b1; gb_addr = ox[5:0]; gb_data = px_color_r;
                    // Last column: the row is finished. The per-row scan state goes back to column 0 for the next row.
                    if (ox == char_w - 7'd1) begin
                        char_row_ready <= 1'b1;
                        ox     <= 7'd0;
                        ex     <= 4'd0;
                        acc_x  <= 3'd0;
                        astate <= A_IDLE;
                    end else begin
                        ox <= ox + 7'd1;
                        if (acc_x + char_num >= char_den) begin   // the Bresenham step moves to the next source pixel
                            ex    <= ex + 4'd1;
                            acc_x <= acc_x + char_num - char_den;
                        end else acc_x <= acc_x + char_num;
                        astate <= A_COMPOSE;
                    end
                end
            endcase

            // T2-00: the single merged write, fanned out to both MLAB copies. gb_we/gb_addr/gb_data
            // were set (at most once, via blocking assignment) by whichever site above wanted to
            // write this cycle -- this is the only place either array is ever written.
            if (gb_we) begin
                glyphbuf_a[gb_addr] <= gb_data;
                glyphbuf_b[gb_addr] <= gb_data;
            end
        end
    end
    // ======================================================================
    // B-172: In-System Sources and Probes -- live JTAG readback of the draw
    // engine's dispatch state, for exactly the "what is it stuck on" question
    // a genuine hang leaves no other way to answer (docs/JTAG_DEBUG_ACCESS.md
    // section 3: no internal-signal visibility exists in any shipped
    // bitstream today). Deliberately the cheapest tool for this job, not
    // SignalTap: a hang is a state that stops changing, so a plain live probe
    // answers it -- no trigger, no capture depth, near-zero M10K (unlike
    // SignalTap's capture buffers, which would compete for the ~9-10 free
    // M10K blocks this project has left). Read-only (source_width kept at its
    // required minimum; nothing is ever driven back into the design from
    // JTAG). Default OFF -- gated behind its own macro so it costs nothing
    // unless a Diagnostic-Build-only debug variant explicitly turns it on;
    // never part of the release or the normal Diagnostic Build fit.
    //
    // Probe bits (19, LSB first): astate[3:0] (the dispatch state itself --
    // A_IDLE=0 through A_COMPOSE_WR=11, see the astate localparam list
    // above); fifo_fill[8:0] (command FIFO occupancy, already computed
    // above -- 0 stuck non-zero would mean commands are queued but never
    // draining; 256 stuck full would mean the CPU can't even push a new one);
    // blit_mode, cblit_mode, sblit_mode, copy_mode, rect_active, bar2_pending
    // (6 bits -- which multi-cycle operation's own path is active, the most
    // direct answer to "which opcode was it on" a hang can give).
`ifdef TAU_ISSP
    altsource_probe #(
        .sld_auto_instance_index("YES"),
        .sld_instance_index(0),
        .instance_id("BLIT"),
        .probe_width(19),
        .source_width(1),
        .source_initial_value("0"),
        .enable_metastability("NO")
    ) u_issp_blit (
        .source_clk (clk_sdram),
        .probe       ({bar2_pending, rect_active, copy_mode, sblit_mode, cblit_mode, blit_mode,
                        fifo_fill, astate}),
        .source      ()
    );

    // B-435: a second instance for the B5 blend pipeline itself (bl_fg/bl_bg/bl_r, docs/AUDIT_TRAIL.md
    // B-327), built after B-433/B-434's firmware-only diagnostics both came back clean (the gradient
    // strip's SDRAM content is provably correct, and the sticky SRC_BASE/DST_BASE fields read zero at
    // the exact moment of each attempted blend) -- ruling out every explanation reachable from the CPU
    // side and leaving the blend datapath itself as the one thing left to look at. Unlike BLIT's own
    // dispatch-state probe (useful for a genuine hang, a state that stops changing), the blend pipeline
    // updates every cycle mid-burst -- but bl_fg/bl_bg/bl_r/bl_v0/bl_v1/bl_i1 are plain registers that
    // simply hold their last-written value once a burst ends (nothing resets them between commands),
    // so a read taken during the idle gap between two Winamp Scope frames (tens of ms, far longer than
    // one JTAG poll) reliably shows the LAST pixel's blend inputs and output -- enough to hand-check
    // bl_r against blend_px(bl_bg, bl_fg, mode, alpha) computed the same way the RTL does, and to see
    // whether bl_bg (the pre-read destination pixel) looks like plausible on-screen content at all.
    //
    // Probe bits (70, LSB first): bl_fg[15:0] (source/strip pixel just read), bl_bg[15:0] (pre-read
    // destination pixel from A_KEYDST, B2/B5's shared mechanism), bl_r[15:0] (the computed blend
    // result, about to be written into glyphbuf), bl_i1[6:0] (the glyphbuf column this result writes
    // to -- confirms which pixel of the row these values belong to), blend_active (whether the sticky
    // BLEND field is actually on right now), key_dst_done, bl_v0, bl_v1 (pipeline stage valids -- both
    // should read 0 between frames if reading during genuine idle, confirming this isn't a mid-burst
    // tear of the snapshot).
    //
    // B-440 (widened): + blt_blend_alpha[7:0], blt_blend_mode[2:0] -- the two module INPUT ports
    // blend_px() itself is actually called with. Built after firmware's own shadow (dbg_blend_alpha,
    // fw/blit_probe.inc) proved correct: the owner read exact matches for (100-trail)*256/100 at three
    // different trail settings (153/243/51 for 40/5/80%), live, in both the normal and the actively-
    // accumulating state -- meaning firmware writes the right alpha to R_BLT_DATA every single frame,
    // yet the trail still never visibly fades regardless of which alpha was requested. The remaining
    // explanation this rules everything else out in favour of: the sticky field's OWN hardware storage
    // (whatever register `blt_blend_alpha` actually is, upstream of this module in tau_soc.v) isn't
    // correctly latching what gets written to it, so `blend_px()` computes correctly from an alpha that
    // was never what firmware intended in the first place. Comparing THIS probe's `blt_blend_alpha`
    // against what firmware's own shadow reports for the same moment is the direct test.
    altsource_probe #(
        .sld_auto_instance_index("YES"),
        .sld_instance_index(1),
        .instance_id("BLND"),
        .probe_width(70),
        .source_width(1),
        .source_initial_value("0"),
        .enable_metastability("NO")
    ) u_issp_blend (
        .source_clk (clk_sdram),
        .probe       ({blt_blend_mode, blt_blend_alpha, bl_v1, bl_v0, key_dst_done, blend_active, bl_i1, bl_r, bl_bg, bl_fg}),
        .source      ()
    );
`endif

endmodule

