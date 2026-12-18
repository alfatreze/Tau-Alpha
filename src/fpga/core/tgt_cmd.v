// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tgt_cmd: issues APF target commands (core -> Pocket) on behalf of the CPU and
// reports their completion.
//
// CONTRACT (derived from the instantiation in core_game.vh, the register map in
// tau_soc.v / fw2/platform/mmio.h, fw2/stream/slot.c and core_bridge_cmd.v)
//
//   Domains: go / cmd_sel / busy / done / seq / err live in clk_sys; the t_*
//   command lines and t_ack / t_done / t_err live in clk_74a (the bridge clock).
//   rst_sys is a synchronous, active-high reset of the clk_sys side only.
//
//   go       one-cycle pulse. Accepted only when busy is low (a go while busy is ignored).
//            The CPU holds the parameter registers (id, offset, address, length) outside this
//            module; they are quasi-static.
//   cmd_sel  latched on an accepted go:
//              0 t_read (0x0180)  1 t_openfile (0x0192)  2 t_getfile (0x0190)
//              3 t_write (0x0184) 4 t_flush (0x0188)     5..7 behave exactly like 0 (read)
//   busy     rises on the clock edge after an accepted go and stays high until the
//            command has completed (cleared in the same edge that seq moves).
//   done     cleared on the same edge that busy rises (by an accepted go); set again at completion.
//   seq      8-bit completion counter, incremented once per completed command.
//            Firmware detects completion by this counter moving.
//   err      3-bit result of the last completed command (bridge's t_err, 0 = ok),
//            updated on the edge that increments seq.
//
//   Bridge side: the selected t_* line is a ONE-clk_74a-period PULSE, raised about three clk_sys
//   cycles after busy rises (toggle crossing) and independent of t_ack. After the pulse the module
//   waits for t_ack, then for t_done (the bridge clears t_done before it raises t_ack and leaves
//   it set afterwards, so a high t_done after the ack means this command finished); if no ack is
//   ever seen, a t_done seen high after having been seen low also completes it. t_err is sampled
//   then, and about three clk_sys cycles later busy falls, done rises, seq increments, err updates.
//
//   Reset: rst_sys clears busy/done/seq/err at once. The clk_74a side is not reset; a completion
//   that arrives while busy is low (reset mid-command) is DROPPED here. (Observed old behaviour
//   was to still set done/seq/err; that is an accident, not contract.)
//
//   Crossings (both directions use a toggle through a three-flop synchroniser,
//   the same idiom as tau_rtc_cdc.sv): cmd_sel is held stable in clk_sys from the
//   accepted go until completion, and the result (err) is held stable in clk_74a
//   from the completion toggle until the next command, so neither multi-bit value
//   is sampled while changing.
//
//   Latencies were matched to observations of the previous implementation, not to a document.
// =============================================================================
`default_nettype none

module tgt_cmd (
    input  wire       clk_sys,
    input  wire       rst_sys,
    input  wire       clk_74a,

    input  wire       go,
    input  wire [2:0] cmd_sel,
    output reg        busy,
    output reg        done,
    output reg  [7:0] seq,
    output reg  [2:0] err,

    output reg        t_read,
    output reg        t_openfile,
    output reg        t_getfile,
    output reg        t_write,
    output reg        t_flush,
    input  wire       t_ack,
    input  wire       t_done,
    input  wire [2:0] t_err
);

    // ------------------------------------------------------------ clk_sys ---
    reg [2:0] sel_q;                 // held from accepted go until completion
    reg       go_tgl  = 1'b0;
    reg [2:0] fin_sync = 3'b000;     // completion toggle from clk_74a
    reg [2:0] err_74;                // written in clk_74a (declared here for use below)
    reg       fin_tgl = 1'b0;        // clk_74a

    wire fin_edge = fin_sync[2] ^ fin_sync[1];

    always @(posedge clk_sys) begin
        fin_sync <= {fin_sync[1:0], fin_tgl};
        if (rst_sys) begin
            busy <= 1'b0;
            done <= 1'b0;
            seq  <= 8'd0;
            err  <= 3'd0;
        end else begin
            if (go && !busy) begin
                sel_q  <= cmd_sel;
                go_tgl <= ~go_tgl;
                busy   <= 1'b1;
                done   <= 1'b0;
            end else if (fin_edge && busy) begin
                busy <= 1'b0;
                done <= 1'b1;
                seq  <= seq + 8'd1;
                err  <= err_74;
            end
        end
    end

    // ------------------------------------------------------------ clk_74a ---
    localparam [1:0] S_IDLE = 2'd0, S_REQ = 2'd1, S_WAIT = 2'd2;

    reg [2:0] go_sync = 3'b000;
    reg [1:0] st      = S_IDLE;
    reg       started;               // t_done seen low since the request began

    initial begin
        busy = 1'b0; done = 1'b0; seq = 8'd0; err = 3'd0;
        t_read = 1'b0; t_openfile = 1'b0; t_getfile = 1'b0; t_write = 1'b0; t_flush = 1'b0;
        err_74 = 3'd0; started = 1'b0; sel_q = 3'd0;
    end

    wire go_edge = go_sync[2] ^ go_sync[1];

    task release_lines;
        begin
            t_read <= 1'b0; t_openfile <= 1'b0; t_getfile <= 1'b0;
            t_write <= 1'b0; t_flush <= 1'b0;
        end
    endtask

    task finish;
        begin
            err_74  <= t_err;
            fin_tgl <= ~fin_tgl;
            st      <= S_IDLE;
        end
    endtask

    always @(posedge clk_74a) begin
        go_sync <= {go_sync[1:0], go_tgl};
        case (st)
        S_IDLE: begin
            if (go_edge) begin
                t_read     <= (sel_q == 3'd0) || (sel_q > 3'd4);
                t_openfile <= (sel_q == 3'd1);
                t_getfile  <= (sel_q == 3'd2);
                t_write    <= (sel_q == 3'd3);
                t_flush    <= (sel_q == 3'd4);
                started    <= 1'b0;
                st         <= S_REQ;
            end
        end
        S_REQ: begin
            release_lines;               // the t_* line is a one-clk_74a-period pulse
            if (!t_done) started <= 1'b1;
            if (t_ack) begin
                st <= S_WAIT;
            end else if (t_done && started) begin
                finish;
            end
        end
        S_WAIT: begin
            if (t_done) finish;
        end
        default: st <= S_IDLE;
        endcase
    end

endmodule
