// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
    // ------------------------------------------------- clk_74a -> clk crossings ---
    // Everything the bridge domain (clk_74a) tells the CPU passes through here: the pad word and the menu flag,
    // the data-slot update notification (008A), the all-complete level, and the host's wall clock.

    // Controller word and menu flag: plain two-flop synchronisers. The bits are not crossed as a coherent word;
    // a human press lasts millions of cycles, so a bit landing one clock after its neighbour is harmless.
    // Only the low 16 bits of cont_key are read (R_INPUT carries cont1_key[15:0]).
    reg [15:0] key_s0 = 16'd0, key_s1 = 16'd0;
    reg        menu_s0 = 1'b0, menu_s1 = 1'b0;
    reg        dock_s0 = 1'b0, dock_s1 = 1'b0;
    always @(posedge clk) begin
        key_s0  <= cont_key[15:0];
        key_s1  <= key_s0;
        menu_s0 <= in_menu;
        menu_s1 <= menu_s0;
        dock_s0 <= docked;
        dock_s1 <= dock_s0;
    end

    // Data-slot ids the reload logic recognises. They must match the slot ids in data.json and the firmware.
    localparam [15:0] MP3_SLOT_ID = 16'd2;
    localparam [15:0] PL_SLOT_ID  = 16'd3;

    // dataslot_update is a single clk_74a pulse; a pulse can fall between two clk edges, so it becomes a toggle.
    // The id and size are captured in the same clk_74a edge that flips the toggle, so they are already stable
    // when the toggle change reaches clk three flops later and can be read there without their own synchroniser.
    reg        upd_tgl  = 1'b0;
    reg [15:0] upd_id   = 16'd0;
    reg [31:0] upd_size = 32'd0;
    always @(posedge clk_74a) begin
        if (dataslot_update) begin
            upd_tgl  <= ~upd_tgl;
            upd_id   <= dataslot_update_id;
            upd_size <= dataslot_update_size;
        end
    end

    // Three flops: [0] may go metastable, [1] and [2] are settled; a difference between [1] and [2] is one event.
    reg  [2:0] upd_sync = 3'b000;
    always @(posedge clk) upd_sync <= {upd_sync[1:0], upd_tgl};
    wire upd_edge        = upd_sync[2] ^ upd_sync[1];
    wire mp3_reload_edge = upd_edge & (upd_id == MP3_SLOT_ID);
    wire pl_reload_edge  = upd_edge & (upd_id == PL_SLOT_ID);

    // Software acknowledges a reload by writing R_RELOAD: bit 0 clears the MP3 flag, bit 4 the playlist flag.
    // Each flag looks only at its own bit, so acking one never loses the other; a new event in the same cycle
    // as an ack wins, so a reload that arrives while software is acking the previous one is not dropped.
    // R_RELOAD and mmio_reg are declared further down the module (Quartus accepts the forward use). The name and
    // indentation of the wr_reload line matter: sim/make_soc_sim.py hoists those declarations to just above it for Icarus.
    wire wr_reload = d_req & d_is_mmio & dWE & (mmio_reg == R_RELOAD);
    reg  mp3_reloaded = 1'b0;
    reg  pl_reloaded  = 1'b0;
    always @(posedge clk) begin
        if (rst) begin
            mp3_reloaded <= 1'b0;
            pl_reloaded  <= 1'b0;
        end else begin
            if (mp3_reload_edge)                 mp3_reloaded <= 1'b1;
            else if (wr_reload && dDAT_MOSI[0])  mp3_reloaded <= 1'b0;
            if (pl_reload_edge)                  pl_reloaded  <= 1'b1;
            else if (wr_reload && dDAT_MOSI[4])  pl_reloaded  <= 1'b0;
        end
    end

    // dataslot_allcomplete is a level, so a three-flop synchroniser is enough; ac_sync[2] is also read
    // directly as "all complete now" (R_RELOAD bit 2).
    reg  [2:0] ac_sync = 3'b000;
    always @(posedge clk) ac_sync <= {ac_sync[1:0], dataslot_allcomplete};
    wire ac_rise =  ac_sync[1] & ~ac_sync[2];
    wire ac_fall = ~ac_sync[1] &  ac_sync[2];

    // Per-reload slot status: a new MP3 reload starts a fresh observation window (both sticky bits cleared,
    // the size of the new file loaded); within the window a rise / fall of all-complete is remembered until
    // the next reload. The reload takes priority so a stale edge in the same cycle cannot leak into the new window.
    reg        slot_ready = 1'b0;
    reg        slot_fell  = 1'b0;
    reg [31:0] slot_size  = 32'd0;
    always @(posedge clk) begin
        if (rst) begin
            slot_ready <= 1'b0;
            slot_fell  <= 1'b0;
            slot_size  <= 32'd0;
        end else if (mp3_reload_edge) begin
            slot_ready <= 1'b0;
            slot_fell  <= 1'b0;
            slot_size  <= upd_size;
        end else begin
            if (ac_rise) slot_ready <= 1'b1;
            if (ac_fall) slot_fell  <= 1'b1;
        end
    end

    // Wall clock (host command 0x0090). tau_rtc_cdc does its own toggle-and-latch crossing and is deliberately
    // not reset by rst: the host may send the time while the CPU is still held in reset. Without RTC_ENABLE the
    // outputs are constant zero and the module is not built.
    wire        rtc_valid_s;
    wire [31:0] rtc_epoch_s, rtc_date_s, rtc_time_s;
    generate
        if (RTC_ENABLE != 0) begin : g_rtc
            tau_rtc_cdc #(.BUG(BUG_RTC)) u_rtc_cdc (
                .clk_74a          (clk_74a),
                .rtc_valid        (rtc_valid),
                .rtc_epoch_seconds(rtc_epoch_seconds),
                .rtc_date_bcd     (rtc_date_bcd),
                .rtc_time_bcd     (rtc_time_bcd),
                .clk_sys          (clk),
                .valid_sys        (rtc_valid_s),
                .epoch_sys        (rtc_epoch_s),
                .date_sys         (rtc_date_s),
                .time_sys         (rtc_time_s)
            );
        end else begin : g_no_rtc
            assign rtc_valid_s = 1'b0;
            assign rtc_epoch_s = 32'd0;
            assign rtc_date_s  = 32'd0;
            assign rtc_time_s  = 32'd0;
        end
    endgenerate
