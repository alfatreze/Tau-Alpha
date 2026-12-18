// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_sleep_ctl.sv -- the Pocket's sleep handshake (host commands 00A0 Savestate Start/Query and 00A4 Savestate Load/Query) for a core whose "save state" is a small
// resume record kept current by the CPU (docs/specs/features/playback/SLEEP_RESUME_SPEC.md, decision D-S01). The blob itself lives in a tau_save_ram (region 4, 64 words);
// this module only answers the command side that core_bridge_cmd.v (the Analogue template) forwards:
//   savestate_start / savestate_load   levels from core_bridge_cmd, held until the core acknowledges (clk_74a).
//   *_ack                              one-cycle pulse: the command is taken (the template then returns the result code).
//   *_busy / *_ok / *_err              the result code: 1 busy, 2 done, 3 failed; they stay until the next command of the same kind.
// SAVE (00A0): the record is written through by the CPU all the time, so there is nothing to build: the command is acknowledged at once and answers "done" one cycle later;
// the Pocket then reads the blob (size bytes at addr) over the bridge. LOAD (00A4): the Pocket has written the blob into the RAM before it asks; the command sets
// load_pending, which the CPU reads (and clears) through the control word. Both commands are armed again only after the template drops the request (a held level is one command).
// Control word for the CPU (clk_sys): [31] present, [0] load_pending, [15:8] saves (00A0 with start) seen, [23:16] loads seen, both free-running 8-bit counters (the firmware takes deltas).
// A CPU write with bit 0 set clears load_pending. A load that arrives in the same cycle as the clear wins (the flag stays set).
// BUG selects a mutant (the bench must FAIL): 1 no ack on save, 2 load does not set load_pending, 3 save never reports done, 4 the CPU clear is ignored,
// 5 not re-armed (a held level counts as many commands), 7 load never reports done.
`default_nettype none
module tau_sleep_ctl #(parameter BUG = 0) (
    input  wire        clk_74a,
    input  wire        savestate_start,
    input  wire        savestate_load,
    output reg         savestate_start_ack  = 1'b0,
    output reg         savestate_start_busy = 1'b0,
    output reg         savestate_start_ok   = 1'b0,
    output reg         savestate_start_err  = 1'b0,
    output reg         savestate_load_ack   = 1'b0,
    output reg         savestate_load_busy  = 1'b0,
    output reg         savestate_load_ok    = 1'b0,
    output reg         savestate_load_err   = 1'b0,
    input  wire        clk_sys,
    input  wire        clr_we,                 // one-cycle pulse from tau_soc's MMIO decode
    input  wire [31:0] clr_wd,
    output wire [31:0] ctl
);
    // ---- the 00A0 / 00A4 state machine, clk_74a ----
    reg start_armed = 1'b1, load_armed = 1'b1;
    reg load_pending = 1'b0;
    reg n_save_inc = 1'b0, n_load_inc = 1'b0;
    reg clr_s1 = 1'b0, clr_s2 = 1'b0, clr_seen = 1'b0;              // the CPU's clear request, a toggle from clk_sys
    reg clr_tgl = 1'b0;                                              // clk_sys domain

    wire start_go = savestate_start && (BUG == 5 ? 1'b1 : start_armed) && !savestate_start_busy;
    wire load_go  = savestate_load  && (BUG == 5 ? 1'b1 : load_armed)  && !savestate_load_busy;
    always @(posedge clk_74a) begin
        savestate_start_ack <= 1'b0;
        savestate_load_ack  <= 1'b0;
        n_save_inc <= 1'b0;
        n_load_inc <= 1'b0;
        clr_s1 <= clr_tgl; clr_s2 <= clr_s1;
        if (!savestate_start) start_armed <= 1'b1;
        if (!savestate_load)  load_armed  <= 1'b1;

        // the result codes settle one cycle after the command is taken (busy for that one cycle, then done)
        if (savestate_start_busy) begin savestate_start_busy <= 1'b0; savestate_start_ok <= (BUG == 3) ? 1'b0 : 1'b1; end
        if (savestate_load_busy)  begin savestate_load_busy  <= 1'b0; savestate_load_ok  <= (BUG == 7) ? 1'b0 : 1'b1; end

        if (clr_s2 != clr_seen) begin
            clr_seen <= clr_s2;
            if (BUG != 4) load_pending <= 1'b0;
        end
        if (start_go) begin
            start_armed <= 1'b0;
            if (BUG != 1) savestate_start_ack <= 1'b1;
            savestate_start_busy <= 1'b1; savestate_start_ok <= 1'b0; savestate_start_err <= 1'b0;
            n_save_inc <= 1'b1;
        end else if (load_go) begin
            load_armed <= 1'b0;
            savestate_load_ack <= 1'b1;
            savestate_load_busy <= 1'b1; savestate_load_ok <= 1'b0; savestate_load_err <= 1'b0;
            if (BUG != 2) load_pending <= 1'b1;
            n_load_inc <= 1'b1;
        end
    end

    // ---- to the CPU, clk_sys ----
    always @(posedge clk_sys) if (clr_we && clr_wd[0]) clr_tgl <= ~clr_tgl;
    reg [2:0] pend_s = 3'd0;
    always @(posedge clk_sys) pend_s <= {pend_s[1:0], load_pending};  // a level that changes once per sleep: two flops are enough; the third is the stable copy
    wire [7:0] n_save, n_load;
    tau_cdc_gray_ctr #(.WIDTH(8)) u_nsave (.clk_src(clk_74a), .rst_src(1'b0), .inc(n_save_inc), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_save));
    tau_cdc_gray_ctr #(.WIDTH(8)) u_nload (.clk_src(clk_74a), .rst_src(1'b0), .inc(n_load_inc), .clk_dst(clk_sys), .rst_dst(1'b0), .count_dst(n_load));
    assign ctl = {1'b1, 7'd0, n_load, n_save, 7'd0, pend_s[2]};
endmodule
`default_nettype wire
