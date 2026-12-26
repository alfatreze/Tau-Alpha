// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// ============================================================================
// tb_tau_gfx_draw640.v -- the 1,024-word draw engine (WIDE_DRAW, DOCKED_16_9_SPEC.md section 12) against today's 512-word one.
// Both get the same random commands of every opcode (RUN, RECT, CHAR, COPY, BLIT, BAR, SBLIT, CBLIT, RRECT; blend, colour key, both picture buffers, picture and stash rows).
// The wide engine's are moved right by OX columns. Then EVERY word of both memories is compared: row r, column c of today's engine equals row r, column c + OX of the wide one, and no
// other word of the wide memory changed. Run with OX = 0 and OX = 500 (columns up to 1,011: nothing may depend on column bit 9, and nothing may wrap into the next row).
// SCAN = 1 instead checks the picture: narrow, wide and narrow frames, each buffer, every pixel equals its word in memory, no late line.
//   make test-rtl-gfx-draw640
// ============================================================================
`timescale 1ns/1ps
`default_nettype none
module d6_sdram_stub #(parameter WIDE = 0) (
    input  wire        clk,
    input  wire [24:0] p0_addr, input wire [15:0] p0_data, input wire [10:0] p0_wr_len,
    input  wire        p0_wr_stream, p0_wr_req, p0_rd_req, p0_end_burst_req,
    output reg  [15:0] p0_q = 0, output reg p0_available = 0, p0_ready = 0, p0_data_available = 0,
    output reg  [10:0] wsrc_addr = 0, input wire [15:0] wsrc_q
);
    reg [15:0] mem [0:(1<<21)-1];
    reg err = 0;                                               // an access outside the memory, or a write the real port would refuse
    localparam IDLE = 0, STREAM = 1, CONST = 2, DONE = 3, READ = 4;
    integer st = IDLE, beats = 0;
    reg [24:0] a; reg [10:0] len; reg [15:0] cdata;
    always @(posedge clk) begin
        p0_ready <= 1'b0; p0_data_available <= 1'b0;
        case (st)
            IDLE: begin
                p0_available <= 1'b1;
                if ((p0_rd_req || p0_wr_req) && (p0_addr >> 21) != 0) err = 1;
                if (p0_wr_req && (p0_wr_len == 0 || p0_wr_len > 512)) err = 1;
                if (p0_rd_req) begin p0_available <= 1'b0; a <= p0_addr; st <= READ; end
                else if (p0_wr_req) begin p0_available <= 1'b0; a <= p0_addr; len <= p0_wr_len; cdata <= p0_data; wsrc_addr <= 0; beats = 0; st <= p0_wr_stream ? STREAM : CONST; end
            end
            STREAM: begin wsrc_addr <= wsrc_addr + 1; if (wsrc_addr > 0) begin mem[(a + beats) & 21'h1FFFFF] <= wsrc_q; beats = beats + 1; end if (beats == len) st <= DONE; end
            READ: begin p0_data_available <= 1'b1; p0_q <= mem[a & 21'h1FFFFF]; a <= a + 25'd1; if (p0_end_burst_req) st <= IDLE; end
            CONST: begin for (beats = 0; beats < len; beats = beats + 1) mem[(a + beats) & 21'h1FFFFF] <= cdata; st <= DONE; end
            DONE: begin p0_ready <= 1'b1; st <= IDLE; end
        endcase
    end
endmodule

module tb_tau_gfx_draw640;
    parameter OX = 0, SEED = 1, NCMD = 1500, SCAN = 0, BUG_WIDE_FILL = 0;
    localparam [24:0] BUF1 = 25'd1048576;
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0, clk_v24 = 0, reset = 1;
    always #5    clk_sdram = ~clk_sdram;
    always #7.5  clk_sys   = ~clk_sys;
    always #41.7 clk_vid   = ~clk_vid;
    always #20.8 clk_v24   = ~clk_v24;
    reg push = 0; reg [3:0] op = 0; reg [18:0] n_addr = 0; reg [19:0] w_addr = 0; reg [8:0] w = 0, h = 0; reg [15:0] n_fg = 0, n_bg = 0, w_fg = 0, w_bg = 0;
    reg [6:0] gl = 0; reg [1:0] glh = 0, sx = 0, sy = 0; reg [24:0] sb = 0, db = 0; reg key_en = 0, bl_en = 0, cpu_buf = 0, flip = 0, wide = 0; reg [15:0] key = 16'h1234; reg [2:0] bl_m = 0; reg [7:0] bl_a = 0;
    reg [7:0] reidx = 0; reg clut_wr = 0; reg [7:0] clut_a = 0; reg [15:0] clut_d = 0; reg [79:0] rc = 0;
    wire nf, wf, ni, wi, wide_act, disp, wpend; wire [15:0] n_uf, w_uf; wire [23:0] rgb; wire de, hs, vs;
    wire [24:0] na, wa; wire [15:0] nd, wd, nq, wq, nsq, wsq; wire [10:0] nl, wl, nsa, wsa; wire ns, ws, nw, ww, nr, wr, ne, we_, nav, wav, nrd, wrd, nda, wda;
`define COMMON .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .cmd_push(push), .cmd_op(op), .cmd_w(w), .cmd_h(h), .cmd_glyph(gl), .cmd_glyph_hi(glh), .cmd_sx(sx), .cmd_sy(sy), \
        .font_we(1'b0), .font_waddr(13'd0), .font_wdata(32'd0), .text_light(1'b0), .blt_src_base(sb), .blt_dst_base(db), .blt_key_en(key_en), .blt_key(key), .blt_blend_en(bl_en), .blt_blend_mode(bl_m), \
        .blt_blend_alpha(bl_a), .rc_cut_lut(rc), .blt_reindex(reidx), .clut_wr(clut_wr), .clut_waddr(clut_a), .clut_wdata(clut_d), .dbuf_cpu_buf(cpu_buf), .sdram_init_complete(1'b1), .p0_byte_en(), \
        .scan_vc(), .gfx_fence(), .gfx_free(), .gfx_ovf(), .p0_is_fill(), .p0_rd_len()
    tau_gfx #(.BLIT_BLEND_ENABLE(1), .DBUF_ENABLE(1)) nar (`COMMON, .clk_vid(clk_vid), .cmd_addr({1'b0, n_addr}), .cmd_fg(n_fg), .cmd_bg(n_bg), .cmd_full(nf), .blt_src_stride(11'd512), .blt_dst_stride(11'd512),
        .dbuf_flip_req_tgl(1'b0), .dbuf_disp_buf(), .dbuf_flip_pending(), .p0_addr(na), .p0_data(nd), .p0_wr_len(nl), .p0_wr_stream(ns), .p0_q(nq), .p0_wr_req(nw), .p0_rd_req(nr), .p0_end_burst_req(ne),
        .p0_available(nav), .p0_ready(nrd), .p0_data_available(nda), .wsrc_addr(nsa), .wsrc_q(nsq), .video_rgb(), .video_de(), .video_hs(), .video_vs(), .wide_req(1'b0), .wide_act(), .gfx_idle(ni), .gfx_underflow(n_uf));
    tau_gfx #(.BLIT_BLEND_ENABLE(1), .DBUF_ENABLE(1), .WIDE_RASTER(1), .WIDE_DRAW(1), .BUG_WIDE_FILL(BUG_WIDE_FILL)) wid (`COMMON, .clk_vid(clk_v24), .cmd_addr(w_addr), .cmd_fg(w_fg), .cmd_bg(w_bg), .cmd_full(wf),
        .blt_src_stride(11'd1024), .blt_dst_stride(11'd1024), .dbuf_flip_req_tgl(flip), .dbuf_disp_buf(disp), .dbuf_flip_pending(wpend), .p0_addr(wa), .p0_data(wd), .p0_wr_len(wl), .p0_wr_stream(ws), .p0_q(wq),
        .p0_wr_req(ww), .p0_rd_req(wr), .p0_end_burst_req(we_), .p0_available(wav), .p0_ready(wrd), .p0_data_available(wda), .wsrc_addr(wsa), .wsrc_q(wsq), .video_rgb(rgb), .video_de(de), .video_hs(hs), .video_vs(vs),
        .wide_req(wide), .wide_act(wide_act), .gfx_idle(wi), .gfx_underflow(w_uf));
    d6_sdram_stub mn (.clk(clk_sdram), .p0_addr(na), .p0_data(nd), .p0_wr_len(nl), .p0_wr_stream(ns), .p0_wr_req(nw), .p0_rd_req(nr), .p0_end_burst_req(ne), .p0_q(nq), .p0_available(nav), .p0_ready(nrd), .p0_data_available(nda), .wsrc_addr(nsa), .wsrc_q(nsq));
    d6_sdram_stub mw (.clk(clk_sdram), .p0_addr(wa), .p0_data(wd), .p0_wr_len(wl), .p0_wr_stream(ws), .p0_wr_req(ww), .p0_rd_req(wr), .p0_end_burst_req(we_), .p0_q(wq), .p0_available(wav), .p0_ready(wrd), .p0_data_available(wda), .wsrc_addr(wsa), .wsrc_q(wsq));

    integer seed, errors = 0, i, r, c, b, d, k, m, tmo;
    integer nop [0:15];
    function integer rnd(input integer n); rnd = $unsigned($random(seed)) % n; endfunction
    function [15:0] fill(input integer row, input integer col, input integer buf1); fill = (row * 16'h9E37) ^ (col * 16'h6D2B) ^ (buf1 * 16'h7331) ^ 16'h5A5A; endfunction
    task chk(input ok, input [8*70-1:0] msg); if (!ok) begin errors = errors + 1; $display("FAIL: %0s", msg); end endtask
    task drain; begin
        repeat (6) @(posedge clk_sys); tmo = 0; while (!(ni && wi) && tmo < 400000) begin @(posedge clk_sys); tmo = tmo + 1; end
        chk(tmo < 400000, "the engine finishes"); repeat (4) @(posedge clk_sys);
    end endtask
    integer dr, dc, sr, sc, ww_, hh_, nxt; reg [18:0] src19; reg [19:0] src20;
    // one command: (dr, dc) destination, (sr, sc) source, in today's coordinates; the wide engine gets column + OX
    task cmd(input integer o); begin
        @(posedge clk_sys); while (nf || wf) @(posedge clk_sys);
        src19 = sr * 512 + sc; src20 = sr * 1024 + sc + OX;
        op <= o; n_addr <= dr * 512 + dc; w_addr <= dr * 1024 + dc + OX; w <= ww_; h <= hh_;
        if (o == 3 || o == 4 || o == 6 || o == 7) begin n_fg <= {13'd0, src19[18:16]}; n_bg <= src19[15:0]; w_fg <= {12'd0, src20[19:16]}; w_bg <= src20[15:0]; end
        push <= 1; @(posedge clk_sys); push <= 0; nop[o] = nop[o] + 1;
    end endtask
    task rcol; begin n_fg = $random(seed); n_bg = $random(seed); w_fg = n_fg; w_bg = n_bg; end endtask

    // ---- the picture (SCAN)
    integer rr = 0, cc = 0, badpx = 0, frames = 0, wid_seen = 0, rows_seen = 0; reg pde = 0, pvs = 0, arm = 0; reg [15:0] ex;
    always @(negedge clk_v24) if (SCAN != 0) begin
        if (vs && !pvs) begin rows_seen = rr; rr = 0; frames = frames + 1; end
        if (de) begin
            ex = mw.mem[(disp ? BUF1 : 25'd0) + rr * 1024 + cc];
            if (arm && rgb !== {ex[15:11], 3'd0, ex[10:5], 2'd0, ex[4:0], 3'd0}) badpx = badpx + 1;
            cc = cc + 1;
        end else if (pde) begin wid_seen = cc; cc = 0; rr = rr + 1; end
        pde = de; pvs = vs;
    end
    task frame(input integer n, input integer want); integer f; begin
        f = frames; wait (frames >= f + n); @(posedge clk_v24); badpx = 0; arm = 1; f = frames; wait (frames >= f + 1); @(posedge clk_v24); arm = 0;
        chk(badpx == 0, "every pixel is its word in memory"); chk(wid_seen == want && rows_seen == 360, "the picture has the width asked for, 360 lines"); chk(wide_act == (want == 640), "wide_act follows");
        if (badpx || wid_seen != want) $display("  %0d bad pixels, width %0d, want %0d", badpx, wid_seen, want);
    end endtask

    initial begin
        for (i = 0; i < 16; i = i + 1) nop[i] = 0;
        for (r = 0; r < 1024; r = r + 1) for (c = 0; c < 1024; c = c + 1) begin
            mw.mem[r * 1024 + c] = fill(r, c - OX, 0); mw.mem[BUF1 + r * 1024 + c] = fill(r, c - OX, 1);
            if (c < 512) begin mn.mem[r * 512 + c] = fill(r, c, 0); if (r < 512) mn.mem[BUF1 + r * 512 + c] = fill(r, c, 1); end
        end
        seed = 32'h51c0ffee + SEED * 7919;
        repeat (6) @(posedge clk_sys); reset = 0; repeat (6) @(posedge clk_sys);
        for (i = 0; i < 256; i = i + 1) begin @(posedge clk_sys); clut_a <= i; clut_d <= i * 16'h3D4F; clut_wr <= 1; end
        @(posedge clk_sys); clut_wr <= 0;
        for (i = 1; i <= 8; i = i + 1) rc[i*5 +: 5] = 9 - i;
        if (SCAN != 0) begin
            dr = 0; dc = 1; ww_ = 5; hh_ = 3; rcol; cmd(1); drain;       // painted: the raster shows nothing before the first command
            frame(1, 400);
            wide = 1; frame(3, 640);
            flip = ~flip; frame(2, 640); chk(disp === 1'b1, "the second buffer is shown");
            wide = 0; frame(3, 400);
            chk(w_uf == 0, "no late line");
        end else begin
            for (m = 0; m < NCMD; m = m + 1) begin
                if (m % 25 == 0) begin                                  // the sticky state changes only while the engines are idle, as the firmware does
                    drain; cpu_buf = rnd(2); bl_en = rnd(3) == 0; bl_m = rnd(5); bl_a = rnd(256); key_en = rnd(3) == 0; key = fill(rnd(360), rnd(400), 0); reidx = rnd(4) ? 0 : rnd(256);
                    sb = rnd(2) ? BUF1 : 25'd0; db = rnd(2) ? BUF1 : 25'd0; repeat (8) @(posedge clk_sys);
                end
                hh_ = 1 + rnd(24); ww_ = 1 + rnd(120); sr = rnd(330); sc = rnd(380 - ww_ + 1); dc = rnd(380 - ww_ + 1); dr = rnd(3) ? rnd(330) : 360 + rnd(120); sx = rnd(4); sy = rnd(4);
                gl = rnd(128); glh = 0; rcol;
                nxt = rnd(9);
                case (nxt)
                    0: begin ww_ = 1 + rnd(400); dc = rnd(512 - ww_); cmd(0); end
                    1: begin ww_ = 1 + rnd(400); dc = rnd(512 - ww_); cmd(1); end
                    2: begin gl = 7'h21 + rnd(90); dc = rnd(460); cmd(2); end
                    3: cmd(3);
                    4: cmd(4);
                    5: begin hh_ = 1 + rnd(150); dr = rnd(200); glh = rnd(2); cmd(5); end
                    6: begin ww_ = 1 + rnd(40); hh_ = 1 + rnd(20); dc = rnd(380); cmd(6); end
                    7: cmd(7);
                    8: begin ww_ = 20 + rnd(80); hh_ = 20 + rnd(30); gl = rnd(9); cmd(8); end
                endcase
            end
            // the last rows of the stash: offset bit 19 in both the destination and the source
            drain; sb = 0; db = 0; bl_en = 0; key_en = 0; reidx = 0; cpu_buf = 1; repeat (8) @(posedge clk_sys);
            dr = 1000; dc = 3; ww_ = 90; hh_ = 24; rcol; cmd(1); sr = 1003; sc = 7; dr = 700; ww_ = 60; hh_ = 20; cmd(4); sr = 1010; dr = 980; hh_ = 12; cmd(3);
            drain; d = 0;
            for (r = 0; r < 1024; r = r + 1) for (c = 0; c < 1024; c = c + 1) begin
                for (b = 0; b < 2; b = b + 1) if (b == 0 || r < 512) begin
                    ex = mw.mem[(b ? BUF1 : 25'd0) + r * 1024 + c];
                    if (c >= OX && c - OX < 512) begin if (ex !== mn.mem[(b ? BUF1 : 25'd0) + r * 512 + c - OX]) begin d = d + 1; if (d < 6) $display("  differ: buffer %0d row %0d column %0d", b, r, c); end end
                    else if (ex !== fill(r, c - OX, b)) begin d = d + 1; if (d < 6) $display("  written outside: buffer %0d row %0d column %0d", b, r, c); end
                end
            end
            chk(d == 0, "both memories hold the same picture"); if (d) $display("  %0d words differ", d);
            k = 0; for (r = 0; r < 1024; r = r + 1) for (c = 0; c < 512; c = c + 1) if (mn.mem[r * 512 + c] !== fill(r, c, 0)) k = k + 1;
            chk(k > 100000, "the commands really drew"); for (i = 0; i < 9; i = i + 1) chk(nop[i] > NCMD / 20, "every opcode ran");
        end
        chk(!mw.err && !mn.err, "no access outside the memory and no write longer than the port takes");
        if (errors == 0) $display("PASSED: tb_tau_gfx_draw640 OX=%0d SEED=%0d SCAN=%0d", OX, SEED, SCAN); else $display("FAILED: %0d errors", errors);
        $finish;
    end
endmodule
`default_nettype wire
