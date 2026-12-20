// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tau_slot_probe.sv -- the 128 KiB nonvolatile data slot test (0.9 user-state file, docs/specs/features/build-release/RTL_BUNDLE_0_9.md section 1a, risk KB-003).
//
// Question it answers on a real Pocket: does a 131,072-byte `nonvolatile` slot arrive at the core in full at boot and leave in full at Quit (KB-003 says a slot of 64 KB or more
// may deliver only size mod 0x10000)? It has NO memory: the file it serves is computed, and what the Pocket writes in is checked on the fly. Clock clk_74a only.
//   * BOOT (bridge writes, region 5): every word is counted and checked: its position (must follow the previous one), and, from word 16 on, its value against the pattern
//     the previous boot served (seed in header word 3). The tallies are kept in registers.
//   * QUIT (bridge reads): header word 0..15 report this boot's tallies and a new seed; word 16 on is the pattern for the new seed. The Pocket writes that over the file.
//   * NEXT BOOT: the pattern comes back, every word, the whole 128 KiB: the tallies of that boot say what survived (rx_words must be 32768, mismatches 0, the last word index 32767).
// tools/decode_slot_probe.py reads the file on the Mac and says what happened. Read path: buffered by one word like tau_save_ram.sv (latch the address at the strobe, answer the next transaction).
// Header (words): 0 magic 'TS12', 1 version, 2 boots, 3 seed (for the pattern below), 4 rx_words, 5 rx_max_idx, 6 seq_errors, 7 first_seq_error_idx, 8 mismatches, 9 first_mismatch_idx,
//                 10 writes_past_end, 11 previous_magic_ok, 12 rx_checksum, 13 previous_seed, 14 previous_boots, 15 0.
// =============================================================================
`default_nettype none

module tau_slot_probe #(
    parameter REGION = 4'h5,
    parameter BUG    = 0       // mutation hooks for sim/tb_tau_slot_probe.v (non-zero must make the bench fail)
) (
    input  wire        clk_74a,
    input  wire        rst,            // tied 0 in the core (a bitstream load resets everything); the bench uses it to model a power cycle
    input  wire [31:0] bridge_addr,
    input  wire        bridge_rd,
    input  wire        bridge_wr,
    input  wire [31:0] bridge_wr_data,
    output wire [31:0] bridge_rdata
);
    localparam [31:0] MAGIC = 32'h32315354;     // 'TS12' read as a little-endian word
    localparam [31:0] K     = 32'h9E3779B1;
    localparam [14:0] LAST  = 15'd32767;
    wire a_region = (bridge_addr[31:28] == REGION);
    wire a_inside = (bridge_addr[27:17] == 11'd0);
    wire [14:0] a_idx = bridge_addr[16:2];

    // ---------------------------------------------------------------- RX: the file the Pocket loads at boot (3 pipeline stages, so a write every cycle would still be handled) ---
    reg         v0 = 1'b0, h0 = 1'b0;  reg [14:0] i0 = 15'd0;  reg [31:0] d0 = 32'd0;
    reg         v1 = 1'b0, h1 = 1'b0;  reg [14:0] i1 = 15'd0;  reg [31:0] d1 = 32'd0, m1 = 32'd0;
    reg         v2 = 1'b0, h2 = 1'b0;  reg [14:0] i2 = 15'd0;  reg [31:0] d2 = 32'd0, e2 = 32'd0;
    reg [31:0]  seed_rx = 32'd0, boots_rx = 32'd0;
    reg         magic_ok = 1'b0;
    reg [31:0]  rx_n = 32'd0, seq_err = 32'd0, mis = 32'd0, over = 32'd0, ck = 32'd0;
    reg [14:0]  rx_max = 15'd0, first_seq = 15'd0, first_mis = 15'd0, exp_i = 15'd0;
    reg         seq_seen = 1'b0, mis_seen = 1'b0;
    always @(posedge clk_74a) begin
        v0 <= bridge_wr & a_region;  h0 <= ~a_inside;  i0 <= a_idx;  d0 <= bridge_wr_data;
        v1 <= v0;  h1 <= h0;  i1 <= i0;  d1 <= d0;  m1 <= {17'd0, i0} * K;
        v2 <= v1;  h2 <= h1;  i2 <= i1;  d2 <= d1;  e2 <= (m1 ^ (m1 >> 13)) ^ seed_rx;
        if (rst) begin
            rx_n <= 32'd0; seq_err <= 32'd0; mis <= 32'd0; over <= 32'd0; ck <= 32'd0; rx_max <= 15'd0; first_seq <= 15'd0; first_mis <= 15'd0; exp_i <= 15'd0;
            seq_seen <= 1'b0; mis_seen <= 1'b0; seed_rx <= 32'd0; boots_rx <= 32'd0; magic_ok <= 1'b0;
        end else if (v2) begin
            rx_n <= rx_n + 32'd1;
            if (h2) over <= over + 32'd1;
            else begin
                if (i2 != exp_i && BUG != 1) begin seq_err <= seq_err + 32'd1; if (!seq_seen) begin seq_seen <= 1'b1; first_seq <= i2; end end
                exp_i <= i2 + 15'd1;
                if (i2 > rx_max) rx_max <= i2;
                ck <= {ck[30:0], ck[31]} ^ d2 ^ {17'd0, i2};
                if (i2 == 15'd0) magic_ok <= (d2 == MAGIC);
                if (i2 == 15'd2) boots_rx <= d2;
                if (i2 == 15'd3) seed_rx <= d2;
                if (i2 >= 15'd16 && magic_ok && d2 != e2 && BUG != 2) begin mis <= mis + 32'd1; if (!mis_seen) begin mis_seen <= 1'b1; first_mis <= i2; end end
            end
        end
    end

    // ---------------------------------------------------------------- TX: the file the Pocket reads at Quit ---
    wire [31:0] boots_new = (magic_ok ? boots_rx : 32'd0) + 32'd1;
    reg  [31:0] seed_new = 32'd1;
    always @(posedge clk_74a) seed_new <= (boots_new * K) ^ 32'h5EED1234;
    reg           brd_d = 1'b0;
    reg  [14:0]   r_idx = 15'd0;
    reg           r_inside = 1'b0;
    reg  [31:0]   rm = 32'd0, hdr = 32'd0, a_q = 32'd0;
    wire          rd_strobe = bridge_rd & ~brd_d;
    always @(posedge clk_74a) begin
        brd_d <= bridge_rd;
        if ((BUG == 3) ? 1'b1 : (rd_strobe && a_region)) begin r_idx <= a_idx; r_inside <= a_inside; end   // BUG 3: the address follows the live bus
        rm <= {17'd0, r_idx} * K;
        case (r_idx[3:0])
            4'd0:  hdr <= MAGIC;
            4'd1:  hdr <= 32'd1;
            4'd2:  hdr <= boots_new;
            4'd3:  hdr <= seed_new;
            4'd4:  hdr <= rx_n;
            4'd5:  hdr <= {17'd0, rx_max};
            4'd6:  hdr <= seq_err;
            4'd7:  hdr <= {17'd0, first_seq};
            4'd8:  hdr <= mis;
            4'd9:  hdr <= {17'd0, first_mis};
            4'd10: hdr <= over;
            4'd11: hdr <= {31'd0, magic_ok};
            4'd12: hdr <= ck;
            4'd13: hdr <= seed_rx;
            4'd14: hdr <= boots_rx;
            default: hdr <= 32'd0;
        endcase
        a_q <= (r_idx < 15'd16) ? hdr : ((rm ^ (rm >> 13)) ^ seed_new);
    end
    assign bridge_rdata = (a_region && r_inside) ? a_q : 32'd0;
endmodule

`default_nettype wire
