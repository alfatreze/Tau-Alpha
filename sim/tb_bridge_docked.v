// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_bridge_docked.v -- host command 00B2 (OS Notify: Docked State) through the real core_bridge_cmd.v (the Icarus copy from sim/make_bridge_sim.py): the flag
// starts at 0, follows parameter bit 0, the command answers "OK" with result 0, and 00B0 (menu state) and 00B2 do not move each other's flag.
`timescale 1ns/1ps
`default_nettype none
module tb_bridge_docked;
    reg clk74 = 0;
    always #6.734 clk74 = ~clk74;
    reg  [31:0] b_addr = 0, b_wdata = 0; reg b_wr = 0, b_rd = 0;
    wire [31:0] b_rdata;
    wire        menu, docked;
    core_bridge_cmd icb (
        .clk(clk74), .reset_n(), .bridge_endian_little(1'b0), .bridge_addr(b_addr), .bridge_rd(b_rd), .bridge_rd_data(b_rdata), .bridge_wr(b_wr), .bridge_wr_data(b_wdata),
        .status_boot_done(1'b1), .status_setup_done(1'b0), .status_running(1'b0),
        .dataslot_requestread(), .dataslot_requestread_id(), .dataslot_requestread_ack(1'b0), .dataslot_requestread_ok(1'b0),
        .dataslot_requestwrite(), .dataslot_requestwrite_id(), .dataslot_requestwrite_size(), .dataslot_requestwrite_ack(1'b0), .dataslot_requestwrite_ok(1'b0),
        .dataslot_update(), .dataslot_update_id(), .dataslot_update_size(), .dataslot_allcomplete(),
        .rtc_epoch_seconds(), .rtc_date_bcd(), .rtc_time_bcd(), .rtc_valid(),
        .savestate_supported(1'b0), .savestate_addr(32'd0), .savestate_size(32'd0), .savestate_maxloadsize(32'd0),
        .osnotify_inmenu(menu), .osnotify_docked(docked), .savestate_start(), .savestate_start_ack(1'b0), .savestate_start_busy(1'b0), .savestate_start_ok(1'b0), .savestate_start_err(1'b0),
        .savestate_load(), .savestate_load_ack(1'b0), .savestate_load_busy(1'b0), .savestate_load_ok(1'b0), .savestate_load_err(1'b0),
        .target_dataslot_read(1'b0), .target_dataslot_write(1'b0), .target_dataslot_flush(1'b0), .target_dataslot_getfile(1'b0), .target_dataslot_openfile(1'b0),
        .target_dataslot_ack(), .target_dataslot_done(), .target_dataslot_err(),
        .target_dataslot_id(16'd0), .target_dataslot_slotoffset(32'd0), .target_dataslot_bridgeaddr(32'd0), .target_dataslot_length(32'd0),
        .target_buffer_param_struct(32'd0), .target_buffer_resp_struct(32'd0),
        .datatable_addr(10'd0), .datatable_wren(1'b0), .datatable_data(32'd0), .datatable_q());

    integer errors = 0;
    task bw(input [31:0] a, input [31:0] d); begin @(posedge clk74); b_addr <= a; b_wdata <= d; b_wr <= 1; @(posedge clk74); b_wr <= 0; end endtask
    task cmd(input [15:0] c, input [31:0] p, input want_menu, input want_dock);
        begin
            bw(32'hF8000020, p); bw(32'hF8000000, {16'h434D, c}); repeat (20) @(posedge clk74);
            @(posedge clk74); b_addr <= 32'hF8000000; b_rd <= 1; @(posedge clk74); b_rd <= 0; repeat (2) @(posedge clk74);
            if (b_rdata !== 32'h4F4B0000) begin $display("FAIL: command %h answered %h", c, b_rdata); errors = errors + 1; end
            if (menu !== want_menu || docked !== want_dock) begin $display("FAIL: after %h(%h) menu %b docked %b, want %b %b", c, p, menu, docked, want_menu, want_dock); errors = errors + 1; end
        end
    endtask
    initial begin
        icb.hstate = 4'd0; icb.host_cmd_start = 1'b0;               // the APF file relies on the FPGA's power-up zero for these two
        repeat (50) @(posedge clk74);
        if (menu !== 1'b0 || docked !== 1'b0) begin $display("FAIL: flags not 0 at start"); errors = errors + 1; end
        cmd(16'h00B2, 32'd1, 1'b0, 1'b1);
        cmd(16'h00B0, 32'd1, 1'b1, 1'b1);
        cmd(16'h00B2, 32'd0, 1'b1, 1'b0);
        cmd(16'h00B0, 32'd0, 1'b0, 1'b0);
        cmd(16'h00B2, 32'hFFFFFFFE, 1'b0, 1'b0);                     // only bit 0 counts
        if (errors == 0) $display("PASSED: tb_bridge_docked"); else $display("FAILED: tb_bridge_docked %0d errors", errors);
        $finish;
    end
    initial begin #2_000_000; $display("FAIL: timeout"); $finish; end
endmodule
