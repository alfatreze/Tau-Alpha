// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_sync_block.v -- bench for src/fpga/core/tau_sync_block.vh (the clk_74a -> clk crossing block of tau_soc.v).
// sync_harness declares the signals the block takes from the rest of tau_soc and `includes the block as inline
// text, exactly as it sits inside the module. tb_sync_block drives random stimulus in both clock domains and
// compares every exported identifier, every clk cycle, against a behavioural model written here.
//
// Run (from the worktree root):
//   iverilog -g2012 -Isrc/fpga/core -o /tmp/x sim/tb_sync_block.v src/fpga/core/tau_rtc_cdc.sv && vvp /tmp/x
//   -Ptb_sync_block.RTC_ENABLE=0|1  -Ptb_sync_block.BUG_RTC=0|1|2   +SEED=<n>  +CYCLES=<n>
// Ends with "PASS" or "FAIL (<n> mismatches)".
`timescale 1ps/1ps
`default_nettype none

module sync_harness #(
    parameter RTC_ENABLE = 0,
    parameter BUG_RTC    = 0
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        clk_74a,
    input  wire [31:0] cont_key,
    input  wire        in_menu,
    input  wire        docked,
    input  wire        dataslot_update,
    input  wire [15:0] dataslot_update_id,
    input  wire [31:0] dataslot_update_size,
    input  wire        dataslot_allcomplete,
    input  wire        rtc_valid,
    input  wire [31:0] rtc_epoch_seconds,
    input  wire [31:0] rtc_date_bcd,
    input  wire [31:0] rtc_time_bcd,
    input  wire        bus_req,
    input  wire        bus_mmio,
    input  wire        bus_we,
    input  wire [8:0]  bus_reg,
    input  wire [31:0] bus_wdata
);
    // the bus names as tau_soc declares them before the block
    wire        d_req     = bus_req;
    wire        d_is_mmio = bus_mmio;
    wire        dWE       = bus_we;
    wire [31:0] dDAT_MOSI = bus_wdata;

    // In tau_soc.v these two are declared after the block (Quartus accepts the forward use); Icarus does not, so
    // they sit here, where sim/make_soc_sim.py hoists them in the simulation copy of tau_soc.v.
    localparam [7:0] R_RELOAD = 8'h44;
    wire [8:0] mmio_reg = bus_reg;

