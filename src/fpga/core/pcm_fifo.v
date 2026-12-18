// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// pcm_fifo.v -- stereo PCM FIFO with a hardware sample clock (the Tau Alpha audio queue).
//
// CONTRACT (derived from the users of this module: tau_soc.v, tau_gain_stage.sv, tau_pcm_ring.sv, the pcm benches)
//
// Clock: everything is in ONE clock domain (clk, rising edge, synchronous active-high rst). There is no CDC here.
//
// Storage: 2**AW entries of 32 bits. pdata = {right[15:0], left[15:0]}; out_l = pdata[15:0], out_r = pdata[31:16].
//   push   : write pdata at the tail. A push into a full FIFO is silently dropped.
//   level  : number of queued pairs (AW+1 bits, 0 .. 2**AW). empty = (level == 0), full = (level == 2**AW).
//   flush  : empties the FIFO, clears the "primed" state and the sticky underrun flag; a push in the same clock is lost.
//            It does NOT touch the output register (clearing it would click) and does NOT clear the underrun statistics.
//
// Sample clock: a 32-bit phase accumulator adds rate_inc every clk; its carry-out is the output tick (rate_inc / 2**32 ticks per
//   clock, i.e. the file rate times the speed). `sample_tick` is that carry REGISTERED (one clock after the carry, a flop): it is high during the clock at whose END
//   out_l/out_r take their new value (the gain stage and the spectrum bank sample on it). It pulses on every carry, whatever the
//   FIFO state.
//
// Supported rate_inc range: 0 to 32'h4000_0000 (ticks at least 4 clocks apart); above that, back-to-back pops are not specified.
//
// Priming: after reset or a flush the FIFO is "unprimed" and nothing is consumed. It becomes primed when it has reached half
//   full (level >= 2**(AW-1)) and stays primed until the next flush or reset. Draining below half does not unprime it.
//
// At each tick:
//   * primed and not empty (and no flush this clock): one pair is popped into out_l/out_r. `adv` is high for that tick
//     (adv = tick & primed & ~empty & ~flush, for the gain stage's fade counter).
//   * a tick in the same clock as flush leaves the output register unchanged (no pop, no glide).
//   * otherwise (unprimed, or empty): the output register glides to zero instead of holding: x <= (|x| < 128) ? 0 : x - (x >>> 7) (arithmetic
//     shift): the snap tests the CURRENT value, so 128 glides to 127, and 127 shows for one tick before the next glide gives 0. From full scale that takes about 707 ticks.
//
// underrun: sticky flag, set when a tick finds the FIFO empty AFTER priming (waiting to prime is not an underrun); cleared by
//   flush and reset only.
//
// Statistics (free running, cleared by reset only, a flush keeps them): "empty tick" = tick & primed & empty (no flush).
//   under_ticks  : count of empty ticks, saturating at 16'hFFFF.
//   under_events : count of runs of consecutive empty ticks (a run starts at an empty tick that follows a real sample or the
//                  start; a popped sample ends the run), saturating at 15'h7FFF.
//   UBUG (parameter, 0 = real design) selects test mutants: 1 counts unprimed ticks too, 2 counts an event on every empty
//   tick, 3 clears the statistics on flush. They exist so the benches can prove they detect those mistakes.
`timescale 1ns/1ps
`default_nettype none

