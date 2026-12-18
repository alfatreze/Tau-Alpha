// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// -- Persistent settings words (interact.json "persist" variables) --------------
// 32 words of 32 bits. APF writes them over the bridge at 0x20000000 + 4*i (index
// bridge_addr[6:2]) when the core starts, reads them back from the same addresses to
// save them, and the CPU reads and updates them through soc_set_*.
//
// The array is kept in logic cells: both read ports are asynchronous (the bridge
// read mux in core_top and the SoC's MMIO read path are combinational) and a third
// write source shares it, which an M10K could not provide.
(* ramstyle = "logic" *) reg [31:0] set_reg [0:31];

// CPU side (clk_sys): capture the index and data of each write and flip a toggle.
// The captured copy stays put until the next CPU write, so firmware may move
// soc_set_idx (for a read) straight after writing without disturbing the transfer.
reg [4:0]  set_cpu_idx  = 5'd0;
reg [31:0] set_cpu_data = 32'd0;
reg        set_cpu_tgl  = 1'b0;

always @(posedge clk_sys) begin
    if (soc_set_wr) begin
        set_cpu_idx  <= soc_set_idx;
        set_cpu_data <= soc_set_wdata;
        set_cpu_tgl  <= ~set_cpu_tgl;
    end
end

// Bridge side (clk_74a): three-flop toggle synchroniser; a change between the last
// two flops commits the captured CPU word. When a bridge write falls in the same
// cycle the CPU write wins and the bridge write is dropped (APF rewrites every word
// each frame, so it is simply sent again; a lost CPU write would be lost for good).
reg [2:0] set_cpu_sync = 3'b000;
wire      set_cpu_apply = set_cpu_sync[2] ^ set_cpu_sync[1];
wire      set_br_hit    = bridge_wr && (bridge_addr[31:28] == 4'h2);

always @(posedge clk_74a) begin
    set_cpu_sync <= {set_cpu_sync[1:0], set_cpu_tgl};
    if (set_cpu_apply)
        set_reg[set_cpu_idx] <= set_cpu_data;
    else if (set_br_hit)
        set_reg[bridge_addr[6:2]] <= bridge_wr_data;
end

// Reads are combinational on both sides.
assign set_bridge_rd_data = set_reg[bridge_addr[6:2]];
assign soc_set_rdata      = set_reg[soc_set_idx];
