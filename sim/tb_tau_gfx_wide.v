// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// ============================================================================
// tb_tau_gfx_wide.v -- docked test B (DOCKED_16_9_SPEC.md section 10): the real draw engine behind the one 24 MHz raster. dut_a (WIDE_RASTER, WIDE_TEST) and dut_b (today's
// 12 MHz raster) get the same random drawing. Handheld: every pixel of a frame of dut_a equals dut_b's. Docked: 360 lines of 640 test-picture pixels (border on all four
// sides, the white bar). Undocked again: dut_b's picture again. No late line in dut_a throughout. MUT 1: dut_a fills 399 words (the last column stale): must FAIL.
//   make test-rtl-gfx-wide
// ============================================================================
`timescale 1ns/1ps
`default_nettype none

module wd_sdram_stub (
    input  wire        clk,
    input  wire [24:0] p0_addr, input wire [15:0] p0_data, input wire [10:0] p0_wr_len,
    input  wire        p0_wr_stream, p0_wr_req, p0_rd_req, p0_end_burst_req,
    output reg  [15:0] p0_q = 0, output reg p0_available = 0, p0_ready = 0, p0_data_available = 0,
    output reg  [10:0] wsrc_addr = 0, input wire [15:0] wsrc_q
);
    reg [15:0] mem [0:(1<<20)-1];
    integer k; initial for (k = 0; k < (1<<20); k = k + 1) mem[k] = (k * 16'h9E37 + (k >> 7)) ^ 16'h5A5A;
    localparam IDLE = 0, STREAM = 1, CONST = 2, DONE = 3, READ = 4;
    integer st = IDLE, beats = 0;
    reg [24:0] a; reg [10:0] len; reg [15:0] cdata;
    always @(posedge clk) begin
        p0_ready <= 1'b0; p0_data_available <= 1'b0;
        case (st)
            IDLE: begin
                p0_available <= 1'b1;
                if (p0_rd_req) begin p0_available <= 1'b0; a <= p0_addr; st <= READ; end
                else if (p0_wr_req) begin p0_available <= 1'b0; a <= p0_addr; len <= p0_wr_len; cdata <= p0_data; wsrc_addr <= 0; beats = 0; st <= p0_wr_stream ? STREAM : CONST; end
            end
            STREAM: begin wsrc_addr <= wsrc_addr + 1; if (wsrc_addr > 0) begin mem[(a + beats) & 25'hFFFFF] <= wsrc_q; beats = beats + 1; end if (beats == len) st <= DONE; end
            READ: begin p0_data_available <= 1'b1; p0_q <= mem[a & 25'hFFFFF]; a <= a + 25'd1; if (p0_end_burst_req) st <= IDLE; end
            CONST: begin for (beats = 0; beats < len; beats = beats + 1) mem[(a + beats) & 25'hFFFFF] <= cdata; st <= DONE; end
            DONE: begin p0_ready <= 1'b1; st <= IDLE; end
        endcase
    end
endmodule

module tb_tau_gfx_wide;
    parameter MUT = 0;
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0, clk_v24 = 0, reset = 1, docked = 0;
    always #5    clk_sdram = ~clk_sdram;
    always #10   clk_sys   = ~clk_sys;
    always #41.7 clk_vid   = ~clk_vid;
    always #20.8 clk_v24   = ~clk_v24;
    reg cmd_push = 0; reg [3:0] cmd_op = 0; reg [18:0] cmd_addr = 0; reg [8:0] cmd_w = 0, cmd_h = 0;
    reg [15:0] cmd_fg = 0, cmd_bg = 0; reg [6:0] cmd_glyph = 0; reg [1:0] cmd_sx = 0, cmd_sy = 0;
    wire a_wide; wire a_full, b_full, a_idle, b_idle;
    wire [24:0] a_addr, b_addr; wire [15:0] a_data, b_data; wire [10:0] a_len, b_len; wire a_str, b_str, a_wr, b_wr, a_rd, b_rd, a_eb, b_eb;
    wire [15:0] a_q, b_q; wire a_av, b_av, a_rdy, b_rdy, a_da, b_da; wire [10:0] a_wa, b_wa; wire [15:0] a_wq, b_wq;
    wire [23:0] a_rgb, b_rgb; wire a_de, b_de, a_hs, b_hs, a_vs, b_vs; wire [15:0] a_uf, b_uf;

    tau_gfx #(.BLIT_BLEND_ENABLE(0), .FILL_WORDS(MUT == 1 ? 399 : 400), .WIDE_RASTER(1), .WIDE_TEST(1)) dut_a (
        .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_v24), .wide_req(docked), .wide_act(a_wide),
        .cmd_push(cmd_push), .cmd_op(cmd_op), .cmd_addr(cmd_addr), .cmd_w(cmd_w), .cmd_h(cmd_h), .cmd_fg(cmd_fg), .cmd_bg(cmd_bg),
        .cmd_glyph(cmd_glyph), .cmd_sx(cmd_sx), .cmd_sy(cmd_sy), .cmd_glyph_hi(2'd0), .font_we(1'b0), .font_waddr(13'd0), .font_wdata(32'd0),
        .cmd_full(a_full), .text_light(1'b0),
        .blt_src_base(25'd0), .blt_src_stride(10'd512), .blt_dst_base(25'd0), .blt_dst_stride(10'd512), .blt_key_en(1'b0), .blt_key(16'd0),
        .blt_blend_en(1'b0), .blt_blend_mode(3'd0), .blt_blend_alpha(8'd0), .rc_cut_lut(80'd0), .blt_reindex(8'd0), .clut_wr(1'b0), .clut_waddr(8'd0), .clut_wdata(16'd0),
        .dbuf_cpu_buf(1'b0), .dbuf_flip_req_tgl(1'b0), .dbuf_disp_buf(), .dbuf_flip_pending(),
        .sdram_init_complete(1'b1), .p0_addr(a_addr), .p0_data(a_data), .p0_byte_en(), .p0_wr_len(a_len), .p0_wr_stream(a_str), .p0_q(a_q),
        .p0_wr_req(a_wr), .p0_rd_req(a_rd), .p0_end_burst_req(a_eb), .p0_available(a_av), .p0_ready(a_rdy), .p0_data_available(a_da), .wsrc_addr(a_wa), .wsrc_q(a_wq),
        .video_rgb(a_rgb), .video_de(a_de), .video_hs(a_hs), .video_vs(a_vs), .scan_vc(),
        .gfx_idle(a_idle), .gfx_fence(), .gfx_free(), .gfx_ovf(), .gfx_underflow(a_uf));
    tau_gfx #(.BLIT_BLEND_ENABLE(0), .FILL_WORDS(400)) dut_b (
        .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid),
        .cmd_push(cmd_push), .cmd_op(cmd_op), .cmd_addr(cmd_addr), .cmd_w(cmd_w), .cmd_h(cmd_h), .cmd_fg(cmd_fg), .cmd_bg(cmd_bg),
        .cmd_glyph(cmd_glyph), .cmd_sx(cmd_sx), .cmd_sy(cmd_sy), .cmd_glyph_hi(2'd0), .font_we(1'b0), .font_waddr(13'd0), .font_wdata(32'd0),
        .cmd_full(b_full), .text_light(1'b0),
        .blt_src_base(25'd0), .blt_src_stride(10'd512), .blt_dst_base(25'd0), .blt_dst_stride(10'd512), .blt_key_en(1'b0), .blt_key(16'd0),
        .blt_blend_en(1'b0), .blt_blend_mode(3'd0), .blt_blend_alpha(8'd0), .rc_cut_lut(80'd0), .blt_reindex(8'd0), .clut_wr(1'b0), .clut_waddr(8'd0), .clut_wdata(16'd0),
        .dbuf_cpu_buf(1'b0), .dbuf_flip_req_tgl(1'b0), .dbuf_disp_buf(), .dbuf_flip_pending(),
        .sdram_init_complete(1'b1), .p0_addr(b_addr), .p0_data(b_data), .p0_byte_en(), .p0_wr_len(b_len), .p0_wr_stream(b_str), .p0_q(b_q),
        .p0_wr_req(b_wr), .p0_rd_req(b_rd), .p0_end_burst_req(b_eb), .p0_available(b_av), .p0_ready(b_rdy), .p0_data_available(b_da), .wsrc_addr(b_wa), .wsrc_q(b_wq),
        .video_rgb(b_rgb), .video_de(b_de), .video_hs(b_hs), .video_vs(b_vs), .scan_vc(),
        .gfx_idle(b_idle), .gfx_fence(), .gfx_free(), .gfx_ovf(), .gfx_underflow(b_uf));
    wd_sdram_stub mem_a (.clk(clk_sdram), .p0_addr(a_addr), .p0_data(a_data), .p0_wr_len(a_len), .p0_wr_stream(a_str), .p0_wr_req(a_wr), .p0_rd_req(a_rd),
        .p0_end_burst_req(a_eb), .p0_q(a_q), .p0_available(a_av), .p0_ready(a_rdy), .p0_data_available(a_da), .wsrc_addr(a_wa), .wsrc_q(a_wq));
    wd_sdram_stub mem_b (.clk(clk_sdram), .p0_addr(b_addr), .p0_data(b_data), .p0_wr_len(b_len), .p0_wr_stream(b_str), .p0_wr_req(b_wr), .p0_rd_req(b_rd),
        .p0_end_burst_req(b_eb), .p0_q(b_q), .p0_available(b_av), .p0_ready(b_rdy), .p0_data_available(b_da), .wsrc_addr(b_wa), .wsrc_q(b_wq));

    integer seed = 32'h51c0ffee;
    function integer rnd(input integer n); rnd = $unsigned($random(seed)) % n; endfunction
    task push(input [3:0] op, input [18:0] a, input [8:0] w, input [8:0] h, input [15:0] fg);
        begin
            @(posedge clk_sys); while (a_full || b_full) @(posedge clk_sys);
            cmd_op <= op; cmd_addr <= a; cmd_w <= w; cmd_h <= h; cmd_fg <= fg; cmd_bg <= rnd(65536); cmd_glyph <= 7'h21 + rnd(90); cmd_sx <= 0; cmd_sy <= 0; cmd_push <= 1'b1;
            @(posedge clk_sys); cmd_push <= 1'b0;
        end
    endtask

    // the last whole frame of each output
    reg [23:0] fa [0:360*640-1]; reg [23:0] fb [0:360*400-1];
    integer ra = 0, ca = 0, wa = 0, na = 0, rows_a = 0, rb = 0, cb = 0, nb = 0; reg pda = 0, pva = 0, pdb = 0, pvb = 0;
    always @(negedge clk_v24) begin
        if (a_vs && !pva) begin rows_a = ra; ra = 0; na = na + 1; end
        if (a_de) begin if (ra < 360 && ca < 640) fa[ra * 640 + ca] = a_rgb; ca = ca + 1; end
        else if (pda) begin wa = ca; ca = 0; ra = ra + 1; end
        pda = a_de; pva = a_vs;
    end
    always @(negedge clk_vid) begin
        if (b_vs && !pvb) begin rb = 0; nb = nb + 1; end
        if (b_de) begin if (rb < 360 && cb < 400) fb[rb * 400 + cb] = b_rgb; cb = cb + 1; end
        else if (pdb) begin cb = 0; rb = rb + 1; end
        pdb = b_de; pvb = b_vs;
    end
    integer errors = 0, i, x, y, d, m0;
    task chk(input ok, input [8*60-1:0] m); if (!ok) begin errors = errors + 1; $display("FAIL: %0s", m); end endtask
    task frames(input integer n); begin m0 = na; wait (na >= m0 + n); @(posedge clk_v24); end endtask
    task same; begin
        d = 0; for (y = 0; y < 360; y = y + 1) for (x = 0; x < 400; x = x + 1) if (fa[y * 640 + x] !== fb[y * 400 + x]) d = d + 1;
        chk(wa == 400 && rows_a == 360, "the handheld picture is 400 x 360"); chk(d == 0, "the handheld picture equals today's"); if (d) $display("  %0d pixels differ", d);
    end endtask
    initial begin
        repeat (6) @(posedge clk_sys); reset = 0; repeat (6) @(posedge clk_sys);
        for (i = 0; i < 360; i = i + 1) push(4'd1, i * 512, 9'd400, 9'd1, rnd(65536));
        for (i = 0; i < 120; i = i + 1) push(4'd1, rnd(350) * 512 + rnd(380), 1 + rnd(20), 1 + rnd(8), rnd(65536));
        for (i = 0; i < 60; i = i + 1) push(4'd2, rnd(344) * 512 + rnd(380), 9'd0, 9'd0, rnd(65536));
        begin : drain integer n; n = 0; repeat (4) @(posedge clk_sys); while (!(a_idle && b_idle) && n < 400000) begin @(posedge clk_sys); n = n + 1; end end
        frames(3); same;
        docked = 1; frames(4);
        chk(a_wide && wa == 640 && rows_a == 360, "the docked picture is 640 x 360");
        d = 0;
        for (x = 0; x < 640; x = x + 1) if (fa[x] === 24'd0 || fa[359 * 640 + x] === 24'd0) d = d + 1;
        for (y = 0; y < 360; y = y + 1) if (fa[y * 640] === 24'd0 || fa[y * 640 + 639] === 24'd0) d = d + 1;
        chk(d == 0, "the test picture's border is on all four sides"); chk(fa[30 * 640 + 20] === 24'hF8FCF8, "the white bar"); chk(fa[30 * 640 + 620] === 24'd0, "black right of the bars");
        docked = 0; frames(4); same;
        chk(a_uf == 16'd0, "no late line"); if (a_uf) $display("  %0d late lines", a_uf);
        if (errors == 0) $display("PASSED: tb_tau_gfx_wide (handheld equal to today's picture, docked test picture, and back)"); else $display("FAILED: %0d errors", errors);
        $finish;
    end
endmodule