`include "tau_sync_block.vh"
endmodule

module tb_sync_block;
    parameter RTC_ENABLE = 1;
    parameter BUG_RTC    = 0;

    reg clk = 0, clk74 = 0;
    always #7500 clk   = ~clk;     // 66.67 MHz clk_sys
    always #6734 clk74 = ~clk74;   // 74.25 MHz bridge clock

    reg         rst = 1;
    reg  [31:0] cont_key = 0;
    reg         in_menu = 0;
    reg         docked = 0;
    reg         upd = 0; reg [15:0] upd_id_in = 0; reg [31:0] upd_size_in = 0;
    reg         allc = 0;
    reg         rtc_v = 0; reg [31:0] rtc_ep = 0, rtc_da = 0, rtc_ti = 0;
    reg         b_req = 0, b_mmio = 0, b_we = 0; reg [8:0] b_reg = 0; reg [31:0] b_wd = 0;

    sync_harness #(.RTC_ENABLE(RTC_ENABLE), .BUG_RTC(BUG_RTC)) h (
        .clk(clk), .rst(rst), .clk_74a(clk74), .cont_key(cont_key), .in_menu(in_menu), .docked(docked),
        .dataslot_update(upd), .dataslot_update_id(upd_id_in), .dataslot_update_size(upd_size_in),
        .dataslot_allcomplete(allc),
        .rtc_valid(rtc_v), .rtc_epoch_seconds(rtc_ep), .rtc_date_bcd(rtc_da), .rtc_time_bcd(rtc_ti),
        .bus_req(b_req), .bus_mmio(b_mmio), .bus_we(b_we), .bus_reg(b_reg), .bus_wdata(b_wd));

    // ------------------------------------------------------------------ model ---
    // clk_74a side: an event counter instead of a toggle (parity = toggle), and the payload of the newest event.
    integer     ev_count = 0;
    reg  [15:0] ev_id = 0; reg [31:0] ev_size = 0;
    always @(posedge clk74) if (upd) begin ev_count <= ev_count + 1; ev_id <= upd_id_in; ev_size <= upd_size_in; end

    // clk side: what the clk edge sampled, kept as a history (index 0 = newest sample).
    integer     ch0 = 0, ch1 = 0, ch2 = 0;          // event counts seen by the last three clk edges
    reg         a0 = 0, a1 = 0, a2 = 0;              // allcomplete seen by the last three clk edges
    reg  [15:0] k0 = 0, k1 = 0;                      // pad word seen by the last two clk edges
    reg         mn0 = 0, mn1 = 0;
    reg         dk0 = 0, dk1 = 0;
    reg         m_mp3, m_pl, m_ready, m_fell; reg [31:0] m_size;
    initial begin m_mp3 = 0; m_pl = 0; m_ready = 0; m_fell = 0; m_size = 0; end

    // "an event is visible" = the two older samples saw a different number of events (a parity change)
    wire m_ev   = (ch1 % 2) != (ch2 % 2);
    wire m_emp3 = m_ev && (ev_id == 16'd2);
    wire m_epl  = m_ev && (ev_id == 16'd3);
    wire m_rise = a1 && !a2;
    wire m_fall = !a1 && a2;
    wire m_wr   = b_req && b_mmio && b_we && (b_reg == 9'h044);

    always @(posedge clk) begin
        // flags: reset, else set beats clear, else per-bit clear
        if (rst) begin m_mp3 <= 0; m_pl <= 0; end
        else begin
            m_mp3 <= m_emp3 ? 1'b1 : (m_wr && b_wd[0]) ? 1'b0 : m_mp3;
            m_pl  <= m_epl  ? 1'b1 : (m_wr && b_wd[4]) ? 1'b0 : m_pl;
        end
        // slot status: reset, else the MP3 reload restarts the window, else sticky edges
        if (rst)         begin m_ready <= 0; m_fell <= 0; m_size <= 0; end
        else if (m_emp3) begin m_ready <= 0; m_fell <= 0; m_size <= ev_size; end
        else             begin m_ready <= m_ready | m_rise; m_fell <= m_fell | m_fall; end
        ch2 <= ch1; ch1 <= ch0; ch0 <= ev_count;
        a2  <= a1;  a1  <= a0;  a0  <= allc;
        k1  <= k0;  k0  <= cont_key[15:0];
        mn1 <= mn0; mn0 <= in_menu;
        dk1 <= dk0; dk0 <= docked;
    end

    // RTC reference: the first payload that came with a rising rtc_valid; valid must arrive within a few clk.
    reg         rtc_first_seen = 0; reg [31:0] r_ep = 0, r_da = 0, r_ti = 0; reg rtc_prev = 0;
    time        rtc_rise_t = 0;
    always @(posedge clk74) begin
        rtc_prev <= rtc_v;
        if (rtc_v && !rtc_prev && !rtc_first_seen) begin
            rtc_first_seen <= 1; r_ep <= rtc_ep; r_da <= rtc_da; r_ti <= rtc_ti; rtc_rise_t <= $time;
        end
    end

    // ---------------------------------------------------------------- checks ---
    integer errs = 0, ncyc = 0;
    integer c_mp3 = 0, c_pl = 0, c_other = 0, c_col_mp3 = 0, c_col_pl = 0, c_col_ac = 0, c_rise = 0, c_fall = 0,
            c_ack_one = 0, c_rst = 0, c_rtc_ok = 0;
    task automatic chk(input [255:0] name, input [31:0] got, input [31:0] exp);
        if (got !== exp) begin
            errs = errs + 1;
            if (errs <= 10) $display("MISMATCH t=%0t %0s got %h exp %h", $time, name, got, exp);
        end
    endtask
    always @(negedge clk) begin
        ncyc = ncyc + 1;
        chk("key_s1",          h.key_s1,          k1);
        chk("menu_s1",         h.menu_s1,         mn1);
        chk("dock_s1",         h.dock_s1,         dk1);
        chk("mp3_reload_edge", h.mp3_reload_edge, m_emp3);
        chk("pl_reload_edge",  h.pl_reload_edge,  m_epl);
        chk("mp3_reloaded",    h.mp3_reloaded,    m_mp3);
        chk("pl_reloaded",     h.pl_reloaded,     m_pl);
        chk("ac_sync[2]",      h.ac_sync[2],      a2);
        chk("ac_rise",         h.ac_rise,         m_rise);
        chk("ac_fall",         h.ac_fall,         m_fall);
        chk("slot_ready",      h.slot_ready,      m_ready);
        chk("slot_fell",       h.slot_fell,       m_fell);
        chk("slot_size",       h.slot_size,       m_size);
        if (RTC_ENABLE == 0) begin
            chk("rtc_valid_s", h.rtc_valid_s, 0); chk("rtc_epoch_s", h.rtc_epoch_s, 0);
            chk("rtc_date_s",  h.rtc_date_s,  0); chk("rtc_time_s",  h.rtc_time_s,  0);
        end else begin
            if (h.rtc_valid_s) begin
                chk("rtc_epoch_s", h.rtc_epoch_s, r_ep); chk("rtc_date_s", h.rtc_date_s, r_da); chk("rtc_time_s", h.rtc_time_s, r_ti);
                c_rtc_ok = c_rtc_ok + 1;
            end else begin
                chk("rtc_epoch_s(pre)", h.rtc_epoch_s, 0);
                if (rtc_first_seen && ($time - rtc_rise_t) > 150000) chk("rtc_valid_s late", 0, 1);
            end
        end
        // coverage
        if (m_emp3) c_mp3 = c_mp3 + 1;
        if (m_epl)  c_pl  = c_pl + 1;
        if (m_ev && !m_emp3 && !m_epl) c_other = c_other + 1;
        if (m_rise) c_rise = c_rise + 1;
        if (m_fall) c_fall = c_fall + 1;
        if (!rst && m_emp3 && m_wr && b_wd[0]) c_col_mp3 = c_col_mp3 + 1;
        if (!rst && m_epl  && m_wr && b_wd[4]) c_col_pl  = c_col_pl + 1;
        if (!rst && m_emp3 && (m_rise || m_fall)) c_col_ac = c_col_ac + 1;
        if (!rst && m_wr && (b_wd[0] ^ b_wd[4]) && m_mp3 && m_pl) c_ack_one = c_ack_one + 1;
    end

    // -------------------------------------------------------------- stimulus ---
    integer seed, cycles, r;
    initial begin
        if (!$value$plusargs("SEED=%d", seed)) seed = 1;
        if (!$value$plusargs("CYCLES=%d", cycles)) cycles = 200000;
        r = $urandom(seed);
    end

    // clk_74a side: update pulses (ids 2, 3 and others), allcomplete level, pad word, menu, RTC
    reg rtc_sent = 0;
    always @(negedge clk74) begin
        upd <= 0;
        if ($urandom % 40 == 0) begin
            upd <= 1;
            case ($urandom % 5)
                0, 1: upd_id_in <= 16'd2;
                2, 3: upd_id_in <= 16'd3;
                default: upd_id_in <= ($urandom % 2) ? 16'd1 : $urandom;
            endcase
            upd_size_in <= $urandom;
            if ($urandom % 3 == 0) allc <= ~allc;     // allcomplete moving in the same bridge cycle as an update
        end else if ($urandom % 50 == 0) allc <= ~allc;
        if ($urandom % 30 == 0) cont_key <= $urandom;
        if ($urandom % 60 == 0) in_menu <= ~in_menu;
        if ($urandom % 70 == 0) docked <= ~docked;
        // RTC: first payload while the system is likely in reset, later payload changes without a new rise
        if (!rtc_sent && ($urandom % 3000 == 0)) begin
            rtc_ep <= $urandom; rtc_da <= $urandom; rtc_ti <= $urandom; rtc_v <= 1; rtc_sent <= 1;
        end else if (rtc_sent && ($urandom % 2000 == 0)) begin
            rtc_ep <= $urandom; rtc_da <= $urandom; rtc_ti <= $urandom;
        end
    end

    // clk side: R_RELOAD writes (often exactly on an event), other bus traffic, resets
    integer rst_hold = 20;
    always @(negedge clk) begin
        if (rst_hold > 0) begin rst <= 1; rst_hold = rst_hold - 1; end
        else begin
            rst <= 0;
            if ($urandom % 4000 == 0) begin rst_hold = 1 + $urandom % 8; c_rst = c_rst + 1; end
        end
        b_req <= 0; b_mmio <= 0; b_we <= 0;
        // m_ev at this negedge is what the next posedge acts on: write into it half of the time
        if (((m_ev && ($urandom % 2 == 0))) || ($urandom % 12 == 0)) begin
            b_req <= 1; b_mmio <= 1; b_we <= 1; b_reg <= 9'h044;
            case ($urandom % 4)
                0: b_wd <= 32'h0000_0001;
                1: b_wd <= 32'h0000_0010;
                2: b_wd <= 32'h0000_0011;
                default: b_wd <= $urandom & 32'hFFFF_FFEE;   // neither ack bit
            endcase
        end else if ($urandom % 10 == 0) begin
            // near misses: wrong offset, a read, not MMIO, no request
            b_req <= $urandom % 2; b_mmio <= $urandom % 2; b_we <= $urandom % 2;
            b_reg <= ($urandom % 2) ? 9'h144 : ($urandom % 2) ? 9'h040 : 9'h044;
            b_wd  <= 32'h0000_0011;
            if (b_req && b_mmio && b_we) b_reg <= 9'h048;
        end
    end

    initial begin
        wait (ncyc >= cycles);
        $display("cycles %0d: mp3 %0d pl %0d other %0d | ack-on-edge mp3 %0d pl %0d | reload+ac edge %0d | ac rise %0d fall %0d | one-bit acks w/ both set %0d | resets %0d | rtc valid cycles %0d",
                 ncyc, c_mp3, c_pl, c_other, c_col_mp3, c_col_pl, c_col_ac, c_rise, c_fall, c_ack_one, c_rst, c_rtc_ok);
        if (c_mp3 < 50 || c_pl < 50 || c_other < 20 || c_col_mp3 < 10 || c_col_pl < 10 || c_col_ac < 5 || c_ack_one < 10 || c_rst < 5) begin
            $display("FAIL (coverage too low)"); $finish;
        end
        if (RTC_ENABLE != 0 && c_rtc_ok == 0) begin $display("FAIL (RTC never valid)"); $finish; end
        if (errs == 0) $display("PASS"); else $display("FAIL (%0d mismatches)", errs);
        $finish;
    end
endmodule
