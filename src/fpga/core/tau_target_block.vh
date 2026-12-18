// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// -- Datatable user port and target-command bridge -------------------------------
// core_bridge_cmd holds a 1024-word dual-port RAM (the "datatable"). APF reaches its
// bridge-side port at 0xF8xx2xxx, word addressed (word = bridge_addr[11:2]); the user
// port is free for the core. The SoC drives that user port directly, so firmware can
// place the 0192 openfile parameter struct where APF will fetch it and read back the
// 0190 getfile response struct that APF writes. No synchroniser is used here: the SoC
// holds address and data in registers between MMIO accesses, and firmware never reads
// back a word in the same few cycles it wrote it.
assign datatable_addr = soc_dt_addr;
assign datatable_wren = soc_dt_wren;
assign datatable_data = soc_dt_wdata;

// Bridge addresses of the two structs. Base 0xF8002000 is the datatable at word 0;
// the firmware (fw2/stream/slot.c DT_RESP_W / DT_PARAM_W) reads the response at
// word 64 and writes the parameters at word 128, i.e. base + 4*word.
assign target_buffer_resp_struct  = 32'hF8002100;   // word  64: 0190 response
assign target_buffer_param_struct = 32'hF8002200;   // word 128: 0192 parameters

// tgt_cmd turns a CPU "go" (clk_sys) into one target-command pulse on the bridge
// clock and reports completion back through busy/done/seq/err.
wire tgt_t_read, tgt_t_openfile, tgt_t_getfile, tgt_t_write, tgt_t_flush;

tgt_cmd u_tgt (
    .clk_sys    (clk_sys),
    .rst_sys    (cpu_reset),
    .clk_74a    (clk_74a),
    .go         (soc_tgt_go),
    .cmd_sel    (soc_tgt_cmd_sel),
    .busy       (soc_tgt_busy),
    .done       (soc_tgt_done),
    .seq        (soc_tgt_seq),
    .err        (soc_tgt_err),
    .t_read     (tgt_t_read),
    .t_openfile (tgt_t_openfile),
    .t_getfile  (tgt_t_getfile),
    .t_write    (tgt_t_write),
    .t_flush    (tgt_t_flush),
    .t_ack      (target_dataslot_ack),
    .t_done     (target_dataslot_done),
    .t_err      (target_dataslot_err)
);

// core_top declares the target_dataslot_* inputs of core_bridge_cmd as regs, so they
// are driven from clk_74a registers. The command lines follow tgt_cmd's pulses one
// cycle later (core_bridge_cmd reacts to their rising edge). The parameters are
// copied every cycle from the SoC's registers; firmware sets them before it pulses
// go, and go needs several cycles to cross, so they are settled by the time the
// command line rises and core_bridge_cmd latches them.
always @(posedge clk_74a) begin
    target_dataslot_read       <= tgt_t_read;
    target_dataslot_openfile   <= tgt_t_openfile;
    target_dataslot_getfile    <= tgt_t_getfile;
    target_dataslot_write      <= tgt_t_write;
    target_dataslot_flush      <= tgt_t_flush;
    target_dataslot_id         <= soc_tgt_id;
    target_dataslot_slotoffset <= soc_tgt_slotoffset;
    target_dataslot_bridgeaddr <= soc_tgt_bridgeaddr;
    target_dataslot_length     <= soc_tgt_length;
end
