// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_mp3_fb.v -- self-checking bench for the tau_gfx draw engine (tau_talos + tau_scanout + font ROM).
//
// Method: a behavioural SDRAM stub holds the real memory ("mem"); the bench keeps a second array ("exp")
// that is the expected content, updated only by the independent models written below (they use the font
// ROM words, the stated scale ratios and the stated colour maths, never the engine's own signals). After
// every command the engine is waited idle (bounded) and the WHOLE memory is compared with the expectation,
// so a stray write, a missing write or a wrong value all show up.
//
// Mutation hooks of the engine are exposed as parameters of this module with the same names:
//   iverilog -g2012 -Ptb_mp3_fb.BUG_IGNORE_KEY=1 ...
`timescale 1ns/1ps
`default_nettype none

module tb_mp3_fb;
    parameter BUG_IGNORE_BLIT_STRIDE = 0;
    parameter BUG_IGNORE_KEY         = 0;
    parameter BUG_SBLIT_NO_SCALE     = 0;
    parameter BUG_BLEND_ALWAYS_SRC   = 0;
    parameter BUG_IGNORE_RC_CUT      = 0;
    parameter BUG_IGNORE_BAR_HI      = 0;
    parameter BUG_IGNORE_TEXT_LIGHT  = 0;   // extra hook, covered by the light-weight text test

    // ------------------------------------------------------------------ clocks / reset
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0, reset = 1;
    always #5      clk_sdram = ~clk_sdram;   // 100 MHz
    always #8.333  clk_sys   = ~clk_sys;     // ~60 MHz
    always #41.667 clk_vid   = ~clk_vid;     // 12 MHz

    // ------------------------------------------------------------------ DUT wiring
    reg         cmd_push = 0;
    reg  [3:0]  cmd_op = 0;
    reg  [18:0] cmd_addr = 0;
    reg  [8:0]  cmd_w = 0, cmd_h = 0;
    reg  [15:0] cmd_fg = 0, cmd_bg = 0;
    reg  [6:0]  cmd_glyph = 0;
    reg  [1:0]  cmd_sx = 0, cmd_sy = 0, cmd_glyph_hi = 0;
    reg  [24:0] blt_src_base = 0, blt_dst_base = 0;
    reg  [9:0]  blt_src_stride = 512, blt_dst_stride = 512;
    reg         blt_key_en = 0;
    reg  [15:0] blt_key = 0;
    reg         blt_blend_en = 0;
    reg  [2:0]  blt_blend_mode = 0;
    reg  [7:0]  blt_blend_alpha = 0;
    reg  [79:0] rc_lut = 0;
    reg         text_light = 0;
    reg         font_we = 0;
    reg  [12:0] font_waddr = 0;
    reg  [31:0] font_wdata = 0;
    wire        cmd_full, gfx_idle;

    wire [24:0] p0_addr;
    wire [15:0] p0_data;
    wire [10:0] p0_wr_len;
    wire        p0_wr_stream, p0_wr_req, p0_rd_req, p0_end_burst_req;
    reg  [15:0] p0_q = 0;
    reg         p0_available = 0, p0_ready = 0, p0_data_available = 0;
    reg  [10:0] wsrc_addr = 0;
    wire [15:0] wsrc_q;

    tau_gfx #(
        .BUG_IGNORE_BLIT_STRIDE(BUG_IGNORE_BLIT_STRIDE), .BUG_IGNORE_KEY(BUG_IGNORE_KEY),
        .BUG_SBLIT_NO_SCALE(BUG_SBLIT_NO_SCALE), .BLIT_BLEND_ENABLE(1),
        .BUG_BLEND_ALWAYS_SRC(BUG_BLEND_ALWAYS_SRC), .BUG_IGNORE_RC_CUT(BUG_IGNORE_RC_CUT),
        .BUG_IGNORE_BAR_HI(BUG_IGNORE_BAR_HI), .BUG_IGNORE_TEXT_LIGHT(BUG_IGNORE_TEXT_LIGHT),
        .FONT_RAM_ENABLE(1)
    ) dut (
        .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid),
        .cmd_push(cmd_push), .cmd_op(cmd_op), .cmd_addr(cmd_addr), .cmd_w(cmd_w), .cmd_h(cmd_h),
        .cmd_fg(cmd_fg), .cmd_bg(cmd_bg), .cmd_glyph(cmd_glyph), .cmd_sx(cmd_sx), .cmd_sy(cmd_sy),
        .cmd_glyph_hi(cmd_glyph_hi),
        .font_we(font_we), .font_waddr(font_waddr), .font_wdata(font_wdata),
        .cmd_full(cmd_full), .text_light(text_light),
        .blt_src_base(blt_src_base), .blt_src_stride(blt_src_stride),
        .blt_dst_base(blt_dst_base), .blt_dst_stride(blt_dst_stride),
        .blt_key_en(blt_key_en), .blt_key(blt_key),
        .blt_blend_en(blt_blend_en), .blt_blend_mode(blt_blend_mode), .blt_blend_alpha(blt_blend_alpha),
        .rc_cut_lut(rc_lut), .blt_reindex(8'd0),
        .clut_wr(1'b0), .clut_waddr(8'd0), .clut_wdata(16'd0),
        .dbuf_cpu_buf(1'b0), .dbuf_flip_req_tgl(1'b0), .dbuf_disp_buf(), .dbuf_flip_pending(),
        .sdram_init_complete(1'b1),
        .p0_addr(p0_addr), .p0_data(p0_data), .p0_byte_en(), .p0_wr_len(p0_wr_len),
        .p0_wr_stream(p0_wr_stream), .p0_q(p0_q), .p0_wr_req(p0_wr_req), .p0_rd_req(p0_rd_req),
        .p0_end_burst_req(p0_end_burst_req), .p0_available(p0_available), .p0_ready(p0_ready),
        .p0_data_available(p0_data_available),
        .wsrc_addr(wsrc_addr), .wsrc_q(wsrc_q), .p0_is_fill(), .p0_rd_len(),
        .video_rgb(), .video_de(), .video_hs(), .video_vs(), .scan_vc(),
        .gfx_idle(gfx_idle), .gfx_fence(), .gfx_free(), .gfx_ovf(), .gfx_underflow()
    );

    // ------------------------------------------------------------------ memories
    localparam MEMN = 1 << 20;
    reg [15:0] mem [0:MEMN-1];   // what the engine really wrote
    reg [15:0] exp [0:MEMN-1];   // what the bench models say it must hold

    function [15:0] pat(input integer a);
        reg [31:0] x;
        begin x = a * 32'h9E3779B1; pat = x[31:16] ^ x[15:0] ^ 16'h5A3C; end
    endfunction

    // ------------------------------------------------------------------ SDRAM stub
    localparam M_IDLE = 0, M_STREAM = 1, M_CONST = 2, M_DONE = 3, M_READ = 4;
    integer     mst = M_IDLE;
    integer     nb;
    reg [24:0]  ma;
    reg [10:0]  mlen;
    reg [15:0]  mconst;
    integer     k;
    always @(posedge clk_sdram) begin
        p0_ready          <= 1'b0;
        p0_data_available <= 1'b0;
        case (mst)
            M_IDLE: begin
                p0_available <= 1'b1;
                if (p0_rd_req) begin
                    p0_available <= 1'b0; ma <= p0_addr; mst <= M_READ;
                end else if (p0_wr_req) begin
                    p0_available <= 1'b0; ma <= p0_addr; mlen <= p0_wr_len; mconst <= p0_data;
                    wsrc_addr <= 11'd0; nb = 0;
                    mst <= p0_wr_stream ? M_STREAM : M_CONST;
                end
            end
            M_STREAM: begin
                // address runs one ahead; the block RAM answers one clock later
                wsrc_addr <= wsrc_addr + 11'd1;
                if (wsrc_addr != 11'd0) begin
                    mem[(ma + nb) & 32'hFFFFF] <= wsrc_q;
                    nb = nb + 1;
                end
                if (nb == mlen) mst <= M_DONE;
            end
            M_CONST: begin
                for (k = 0; k < mlen; k = k + 1) mem[(ma + k) & 32'hFFFFF] <= mconst;
                mst <= M_DONE;
            end
            M_DONE: begin p0_ready <= 1'b1; mst <= M_IDLE; end
            M_READ: begin
                p0_data_available <= 1'b1;
                p0_q <= mem[ma & 32'hFFFFF];
                ma   <= ma + 25'd1;
                if (p0_end_burst_req) mst <= M_IDLE;
            end
        endcase
    end

    // ------------------------------------------------------------------ bookkeeping
    integer failures = 0;
    integer checks   = 0;

    task fail(input [8*40-1:0] what);
        begin failures = failures + 1; $display("  FAIL: %0s", what); end
    endtask

    // expected-memory write; counts words whose value really changed
    integer changed = 0;
    task xw(input integer a, input [15:0] v);
        begin
            if (exp[a & 32'hFFFFF] !== v) changed = changed + 1;
            exp[a & 32'hFFFFF] = v;
        end
    endtask

    // a source/destination word poked behind the engine's back (both copies)
    task poke(input integer a, input [15:0] v);
        begin mem[a & 32'hFFFFF] = v; exp[a & 32'hFFFFF] = v; end
    endtask

    // ------------------------------------------------------------------ driving the engine
    task push_cmd(input [3:0] op, input [18:0] a, input [8:0] w, input [8:0] h,
                  input [15:0] fg, input [15:0] bg, input [6:0] g, input [1:0] ghi,
                  input [1:0] sx, input [1:0] sy);
        begin
            @(posedge clk_sys);
            cmd_op <= op; cmd_addr <= a; cmd_w <= w; cmd_h <= h; cmd_fg <= fg; cmd_bg <= bg;
            cmd_glyph <= g; cmd_glyph_hi <= ghi; cmd_sx <= sx; cmd_sy <= sy; cmd_push <= 1'b1;
            @(posedge clk_sys);
            cmd_push <= 1'b0;
        end
    endtask

    reg timed_out;
    task wait_idle;
        integer n;
        begin
            timed_out = 0;
            repeat (6) @(posedge clk_sys);
            n = 0;
            while (!gfx_idle && n < 400000) begin @(posedge clk_sys); n = n + 1; end
            if (!gfx_idle) begin timed_out = 1; fail("engine never went idle"); end
            repeat (40) @(posedge clk_sdram);
        end
    endtask

    // compare whole memories; report the first few differences
    task compare(input [8*24-1:0] name);
        integer i, bad;
        begin
            bad = 0;
            for (i = 0; i < MEMN; i = i + 1)
                if (mem[i] !== exp[i]) begin
                    bad = bad + 1;
                    if (bad <= 3) $display("    %0s: word %0d (y=%0d x=%0d) got %h want %h", name, i, i/512, i%512, mem[i], exp[i]);
                end
            checks = checks + 1;
            if (bad != 0) begin
                failures = failures + 1; $display("  FAIL: %0s: %0d words wrong", name, bad);
                for (i = 0; i < MEMN; i = i + 1) exp[i] = mem[i];   // resync so later tests report on their own
            end
            else if (changed == 0) begin failures = failures + 1; $display("  FAIL: %0s: model changed nothing (vacuous test)", name); end
            else $display("  ok  : %0s (%0d expected words changed)", name, changed);
            changed = 0;
        end
    endtask

    // ------------------------------------------------------------------ models
    // colour maths ---------------------------------------------------------------------------
    function [15:0] mixpx(input [15:0] f, input [15:0] b, input integer wt);   // wt/16 foreground
        integer r, g, bl;
        begin
            r  = (f[15:11] * wt + b[15:11] * (16 - wt)) / 16;
            g  = (f[10:5]  * wt + b[10:5]  * (16 - wt)) / 16;
            bl = (f[4:0]   * wt + b[4:0]   * (16 - wt)) / 16;
            mixpx = {r[4:0], g[5:0], bl[4:0]};
        end
    endfunction

    function integer wt_dark(input integer c);
        case (c)
            0: wt_dark = 0;   1: wt_dark = 4;   2: wt_dark = 6;   3: wt_dark = 7;
            4: wt_dark = 8;   5: wt_dark = 9;   6: wt_dark = 10;  7: wt_dark = 11;
            8: wt_dark = 12;  9: wt_dark = 13;  10: wt_dark = 13; 11: wt_dark = 14;
            12: wt_dark = 15; 13: wt_dark = 15; default: wt_dark = 16;
        endcase
    endfunction
    function integer wt_light(input integer c);
        case (c)
            0: wt_light = 0;  1: wt_light = 0;  2: wt_light = 1;  3: wt_light = 2;
            4: wt_light = 2;  5: wt_light = 3;  6: wt_light = 4;  7: wt_light = 4;
            8: wt_light = 5;  9: wt_light = 6;  10: wt_light = 7; 11: wt_light = 8;
            12: wt_light = 9; 13: wt_light = 11; 14: wt_light = 13; default: wt_light = 16;
        endcase
    endfunction

    function [15:0] alphapx(input [15:0] d, input [15:0] s, input integer a);   // a/256 source
        integer r, g, b;
        begin
            r = (s[15:11] * a + d[15:11] * (256 - a)) / 256;
            g = (s[10:5]  * a + d[10:5]  * (256 - a)) / 256;
            b = (s[4:0]   * a + d[4:0]   * (256 - a)) / 256;
            alphapx = {r[4:0], g[5:0], b[4:0]};
        end
    endfunction

    // scale selectors: 0=1x 1=1.5x 2=2x 3=3x. Output pixel o samples source floor(o*num/den).
    function integer sc_num(input integer s); sc_num = (s == 1) ? 2 : 1; endfunction
    function integer sc_den(input integer s); sc_den = (s == 0) ? 1 : (s == 1) ? 3 : (s == 2) ? 2 : 3; endfunction
    function integer cell_ext(input integer s); cell_ext = (s == 0) ? 16 : (s == 1) ? 24 : (s == 2) ? 32 : 48; endfunction
    function integer blit_ext(input integer n, input integer s);
        integer v;
        begin
            v = (s == 0) ? n : (s == 1) ? (n * 3) / 2 : (s == 2) ? n * 2 : n * 3;
            blit_ext = (v > 127) ? 127 : v;
        end
    endfunction

    // font ROM: our own instance, read out once into fw[]
    reg  [11:0] from_addr = 0;
    wire [31:0] from_q;
    font_rom u_from (.clk(clk_sdram), .addr(from_addr), .q(from_q));
    reg [31:0] fw [0:3039];

    function [3:0] cov_at(input integer g, input integer row, input integer col);
        reg [31:0] w;
        begin
            w = fw[(g - 32) * 32 + row * 2 + (col / 8)];
            cov_at = w >> (4 * (col % 8));
        end
    endfunction

    // glyph cell model
    task m_char(input integer a, input [15:0] fg, input [15:0] bg, input integer g,
                input integer sx, input integer sy, input integer light);
        integer ox, oy, ex, ey, c, w;
        begin
            for (oy = 0; oy < cell_ext(sy); oy = oy + 1) begin
                ey = (oy * sc_num(sy)) / sc_den(sy);
                for (ox = 0; ox < cell_ext(sx); ox = ox + 1) begin
                    ex = (ox * sc_num(sx)) / sc_den(sx);
                    c  = cov_at(g, ey, ex);
                    w  = light ? wt_light(c) : wt_dark(c);
                    xw(a + oy * 512 + ox, mixpx(fg, bg, w));
                end
            end
        end
    endtask

    task m_rect(input integer a, input integer w, input integer h, input [15:0] v);
        integer x, y;
        begin for (y = 0; y < h; y = y + 1) for (x = 0; x < w; x = x + 1) xw(a + y * 512 + x, v); end
    endtask

    // plain / keyed / blended rectangle blit
    task m_blit(input integer dst, input integer dstride, input integer src, input integer sstride,
                input integer w, input integer h, input integer keyed, input [15:0] key,
                input integer blend, input integer alpha);
        integer x, y;
        reg [15:0] s, d;
        begin
            for (y = 0; y < h; y = y + 1) for (x = 0; x < w; x = x + 1) begin
                s = exp[(src + y * sstride + x) & 32'hFFFFF];
                d = exp[(dst + y * dstride + x) & 32'hFFFFF];
                if (keyed && s == key) begin end                          // transparent: destination stays
                else if (blend)  xw(dst + y * dstride + x, alphapx(d, s, alpha));
                else             xw(dst + y * dstride + x, s);
            end
        end
    endtask

    task m_sblit(input integer dst, input integer dstride, input integer src, input integer sstride,
                 input integer w, input integer h, input integer sx, input integer sy);
        integer ox, oy, sc, sr;
        begin
            for (oy = 0; oy < blit_ext(h, sy); oy = oy + 1) begin
                sr = (oy * sc_num(sy)) / sc_den(sy);
                for (ox = 0; ox < blit_ext(w, sx); ox = ox + 1) begin
                    sc = (ox * sc_num(sx)) / sc_den(sx);
                    xw(dst + oy * dstride + ox, exp[(src + sr * sstride + sc) & 32'hFFFFF]);
                end
            end
        end
    endtask

    // bar: top (h - lit) rows in bg, bottom lit rows in fg
    task m_bar(input integer a, input integer w, input integer h, input integer lit,
               input [15:0] fg, input [15:0] bg);
        integer l;
        begin
            l = (lit > h) ? h : lit;
            m_rect(a, w, h - l, bg);
            m_rect(a + (h - l) * 512, w, l, fg);
        end
    endtask

    // rounded rectangle: body in fg, then 4 corner segments per row in bg, length cut(r - row)
    task m_rrect(input integer a, input integer w, input integer h, input integer r,
                 input [15:0] fg, input [15:0] bg, input [79:0] lut);
        integer row, cut;
        reg [4:0] ct;
        begin
            m_rect(a, w, h, fg);
            for (row = 0; row < r; row = row + 1) begin
                ct = lut >> (5 * (r - row));
                cut = ct;
                if (cut > 0) begin
                    m_rect(a + row * 512,                    cut, 1, bg);
                    m_rect(a + row * 512 + (w - cut),        cut, 1, bg);
                    m_rect(a + (h - 1 - row) * 512,          cut, 1, bg);
                    m_rect(a + (h - 1 - row) * 512 + (w - cut), cut, 1, bg);
                end
            end
        end
    endtask

    // ASCII art of a drawn region, classified against the two colours
    task art(input integer a, input integer w, input integer h, input [15:0] fg, input [15:0] bg);
        integer x, y;
        reg [8*80-1:0] line;
        reg [15:0] v;
        begin
            for (y = 0; y < h; y = y + 1) begin
                line = 0;
                for (x = 0; x < w; x = x + 1) begin
                    v = mem[(a + y * 512 + x) & 32'hFFFFF];
                    line = (line << 8) | ((v == fg) ? "#" : (v == bg) ? "." : "+");
                end
                $display("    %0s", line);
            end
        end
    endtask

    // ------------------------------------------------------------------ the test
    integer i, j, lr;
    reg [79:0] lut;
    initial begin
        // global watchdog: nothing may run forever
        #300_000_000;
        $display("FAILED watchdog expired");
        $finish;
    end

    initial begin : main
        for (i = 0; i < MEMN; i = i + 1) begin mem[i] = pat(i); exp[i] = pat(i); end
        // read the font ROM out
        for (i = 0; i < 3040; i = i + 1) begin
            @(posedge clk_sdram); from_addr <= i;
            @(posedge clk_sdram); @(posedge clk_sdram);
            fw[i] = from_q;
        end
        repeat (8) @(posedge clk_sdram);
        reset = 0;
        repeat (20) @(posedge clk_sdram);

        // The shipped glyphs only use coverage 0 and 15, which both weight tables map identically, so the
        // weight test needs a glyph with every coverage level: overwrite '~' (index 94) through the CPU font
        // port with a ramp, nibble(row, col) = (3*row + col) mod 16, and keep the same words in fw[] for the model.
        for (i = 0; i < 16; i = i + 1) for (j = 0; j < 2; j = j + 1) begin : mkramp
            integer cc; reg [31:0] wv;
            wv = 0;
            for (cc = 0; cc < 8; cc = cc + 1) wv = wv | (((3 * i + j * 8 + cc) & 15) << (4 * cc));
            fw[94 * 32 + i * 2 + j] = wv;
            @(posedge clk_sys); font_waddr <= 94 * 32 + i * 2 + j; font_wdata <= wv; font_we <= 1'b1;
            @(posedge clk_sys); font_we <= 1'b0;
        end
        repeat (6) @(posedge clk_sys);

        $display("-- rectangle fill");
        push_cmd(4'd1, 19'd3 * 512 + 5, 9'd13, 9'd5, 16'h07E0, 16'h0000, 7'd0, 2'd0, 2'd0, 2'd0);
        m_rect(3 * 512 + 5, 13, 5, 16'h07E0);
        wait_idle; compare("rect");

        $display("-- glyph, scale 1x");
        push_cmd(4'd2, 19'd10 * 512 + 8, 9'd0, 9'd0, 16'hF81F, 16'h0410, 7'h41, 2'd0, 2'd0, 2'd0);
        m_char(10 * 512 + 8, 16'hF81F, 16'h0410, 8'h41, 0, 0, 0);
        wait_idle; compare("char A 1x");
        $display("    'A' as drawn:"); art(10 * 512 + 8, 16, 16, 16'hF81F, 16'h0410);

        push_cmd(4'd2, 19'd10 * 512 + 40, 9'd0, 9'd0, 16'hFFFF, 16'h0000, 7'h67, 2'd0, 2'd0, 2'd0);
        m_char(10 * 512 + 40, 16'hFFFF, 16'h0000, 8'h67, 0, 0, 0);
        wait_idle; compare("char g 1x");
        $display("    'g' as drawn:"); art(10 * 512 + 40, 16, 16, 16'hFFFF, 16'h0000);

        $display("-- glyph, scaled");
        push_cmd(4'd2, 19'd40 * 512 + 20, 9'd0, 9'd0, 16'hFFE0, 16'h001F, 7'h52, 2'd0, 2'd2, 2'd2);
        m_char(40 * 512 + 20, 16'hFFE0, 16'h001F, 8'h52, 2, 2, 0);
        wait_idle; compare("char R 2x2");
        $display("    'R' 2x as drawn:"); art(40 * 512 + 20, 32, 32, 16'hFFE0, 16'h001F);

        push_cmd(4'd2, 19'd100 * 512 + 40, 9'd0, 9'd0, 16'h07FF, 16'h8010, 7'h26, 2'd0, 2'd1, 2'd3);
        m_char(100 * 512 + 40, 16'h07FF, 16'h8010, 8'h26, 1, 3, 0);
        wait_idle; compare("char & 1.5x/3x");

        push_cmd(4'd2, 19'd160 * 512 + 40, 9'd0, 9'd0, 16'hFFFF, 16'h0000, 7'h38, 2'd0, 2'd3, 2'd1);
        m_char(160 * 512 + 40, 16'hFFFF, 16'h0000, 8'h38, 3, 1, 0);
        wait_idle; compare("char 8 3x/1.5x");

        $display("-- light / dark text weight");
        text_light = 1'b1; repeat (8) @(posedge clk_sdram);
        push_cmd(4'd2, 19'd200 * 512 + 8, 9'd0, 9'd0, 16'h18E3, 16'hEF7D, 7'h65, 2'd0, 2'd0, 2'd0);
        m_char(200 * 512 + 8, 16'h18E3, 16'hEF7D, 8'h65, 0, 0, 1);
        wait_idle; compare("char e light");
        push_cmd(4'd2, 19'd200 * 512 + 40, 9'd0, 9'd0, 16'h18E3, 16'hEF7D, 7'h57, 2'd0, 2'd0, 2'd0);
        m_char(200 * 512 + 40, 16'h18E3, 16'hEF7D, 8'h57, 0, 0, 1);
        wait_idle; compare("char W light");
        push_cmd(4'd2, 19'd230 * 512 + 8, 9'd0, 9'd0, 16'h18E3, 16'hEF7D, 7'h7E, 2'd0, 2'd0, 2'd0);
        m_char(230 * 512 + 8, 16'h18E3, 16'hEF7D, 8'h7E, 0, 0, 1);
        wait_idle; compare("ramp glyph light");
        push_cmd(4'd2, 19'd230 * 512 + 40, 9'd0, 9'd0, 16'h18E3, 16'hEF7D, 7'h7E, 2'd0, 2'd2, 2'd2);
        m_char(230 * 512 + 40, 16'h18E3, 16'hEF7D, 8'h7E, 2, 2, 1);
        wait_idle; compare("ramp glyph light 2x");
        text_light = 1'b0; repeat (8) @(posedge clk_sdram);
        push_cmd(4'd2, 19'd260 * 512 + 8, 9'd0, 9'd0, 16'hEF7D, 16'h18E3, 7'h7E, 2'd0, 2'd0, 2'd0);
        m_char(260 * 512 + 8, 16'hEF7D, 16'h18E3, 8'h7E, 0, 0, 0);
        wait_idle; compare("ramp glyph dark");
        push_cmd(4'd2, 19'd200 * 512 + 72, 9'd0, 9'd0, 16'hEF7D, 16'h18E3, 7'h65, 2'd0, 2'd0, 2'd0);
        m_char(200 * 512 + 72, 16'hEF7D, 16'h18E3, 8'h65, 0, 0, 0);
        wait_idle; compare("char e dark");

        $display("-- blit, source stride 100 / destination stride 70 (neither is 512)");
        blt_src_base = 200000; blt_dst_base = 400000; blt_src_stride = 100; blt_dst_stride = 70;
        push_cmd(4'd4, 19'd1000, 9'd5, 9'd4, 16'h0000, 16'd300, 7'd0, 2'd0, 2'd0, 2'd0);
        m_blit(400000 + 1000, 70, 200000 + 300, 100, 5, 4, 0, 0, 0, 0);
        wait_idle; compare("blit strides");

        $display("-- blit with colour key");
        blt_src_base = 210000; blt_dst_base = 500000; blt_src_stride = 48; blt_dst_stride = 64;
        blt_key_en = 1; blt_key = 16'h07E0;
        poke(210000 + 50 + 2, 16'h07E0);            // row 0, col 2
        poke(210000 + 50 + 48 + 0, 16'h07E0);       // row 1, col 0
        poke(210000 + 50 + 2 * 48 + 7, 16'h07E0);   // row 2, col 7
        poke(500000 + 2 * 64 + 7, 16'h1234);        // known destination under a keyed pixel
        push_cmd(4'd4, 19'd0, 9'd8, 9'd3, 16'h0000, 16'd50, 7'd0, 2'd0, 2'd0, 2'd0);
        m_blit(500000, 64, 210000 + 50, 48, 8, 3, 1, 16'h07E0, 0, 0);
        wait_idle; compare("blit keyed");
        blt_key_en = 0;

        $display("-- blit with alpha blend");
        blt_src_base = 220000; blt_dst_base = 600000; blt_src_stride = 64; blt_dst_stride = 64;
        blt_blend_en = 1; blt_blend_mode = 0; blt_blend_alpha = 8'd77;
        push_cmd(4'd4, 19'd10, 9'd6, 9'd3, 16'h0000, 16'd20, 7'd0, 2'd0, 2'd0, 2'd0);
        m_blit(600000 + 10, 64, 220000 + 20, 64, 6, 3, 0, 0, 1, 77);
        wait_idle; compare("blit blend a=77");
        blt_blend_en = 0;

        $display("-- scaled blit");
        blt_src_base = 230000; blt_dst_base = 700000; blt_src_stride = 48; blt_dst_stride = 80;
        push_cmd(4'd6, 19'd5, 9'd6, 9'd4, 16'h0000, 16'd10, 7'd0, 2'd0, 2'd2, 2'd2);
        m_sblit(700000 + 5, 80, 230000 + 10, 48, 6, 4, 2, 2);
        wait_idle; compare("sblit 2x2");
        push_cmd(4'd6, 19'd300, 9'd6, 9'd4, 16'h0000, 16'd10, 7'd0, 2'd0, 2'd1, 2'd3);
        m_sblit(700000 + 300, 80, 230000 + 10, 48, 6, 4, 1, 3);
        wait_idle; compare("sblit 1.5x/3x");

        $display("-- rounded rectangle");
        lut = 0;
        // cut for distance dy from the corner centre, dy = 1..8
        lut[5*1 +: 5] = 1; lut[5*2 +: 5] = 1; lut[5*3 +: 5] = 2; lut[5*4 +: 5] = 2;
        lut[5*5 +: 5] = 3; lut[5*6 +: 5] = 4; lut[5*7 +: 5] = 5; lut[5*8 +: 5] = 7;
        rc_lut = lut;
        repeat (4) @(posedge clk_sys);
        push_cmd(4'd8, 19'd20 * 512 + 30, 9'd40, 9'd30, 16'hF800, 16'h0007, 7'd8, 2'd0, 2'd0, 2'd0);
        m_rrect(20 * 512 + 30, 40, 30, 8, 16'hF800, 16'h0007, lut);
        wait_idle; compare("rrect r=8");
        // fill only: radius 0 with a loaded table, and radius 6 with an all-zero table
        push_cmd(4'd8, 19'd70 * 512 + 30, 9'd24, 9'd12, 16'h3333, 16'h0007, 7'd0, 2'd0, 2'd0, 2'd0);
        m_rrect(70 * 512 + 30, 24, 12, 0, 16'h3333, 16'h0007, lut);
        wait_idle; compare("rrect r=0 fill only");
        rc_lut = 80'd0; repeat (4) @(posedge clk_sys);
        push_cmd(4'd8, 19'd70 * 512 + 100, 9'd24, 9'd12, 16'h4444, 16'h0007, 7'd6, 2'd0, 2'd0, 2'd0);
        m_rrect(70 * 512 + 100, 24, 12, 6, 16'h4444, 16'h0007, 80'd0);
        wait_idle; compare("rrect empty table");

        $display("-- bar fill");
        push_cmd(4'd5, 19'd110 * 512 + 16, 9'd12, 9'd10, 16'h07E0, 16'h2104, 7'd3, 2'd0, 2'd0, 2'd0);
        m_bar(110 * 512 + 16, 12, 10, 3, 16'h07E0, 16'h2104);
        wait_idle; compare("bar lit 3/10");
        // 150 lit rows of 200: low 7 bits = 22, high field = 1
        push_cmd(4'd5, 19'd130 * 512 + 100, 9'd8, 9'd200, 16'hFFE0, 16'h0010, 7'd22, 2'd1, 2'd0, 2'd0);
        m_bar(130 * 512 + 100, 8, 200, 150, 16'hFFE0, 16'h0010);
        wait_idle; compare("bar lit 150/200");

        if (failures == 0) $display("PASSED (0 failures)");
        else $display("FAILED (%0d failures)", failures);
        $finish;
    end
endmodule