module pcm_fifo #(
    parameter AW   = 11,
    parameter UBUG = 0
) (
    input  wire               clk,
    input  wire               rst,
    input  wire               flush,
    input  wire               push,
    input  wire        [31:0] pdata,
    output wire               full,
    output wire               empty,
    output wire        [AW:0] level,
    input  wire        [31:0] rate_inc,
    output wire signed [15:0] out_l,
    output wire signed [15:0] out_r,
    output wire               underrun,
    output wire               sample_tick,
    output wire               adv,
    output wire        [14:0] under_events,
    output wire        [15:0] under_ticks
);
    localparam DEPTH = 1 << AW;
    localparam [AW:0] HALF = DEPTH >> 1;

    // ---- queue ---------------------------------------------------------------------------------------------------------
    reg [31:0]   mem [0:DEPTH-1];
    reg [AW-1:0] wr, rd;
    reg [AW:0]   cnt;
    wire [31:0]  head;            // mem[rd], kept one clock ahead so the RAM read is registered
    reg          primed;

    assign level = cnt;
    assign full  = (cnt == DEPTH);
    assign empty = (cnt == 0);

    // ---- sample clock --------------------------------------------------------------------------------------------------
    reg  [31:0] phase;
    wire [32:0] phase_sum = {1'b0, phase} + {1'b0, rate_inc};
    reg         tick_q;
    assign sample_tick = tick_q;
    always @(posedge clk) tick_q <= rst ? 1'b0 : phase_sum[32];

    assign adv = sample_tick & primed & ~empty & ~flush;

    wire push_ok = push & ~full & ~flush;
    wire [AW-1:0] rd_next = flush ? {AW{1'b0}} : (adv ? rd + 1'b1 : rd);

    // The RAM read must be a plain registered read (`head_ram <= mem[rd_next]`) so Quartus maps the queue to block RAM; a mux
    // between the pushed word and the RAM output inside that same clocked statement made it build the 2,048 x 32 queue from
    // 65,000 registers (the first fit of this module). The write-through case is therefore applied after the register: `head`
    // is the RAM output, or the word pushed on the same clock when it was written to the address being read.
    reg [31:0] head_ram, push_q;
    reg        byp_q;
    always @(posedge clk) begin
        if (push_ok) mem[wr] <= pdata;
        head_ram <= mem[rd_next];
        push_q   <= pdata;
        byp_q    <= push_ok && (wr == rd_next);
    end
    assign head = byp_q ? push_q : head_ram;

    always @(posedge clk) begin
        if (rst) begin
            wr <= 0; rd <= 0; cnt <= 0; primed <= 1'b0; phase <= 32'd0;
        end else begin
            phase <= phase_sum[31:0];
            if (flush) begin
                wr <= 0; rd <= 0; cnt <= 0; primed <= 1'b0;
            end else begin
                if (push_ok) wr <= wr + 1'b1;
                rd  <= rd_next;
                cnt <= cnt + {{AW{1'b0}}, push_ok} - {{AW{1'b0}}, adv};
                if (cnt >= HALF) primed <= 1'b1;
            end
        end
    end

    // ---- output register ------------------------------------------------------------------------------------------------
    reg signed [15:0] ol, orr;
    assign out_l = ol;
    assign out_r = orr;

    function signed [15:0] glide(input signed [15:0] x);
        begin
            glide = (x > -16'sd128 && x < 16'sd128) ? 16'sd0 : x - (x >>> 7);
        end
    endfunction

    always @(posedge clk) begin
        if (rst) begin
            ol <= 16'sd0; orr <= 16'sd0;
        end else if (sample_tick && !flush) begin
            if (adv) begin
                ol <= head[15:0]; orr <= head[31:16];
            end else begin
                ol <= glide(ol); orr <= glide(orr);
            end
        end
    end

    // ---- underrun flag and statistics -----------------------------------------------------------------------------------
    wire empty_tick = sample_tick & ~flush & empty & ((UBUG == 1) ? 1'b1 : primed);

    reg        under_q;
    reg        in_run;
    reg [14:0] ev;
    reg [15:0] tk;
    assign underrun     = under_q;
    assign under_events = ev;
    assign under_ticks  = tk;

    always @(posedge clk) begin
        if (rst) begin
            under_q <= 1'b0; in_run <= 1'b0; ev <= 15'd0; tk <= 16'd0;
        end else begin
            if (flush) under_q <= 1'b0;
            else if (sample_tick & primed & empty) under_q <= 1'b1;

            if (UBUG == 3 && flush) begin
                ev <= 15'd0; tk <= 16'd0; in_run <= 1'b0;
            end else begin
                if (adv) in_run <= 1'b0;
                if (empty_tick) begin
                    in_run <= 1'b1;
                    if (tk != 16'hFFFF) tk <= tk + 16'd1;
                    if ((UBUG == 2 || !in_run) && ev != 15'h7FFF) ev <= ev + 15'd1;
                end
            end
        end
    end
endmodule

`default_nettype wire
