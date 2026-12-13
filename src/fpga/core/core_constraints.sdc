#
# user core constraints
#
# put your clock groups in here as well as any net assignments
#
# Tau Alpha. Structure from Analogue's openFPGA core template (open-fpga/core-template,
# commit da3a021b). The clocks clk_74a, clk_74b and bridge_spiclk are created, and the
# PLL clocks derived, by apf/apf_constraints.sdc, which reads this file afterwards.
#
# Instance names (apf_top.v instantiates core_top as "ic"; core_top includes core_game.vh):
#   ic|mp1  mf_pllbase      -> mf_pllbase_inst (mf_pllbase_0002) -> altera_pll_i
#           general[0] clk_sys, general[1] clk_vid, general[2] clk_vid_90, general[3] clk_sdram (100 MHz)
#   ic|mp2  mf_pllbase_mclk -> altera_pll_i (no wrapper level)
#           general[0] clk_audio_mclk (12.288 MHz I2S MCLK)
#

set_clock_groups -asynchronous \
 -group { bridge_spiclk } \
 -group { clk_74a } \
 -group { clk_74b } \
 -group { ic|mp1|mf_pllbase_inst|altera_pll_i|general[0].gpll~PLL_OUTPUT_COUNTER|divclk } \
 -group { ic|mp1|mf_pllbase_inst|altera_pll_i|general[1].gpll~PLL_OUTPUT_COUNTER|divclk } \
 -group { ic|mp1|mf_pllbase_inst|altera_pll_i|general[2].gpll~PLL_OUTPUT_COUNTER|divclk } \
 -group { ic|mp1|mf_pllbase_inst|altera_pll_i|general[3].gpll~PLL_OUTPUT_COUNTER|divclk } \
 -group { ic|mp2|altera_pll_i|general[0].gpll~PLL_OUTPUT_COUNTER|divclk }

#
# SDRAM interface (tau_sdram_phy under ic|u_sdram_sched_a; the pin registers and the
# FAST_* assignments are in ap_core.qsf). Figures: docs/features/SDRAM_CONTROLLER_CONTRACT.md
# section 1, the same set as tools/sdram_probe/sdram_probe.sdc and tools/sdram_sta_probe.tcl.
#

# dram_clk is the inverse of clk_sdram (ALTDDIO_OUT, datain_h 0 / datain_l 1)
create_generated_clock -name sdram_clk_pin -source [get_pins {ic|mp1|mf_pllbase_inst|altera_pll_i|general[3].gpll~PLL_OUTPUT_COUNTER|divclk}] -invert [get_ports {dram_clk}]

# outputs: -max = tSU + 0.3 ns board margin, -min = -(tH + 0.3 ns)
#   address, bank, CKE   tSU 1.5 / tH 1.0
#   command, DQM         tSU 1.5 / tH 1.5
#   data                 tSU 1.5 / tH 1.0
set_output_delay -clock sdram_clk_pin -max 1.8  [get_ports {dram_a[*] dram_ba[*] dram_cke}]
set_output_delay -clock sdram_clk_pin -min -1.3 [get_ports {dram_a[*] dram_ba[*] dram_cke}]
set_output_delay -clock sdram_clk_pin -max 1.8  [get_ports {dram_dqm[*] dram_cas_n dram_ras_n dram_we_n}]
set_output_delay -clock sdram_clk_pin -min -1.8 [get_ports {dram_dqm[*] dram_cas_n dram_ras_n dram_we_n}]
set_output_delay -clock sdram_clk_pin -max 1.8  [get_ports {dram_dq[*]}]
set_output_delay -clock sdram_clk_pin -min -1.3 [get_ports {dram_dq[*]}]

# read data (CL2): tAC 8.0 ns, tOH 1.8 ns
set_input_delay -clock sdram_clk_pin -max 8.0 [get_ports {dram_dq[*]}]
set_input_delay -clock sdram_clk_pin -min 1.8 [get_ports {dram_dq[*]}]

# The PHY captures read data on the rising clk_sdram edge two cycles after the launching
# edge (CAP_MODE RISE), one period later than the default relation: setup 2 / hold 1.
# Fitted names carry the generate-block prefix (u_cap|g_rise.cap_r[n]; the CALIBRATE
# capture is u_cap|cap_r[n]). A pattern that matches nothing would silently drop the
# multicycle, so the match count is reported.
set cap_rise_regs [get_registers -nowarn {*u_cap|g_rise.cap_r[*] *u_cap|cap_r[*]}]
if {[get_collection_size $cap_rise_regs] == 0} {
    post_message -type critical_warning "core_constraints.sdc: no capture register matched: the read-capture multicycle is NOT applied"
} else {
    post_message -type info "core_constraints.sdc: read-capture multicycle applied to [get_collection_size $cap_rise_regs] registers"
}
set_multicycle_path -setup 2 -end -from [get_clocks sdram_clk_pin] -to $cap_rise_regs
set_multicycle_path -hold  1 -end -from [get_clocks sdram_clk_pin] -to $cap_rise_regs
