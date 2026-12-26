// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tau_user_slot.sv -- the 128 KiB user-state slot (tau-user.bin, 0.9: docs/specs/features/build-release/USER_STATE_FILE_SPEC.md, RTL_BUNDLE_0_9.md section 1a, decision D-R05)
// kept in PSRAM and served to the APF bridge. A 128 KiB slot proved to work on a Pocket (B-1413, tau_slot_probe.sv); this module gives it real memory.
//
// Who touches the memory when:
//   * BOOT: the Pocket writes the file into the slot (bridge writes, region REGION, one word every ~75 clk_74a cycles) while the CPU is still in reset. The words go through a small
//     asynchronous FIFO into PSRAM (word i of the file -> PSRAM CPU word BASE_WORD + i).
//   * RUN: the firmware reads and writes the same PSRAM words through its uncached window (0xA4000000 + 4 * word); this module is idle (the CPU is not in reset).
//   * QUIT: the Pocket sends Reset Enter (the CPU is in reset again), then reads the file. The bridge shell takes the word of the PREVIOUS strobe's address at each transaction (one-word-late
//     reads, as in tau_save_ram.sv), a transaction every ~75 cycles (1 us), and there is no way to stall it. So the words are PREFETCHED: when the read phase begins, blocks of 16 words
//     are read from PSRAM into a small RAM (NB blocks); the read position follows the strobes and keeps the next NB-1 blocks coming. A strobe whose block is not in the cache (a jump
//     backwards or far ahead; the Pocket reads sequentially) answers 0xBADBAD01, counts a miss, and restarts the prefetch there. The firmware's two-generation file with CRCs (the spec's section 6)
//     rejects a damaged generation, so a miss costs at most the newest generation, never the older one.
//     Block 0 has its own 16 words of that RAM and is not evicted while the read phase lasts: the file can be read again from word 0 (a hit there with the stream already past it restarts the prefetch at block 1).
//   * SLEEP: the Pocket sends 00A0 (savestate_start) and may read the file without Reset Enter, with the CPU still running. The rise of savestate_start opens the same read phase; it stays open until the next
//     CPU reset begins (that opens a new one) and every further 00A0 starts it again from block 0. In the read phase this module only READS the PSRAM (it writes nothing but words that come from the bridge), so
//     the CPU's own writes are never disturbed; what the Pocket reads is each 32-bit word as it was when its block was fetched. A commit that overlaps the read-out damages the generation being
//     written in the copy, and the firmware writes the inactive generation, so the other one is whole (two commits inside one 33 ms read-out are not covered).
// PSRAM access is the tau_psram_probe slot client (it is shared with the CPU window and the mailbox by that module's owner lock; the controller is not reset by the CPU reset any more).
// Byte order: the bridge word holds the first file byte in bits 31:24; the PSRAM word is stored byte-swapped (CPU_LE = 1), so a little-endian CPU sees the file in memcpy order.
// status: [14:0] bridge words accepted into the FIFO (modulo 32,768), [15] sticky since power-up: the last word of the file (32767) was accepted, [31:16] cache misses;
// status2: [15:0] non-sequential strobes, [31:16] FIFO overruns (words lost). A whole file in one delivery reads status[15:0] = 0x8000, and a second delivery reads the same.
// =============================================================================
`default_nettype none

module tau_user_slot #(
    parameter REGION    = 4'h5,
    parameter BASE_WORD = 23'h280000,    // PSRAM CPU-word offset of file word 0 (byte 0xA00000 of the PSRAM window: firmware address 0xA4A00000)
    parameter NB        = 4,             // cache banks (blocks of 16 words), power of two
    parameter CPU_LE    = 1,
    parameter BUG       = 0              // mutation hooks for sim/tb_tau_user_slot.v (non-zero must make the bench fail)
) (
    // ---- APF bridge, clk_74a ----
    input  wire        clk_74a,
    input  wire [31:0] bridge_addr,
    input  wire        bridge_rd,
    input  wire        bridge_wr,
    input  wire [31:0] bridge_wr_data,
    output wire [31:0] bridge_rdata,
    input  wire        savestate_start,  // host command 00A0 (level from core_bridge_cmd): its rise opens the read phase while the CPU runs
    // ---- memory side, clk_sys ----
    input  wire        clk_sys,
    input  wire        cpu_reset,        // in clk_sys: high while the CPU is held in reset (boot load, Quit)
    output reg         s_req,
    output wire        s_burst,          // a block fetch is under way: another request follows at once
    output reg         s_we,
    output reg  [22:0] s_word,
    output reg  [31:0] s_wdata,
    output wire [3:0]  s_be,
    input  wire        s_done,
    input  wire [31:0] s_rdata,
    input  wire        mem_idle,         // the controller is idle (no operation granted)
    output wire [31:0] status,
    output wire [31:0] status2
);
    localparam NBW = $clog2(NB);
    wire a_region = (bridge_addr[31:28] == REGION);
    wire a_inside = (bridge_addr[27:17] == 11'd0);
    wire [14:0] a_idx = bridge_addr[16:2];
    assign s_be = 4'hF;
    function [31:0] bsw(input [31:0] d); bsw = CPU_LE ? {d[7:0], d[15:8], d[23:16], d[31:24]} : d; endfunction

    // ------------------------------------------------------------ write FIFO, clk_74a -> clk_sys (depth 8, gray pointers) ---
    reg  [46:0] fmem [0:7];
    reg  [3:0]  wbin = 4'd0, wgray = 4'd0, rbin = 4'd0, rgray = 4'd0;
    reg  [3:0]  rg_s1 = 4'd0, rg_s2 = 4'd0, wg_s1 = 4'd0, wg_s2 = 4'd0;
    wire        wr_in    = bridge_wr & a_region & a_inside;
    wire [3:0]  wbin_n   = wbin + 4'd1;
    wire        ffull    = (wgray == {~rg_s2[3:2], rg_s2[1:0]}) && 1'b1;   // standard full test on gray pointers
    wire        overrun  = wr_in & ffull;
    wire        accept   = wr_in & ~ffull;
    reg         loaded   = 1'b0;             // sticky: the last word of the file went into the FIFO
    always @(posedge clk_74a) begin
        rg_s1 <= rgray; rg_s2 <= rg_s1;
        if (accept && a_idx == 15'h7FFF) loaded <= (BUG == 10) ? ~loaded : 1'b1;
        if (accept) begin
            fmem[wbin[2:0]] <= {a_idx[14:0], bridge_wr_data};
            wbin <= wbin_n; wgray <= wbin_n ^ (wbin_n >> 1);
        end
    end
    wire [3:0] rbin_n = rbin + 4'd1;
    wire       fempty = (rgray == wg_s2);
    wire [46:0] fhead = fmem[rbin[2:0]];

    // ------------------------------------------------------------ the cache RAM: written in clk_sys, read in clk_74a; NB banks, then block 0's own 16 words (address bit NBW+4) ---
    (* ramstyle = "M10K, no_rw_check" *) reg [31:0] cmem [0:NB*32-1];
    reg  [NBW+4:0] c_waddr; reg [31:0] c_wdata; reg c_we;
    always @(posedge clk_sys) if (c_we) cmem[c_waddr] <= c_wdata;
    reg  [NBW+4:0] c_raddr; reg [31:0] c_q;
    always @(posedge clk_74a) c_q <= cmem[c_raddr];

    // ------------------------------------------------------------ fetch handshake (clk_74a requests a block, clk_sys serves it) ---
    reg         f_tog = 1'b0;            // toggled by clk_74a to request block f_blk
    reg  [10:0] f_blk = 11'd0;           // stable while a request is in flight
    reg         a_tog = 1'b0;            // toggled by clk_sys when the block is in the RAM
    reg  [2:0]  ft_s = 3'd0;             // f_tog in clk_sys
    reg  [2:0]  at_s = 3'd0;             // a_tog in clk_74a
    reg  [2:0]  rs_s = 3'd0;             // cpu_reset in clk_74a
    reg         rst_d = 1'b0, ss_d = 1'b0;
    reg         slp_phase = 1'b0;        // opened by 00A0 while the CPU runs, until the next CPU reset begins
    wire        rst_rise = rs_s[2] & ~rst_d;
    wire        slp_rise = savestate_start & ~ss_d & ~rs_s[2] & (BUG != 9);
    wire        phase_start = rst_rise | slp_rise;
    wire        read_phase = rs_s[2] | slp_phase;

    // ------------------------------------------------------------ clk_sys engine: writes first (priority), then block fetches ---
    localparam [2:0] E_IDLE = 3'd0, E_WR = 3'd1, E_RD = 3'd2, E_GAP = 3'd3;
    reg [2:0]  est = E_IDLE;
    reg        f_active = 1'b0;
    assign     s_burst = f_active;
    reg [3:0]  fi = 4'd0;
    reg [10:0] fb = 11'd0;
    always @(posedge clk_sys) begin
        ft_s <= {ft_s[1:0], f_tog};
        wg_s1 <= wgray; wg_s2 <= wg_s1;
        c_we <= 1'b0;
        case (est)
            E_IDLE: begin
                if (!fempty) begin
                    if (mem_idle) begin
                        s_req <= 1'b1; s_we <= 1'b1; s_word <= BASE_WORD + {8'd0, fhead[46:32]}; s_wdata <= bsw(fhead[31:0]);
                        est <= E_WR;
                    end
                end else if (f_active) begin
                    if (mem_idle) begin s_req <= 1'b1; s_we <= 1'b0; s_word <= BASE_WORD + {8'd0, fb, fi}; est <= E_RD; end
                end else if (ft_s[2] != a_tog) begin
                    f_active <= 1'b1; fb <= f_blk; fi <= 4'd0;
                end
            end
            E_WR: if (s_done) begin
                s_req <= 1'b0; rbin <= rbin_n; rgray <= rbin_n ^ (rbin_n >> 1); est <= E_GAP;
            end
            E_RD: if (s_done) begin
                s_req <= 1'b0;
                c_we <= 1'b1; c_waddr <= {fb == 11'd0 && BUG != 8, fb[NBW-1:0], fi}; c_wdata <= bsw(s_rdata);
                if (fi == 4'd15) begin f_active <= 1'b0; a_tog <= ~a_tog; end else fi <= fi + 4'd1;
                est <= E_GAP;
            end
            default: est <= E_IDLE;     // E_GAP: one cycle for s_req to fall and the owner lock to release
        endcase
    end
    initial begin s_req = 1'b0; s_we = 1'b0; s_word = 23'd0; s_wdata = 32'd0; c_we = 1'b0; c_waddr = 0; c_wdata = 0; a_tog = 1'b0; end

    // ------------------------------------------------------------ clk_74a: the read side and the prefetch policy ---
    reg           brd_d = 1'b0;
    wire          rd_strobe = bridge_rd & ~brd_d;
    reg  [14:0]   r_idx = 15'd0;
    reg           r_inside = 1'b0, r_seen = 1'b0;
    reg  [14:0]   prev_idx = 15'd0;
    reg  [NB-1:0] bvalid = {NB{1'b0}};
    reg           b0valid = 1'b0;                // block 0 is in its own store
    reg  [10:0]   btag [0:NB-1];
    reg  [11:0]   cur = 12'd0, nf = 12'd0;        // the block being read; the next block to fetch (12 bits: 2048 = done)
    reg           f_busy = 1'b0, f_stale = 1'b0;
    reg  [10:0]   want = 11'd0;                  // the block the prefetch was last restarted at: more strobes inside a missing block must not restart it again
    reg           miss_pulse = 1'b0, nonseq_pulse = 1'b0;
    reg           r_hit = 1'b0;
    wire [10:0]   a_blk = a_idx[14:4];
    wire [NBW-1:0] a_bank = a_blk[NBW-1:0];
    wire          a_b0  = (a_blk == 11'd0) && BUG != 8;
    wire          a_hit = a_b0 ? b0valid : (bvalid[a_bank] && (btag[a_bank] == a_blk));
    wire          f_done = f_busy && (at_s[2] != at_s[1]);
    wire [NBW-1:0] f_bank = f_blk[NBW-1:0];
    wire          f_launch = !f_busy && read_phase && nf < 12'd2048 && (BUG == 4 ? 1'b1 : (nf <= cur + (NB - 1)));
    wire          f_old = (BUG == 7) ? f_busy : ((f_busy && !f_done) || f_launch);     // at a restart: a fetch in flight or launched in this very cycle is for the old position, its result must be dropped
    integer       bi;
    initial for (bi = 0; bi < NB; bi = bi + 1) btag[bi] = 11'd0;
    always @(posedge clk_74a) begin
        brd_d <= bridge_rd;
        at_s <= {at_s[1:0], a_tog};
        rs_s <= {rs_s[1:0], cpu_reset};
        rst_d <= rs_s[2]; ss_d <= savestate_start;
        if (rst_rise) slp_phase <= 1'b0; else if (slp_rise) slp_phase <= 1'b1;
        miss_pulse <= 1'b0; nonseq_pulse <= 1'b0;
        // ---- the fetch engine: keep blocks cur .. cur+NB-1 coming, one request in flight ----
        if (f_done) begin
            f_busy <= 1'b0;
            if (read_phase && !f_stale) begin
                if (f_blk == 11'd0 && BUG != 8) b0valid <= 1'b1; else begin bvalid[f_bank] <= 1'b1; btag[f_bank] <= f_blk; end
                nf <= {1'b0, f_blk} + 12'd1;
            end
            f_stale <= 1'b0;
        end else if (f_launch) begin
            f_blk <= nf[10:0]; f_tog <= ~f_tog; f_busy <= 1'b1;
        end
        if (phase_start) begin                                 // the CPU reset began, or 00A0 arrived: start at block 0
            bvalid <= {NB{1'b0}}; b0valid <= 1'b0; cur <= 12'd0; nf <= 12'd0; want <= 11'd0; r_seen <= 1'b0; f_stale <= f_old;
        end else if (!read_phase) begin
            bvalid <= {NB{1'b0}}; b0valid <= 1'b0;
        end
        // ---- a strobe: latch the address, look in the cache, move the window ----
        if (rd_strobe && a_region) begin
            r_idx <= a_idx; r_inside <= a_inside; r_seen <= 1'b1; prev_idx <= a_idx;
            if (a_inside) begin
                c_raddr <= {a_b0, a_bank, a_idx[3:0]};
                r_hit <= (BUG == 5) ? 1'b1 : a_hit;
                if (!a_hit) begin
                    miss_pulse <= 1'b1;
                    cur <= {1'b0, a_blk};
                    if (BUG == 6 || {1'b0, a_blk} > nf || a_blk < want) begin                              // restart only for a real jump (beyond the fetch frontier, or backwards); a block the fetch is already coming to is waited for
                        bvalid <= {NB{1'b0}}; nf <= {1'b0, a_blk}; want <= a_blk; f_stale <= f_old;
                    end
                end else begin
                    cur <= {1'b0, a_blk}; want <= a_blk;
                    if (a_b0 && nf > NB) begin bvalid <= {NB{1'b0}}; nf <= 12'd1; f_stale <= f_old; end         // read again from the start: block 0 is here, the blocks after it are not
                end
                if (r_seen && a_idx != prev_idx + 15'd1) nonseq_pulse <= 1'b1;
            end
        end
    end
    wire [31:0] a_q = (r_hit && r_inside) ? c_q : 32'hBADBAD01;
    assign bridge_rdata = (a_region && r_inside) ? a_q : 32'd0;

    // ------------------------------------------------------------ counters for diagnostics, read in clk_sys ---
    wire [14:0] n_wr;
    wire [15:0] n_miss, n_nonseq, n_over;
    reg  [1:0]  ld_s = 2'd0;
    always @(posedge clk_sys) ld_s <= {ld_s[0], loaded};
    tau_cdc_gray_ctr #(.WIDTH(15)) u_cw (.clk_src(clk_74a), .rst_src(1'b0), .inc(accept), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_wr));
    tau_cdc_gray_ctr #(.WIDTH(16)) u_cm (.clk_src(clk_74a), .rst_src(1'b0), .inc(miss_pulse), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_miss));
    tau_cdc_gray_ctr #(.WIDTH(16)) u_cn (.clk_src(clk_74a), .rst_src(1'b0), .inc(nonseq_pulse), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_nonseq));
    tau_cdc_gray_ctr #(.WIDTH(16)) u_co (.clk_src(clk_74a), .rst_src(1'b0), .inc(overrun), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_over));
    assign status  = {n_miss, ld_s[1], n_wr};
    assign status2 = {n_over, n_nonseq};
endmodule

`default_nettype wire
