// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_dbg_port: the debug port of the Diagnostic Build (docs/features/AUTOMATED_POCKET_TESTING_PLAN.md, steps 4 and 5).
// Pure logic, no vendor primitive: `src` is the 32-bit source of an ISSP instance (the Mac writes it with system-console) and `probe` the value
// the ISSP instance reads back, so the module is testable in iverilog. tau_soc wires it behind TAU_DBG_PORT only: a build without the macro is unchanged.
//
//   src[15:0]   pad bits, OR-ed into the real pad while src[16] is 1 (same bit layout as R_INPUT: 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 X, 7 Y, 14 select, 15 start)
//   src[16]     pad override enable (0: the real pad passes through untouched, whatever src[15:0] holds)
//   src[17]     clear: while 1 every counter is held at 0 and `frames` is 0 (write 1, then 0, to start a measurement window)
//
// probe layout (LSB first), all counters free-run from the clear and wrap:
//   [15:0]    keys_out as the CPU sees it (read back to prove an override took effect)
//   [47:16]   cycles     clock cycles since the clear
//   [79:48]   busy_cyc   cycles the window unit was busy (busy_in high)
//   [95:80]   slots      window-unit slots completed since the clear (slots_in minus its value at the clear)
//   [127:96]  under      PCM under-run events since the clear (rising edges of under_in)
//   [128]     override active (src[16] as sampled)
module tau_dbg_port (
    input  wire         clk,
    input  wire         rst,
    input  wire [31:0]  src,
    input  wire [15:0]  keys_in,
    output wire [15:0]  keys_out,
    input  wire         busy_in,
    input  wire [15:0]  slots_in,
    input  wire         under_in,
    output wire [128:0] probe
);
    wire        ovr_en = src[16];
    wire        clr    = src[17];
`ifdef MUT_OVR_IGNORES_ENABLE
    assign keys_out = keys_in | src[15:0];
`elsif MUT_OVR_REPLACES
    assign keys_out = ovr_en ? src[15:0] : keys_in;
`else
    assign keys_out = ovr_en ? (keys_in | src[15:0]) : keys_in;
`endif

    reg [31:0] cycles, busy_cyc, under;
    reg [15:0] slots, slots_base;
    reg        under_d;
    always @(posedge clk) begin
        under_d <= under_in;
        if (rst || clr) begin
            cycles <= 32'd0; busy_cyc <= 32'd0; under <= 32'd0; slots_base <= slots_in; slots <= 16'd0;
        end else begin
            cycles <= cycles + 32'd1;
`ifdef MUT_BUSY_COUNTS_ALWAYS
            busy_cyc <= busy_cyc + 32'd1;
`else
            if (busy_in) busy_cyc <= busy_cyc + 32'd1;
`endif
            slots <= slots_in - slots_base;
`ifdef MUT_UNDER_LEVEL
            if (under_in) under <= under + 32'd1;
`else
            if (under_in && !under_d) under <= under + 32'd1;
`endif
        end
    end
    assign probe = {ovr_en, under, slots, busy_cyc, cycles, keys_out};
endmodule
