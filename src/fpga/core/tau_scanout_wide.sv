// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tau_scanout_wide.sv -- 640 x 360 scanout for the docked 16:9 mode (0.9 goal 9.9 stage B, RTL bundle R2): a 24 MHz pixel clock, 800 x 500 total
// (exactly 60.000 Hz), active columns hc 8..647, active lines vc 4..363, the same fill-request / vblank / late-line protocol as tau_scanout.sv
// (same ports, except the line-buffer write address is 11 bits wide: two halves of 1,024 words, one line per half).
//
// Same structure as tau_scanout.sv, so the firmware-visible contract (a fill request for line n arrives one line ahead, line n is the picture row n,
// parity half = line & 1) does not change.
//
// Two picture widths in one raster: `wide_req` (a clk_sys level) selects 640 or 400 active columns; clock, totals, sync and line timing stay the same, so no clock is ever
// switched. A change is taken at the start of a frame. That frame keeps its width and asks APF for the new scaler slot (SLOT_NARROW / SLOT_WIDE of video.json, in the word
// right after DE falls on every line: "to take effect on the next frame"); the next frame has the new width. NOT wired to the draw engine yet
// (docs/specs/features/graphics/DOCKED_16_9_SPEC.md section 10). BUG_* are mutation hooks for sim/tb_tau_scanout_wide.v and sim/tb_tau_scanout_modes.v.
// =============================================================================
`default_nettype none

module tau_scanout_wide #(
    parameter [2:0] SLOT_NARROW = 3'd0,  // video.json scaler_modes index of the 400 x 360 picture
    parameter [2:0] SLOT_WIDE   = 3'd1,  // ... and of the 640 x 360 one
    parameter BUG_SLOT_LATE = 0,  // the slot is asked for only together with the new width
    parameter BUG_MID_FRAME = 0,  // the width changes at once, inside a frame
    parameter BUG_NO_SLOT   = 0,  // no slot word
    parameter BUG_NARROW_W  = 0,  // 401 columns in the narrow picture
    parameter BUG_ACT_X    = 0,   // active window one pixel late
    parameter BUG_ACT_W    = 0,   // 639 active pixels instead of 640
    parameter BUG_HS       = 0,   // horizontal sync one pixel late
    parameter BUG_PARITY   = 0,   // line-buffer half taken from the wrong parity
    parameter BUG_VBLANK   = 0,   // vblank_tgl one line early
    parameter BUG_NO_PAINT = 0,   // picture not gated by painted
    parameter BUG_H_TOT    = 0,   // 799 clocks per line
    parameter BUG_REQ_EARLY = 0   // fill request two lines ahead
) (
    input  wire        reset,
    input  wire        clk_sys,
    input  wire        clk_sdram,
    input  wire        clk_vid,

    input  wire        wide_req,         // clk_sys level: 1 = the 640-wide picture
    output wire        wide_act,         // clk_vid: the width of the frame being shown

    input  wire        cmd_push,

    input  wire        lb_we,
    input  wire [10:0] lb_waddr,
    input  wire [15:0] lb_wdata,

    input  wire        fill_done_inc,
    input  wire [9:0]  fill_done_line,
    input  wire        fill_seen,

    output wire [15:0] underflow_cnt,

    output reg         fill_req_tgl  = 1'b0,
    output reg  [9:0]  fill_line_req = 10'd0,
    output reg         vblank_tgl    = 1'b0,

    output reg  [23:0] video_rgb     = 24'd0,
    output reg         video_de      = 1'b0,
    output reg         video_hs      = 1'b0,
    output reg         video_vs      = 1'b0,
    output wire [8:0]  scan_vc
);

    wire _unused_ok = &{1'b0, fill_done_inc, 1'b0};

    // ---- counters: 800 x 500 -------------------------------------------------
    reg [10:0] hc = 11'd0;
    reg [10:0] vc = 11'd0;
    wire h_last = (hc == ((BUG_H_TOT != 0) ? 11'd798 : 11'd799));
    wire v_last = (vc == 11'd499);

    always @(posedge clk_vid) begin
        if (reset) begin
            hc <= 11'd0;
            vc <= 11'd0;
        end else begin
            hc <= h_last ? 11'd0 : hc + 11'd1;
            if (h_last) vc <= v_last ? 11'd0 : vc + 11'd1;
        end
    end

    assign scan_vc = vc[8:0];

    // ---- picture width: the slot request first, the width one frame later -----
    reg [2:0] wide_sync = 3'b000;
    reg       slot_wide = 1'b0, wide_r = 1'b0;
    always @(posedge clk_vid) begin
        wide_sync <= {wide_sync[1:0], wide_req};
        if (reset) begin
            slot_wide <= wide_sync[2];
            wide_r    <= wide_sync[2];
        end else if (h_last && v_last) begin
            slot_wide <= wide_sync[2];
            wide_r    <= slot_wide;
        end
    end
    wire       wide     = (BUG_MID_FRAME != 0) ? wide_sync[2] : wide_r;
    wire [2:0] slot     = ((BUG_SLOT_LATE != 0) ? wide_r : slot_wide) ? SLOT_WIDE : SLOT_NARROW;
    wire [23:0] eol_word = (BUG_NO_SLOT != 0) ? 24'd0 : {8'd0, slot, 13'd0};   // parameter in 23:13, function 0 (set scaler slot) in 2:0
    assign wide_act = wide_r;

    // ---- fill request and vertical-blank toggle (as tau_scanout) --------------
    wire [10:0] vc_next  = v_last ? 11'd0 : vc + 11'd1;
    wire [10:0] vc_req   = (BUG_REQ_EARLY != 0) ? (vc_next + 11'd1) : vc_next;
    wire        req_act  = (vc_req >= 11'd4) && (vc_req <= 11'd363);
    wire        next_act = (vc_next >= 11'd4) && (vc_next <= 11'd363);
    wire [10:0] vb_line  = (BUG_VBLANK != 0) ? 11'd366 : 11'd367;

    always @(posedge clk_vid) begin
        if (hc == 11'd0) begin
            if (req_act) begin
                fill_line_req <= vc_req[9:0] - 10'd4;
                fill_req_tgl  <= ~fill_req_tgl;
            end
            if (vc == vb_line) vblank_tgl <= ~vblank_tgl;
        end
    end

    // ---- painted (clk_sys level -> three-flop synchroniser on clk_vid) -------
    reg painted = 1'b0;
    always @(posedge clk_sys) if (cmd_push) painted <= 1'b1;

    reg [2:0] paint_sync = 3'b000;
    always @(posedge clk_vid) paint_sync <= {paint_sync[1:0], painted};
    wire paint_vid = paint_sync[2];

    // ---- line buffer: 2 x 1,024 words (one M10K array pair), clk_sdram write, registered clk_vid read
    (* ramstyle = "M10K" *) reg [15:0] linebuf [0:2047];

    always @(posedge clk_sdram) if (lb_we) linebuf[lb_waddr] <= lb_wdata;

    wire [9:0]  px_off  = hc[9:0] - 10'd8;
    wire        half    = (BUG_PARITY != 0) ? ~vc[0] : vc[0];
    wire [10:0] rd_addr = {half, px_off};
    reg  [15:0] rd_word;
    always @(posedge clk_vid) rd_word <= linebuf[rd_addr];

    // ---- stage 1: flags of the position that the read word belongs to ---------
    wire [10:0] x0    = (BUG_ACT_X != 0) ? 11'd9 : 11'd8;
    wire [10:0] x1    = x0 + (wide ? ((BUG_ACT_W != 0) ? 11'd638 : 11'd639) : ((BUG_NARROW_W != 0) ? 11'd400 : 11'd399));
    wire        act_h = (hc >= x0) && (hc <= x1);
    wire        act_v = (vc >= 11'd4) && (vc <= 11'd363);
    wire        hs_w  = (BUG_HS != 0) ? ((hc >= 11'd669) && (hc <= 11'd708))
                                      : ((hc >= 11'd668) && (hc <= 11'd707));
    wire        vs_w  = (vc >= 11'd367) && (vc <= 11'd370);

    reg s1_de = 1'b0, s1_hs = 1'b0, s1_vs = 1'b0;
    always @(posedge clk_vid) begin
        s1_de <= act_h && act_v;
        s1_hs <= hs_w;
        s1_vs <= vs_w;
    end

    // ---- stage 2: the video outputs -------------------------------------------
    wire        show  = s1_de && ((BUG_NO_PAINT != 0) ? 1'b1 : paint_vid);
    wire [23:0] rgb_x = {rd_word[15:11], 3'b000, rd_word[10:5], 2'b00, rd_word[4:0], 3'b000};
    wire [23:0] rgb_n = show ? rgb_x : 24'd0;

    always @(posedge clk_vid) begin
        video_rgb <= (video_de && !s1_de) ? eol_word : rgb_n;                  // the word right after DE falls is APF's end-of-line word
        video_de  <= s1_de;
        video_hs  <= s1_hs;
        video_vs  <= s1_vs;
    end

    // ---- late-line counter ----------------------------------------------------
    wire [9:0] done_line_vid;
    tau_cdc_gray_bus #(.W(10), .STAGES(3)) u_done_line (
        .clk_src(clk_sdram), .d_src(fill_done_line),
        .clk_dst(clk_vid),   .q_dst(done_line_vid)
    );

    reg [2:0] seen_sync = 3'b000;
    always @(posedge clk_vid) seen_sync <= {seen_sync[1:0], fill_seen};

    wire [9:0]  n_line = vc[9:0] - 10'd4;
    wire        chk    = (hc == 11'd8) && (vc >= 11'd4) && (vc <= 11'd363) && seen_sync[2];
    wire        ok_now = (done_line_vid == n_line);
    wire        ok_nxt = next_act && (done_line_vid == n_line + 10'd1);

    reg late_pulse = 1'b0;
    always @(posedge clk_vid) late_pulse <= chk && !(ok_now || ok_nxt);

    tau_cdc_gray_ctr #(.WIDTH(16)) u_late_cnt (
        .clk_src(clk_vid), .rst_src(reset), .inc(late_pulse),
        .clk_dst(clk_sys), .rst_dst(reset), .count_dst(underflow_cnt)
    );

endmodule

`default_nettype wire
