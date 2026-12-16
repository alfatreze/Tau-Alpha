# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
# system-console procs for the Tau debug port (tools/dbg/pocket_dbg.py generates the calls). NOT YET RUN ON A POCKET: the ISSP calls follow
# docs/project/JTAG_DEBUG_ACCESS.md section 6.3 (claim_service, never open_service; issp_read_probe_data takes the claimed path positionally).
# Reload the debug-port .sof first (the Pocket menu reload silently replaces a JTAG-loaded bitstream, B-190).
proc dbg_claim {id} {
    foreach p [get_service_paths issp] {
        set c [claim_service issp $p ""]
        set info [issp_get_instance_info $c]
        if {[string match "*$id*" $info]} { return $c }
        close_service issp $c
    }
    error "no ISSP instance $id: is the TAU_DBG_PORT bitstream loaded over JTAG?"
}
proc dbg_write_port {v} { set c [dbg_claim DBGP]; issp_write_source_data $c $v; close_service issp $c }
proc dbg_read_port {}   { set c [dbg_claim DBGP]; set r [issp_read_probe_data $c]; close_service issp $c; return $r }
proc dbg_write_watch {v} { set c [dbg_claim DBGW]; issp_write_source_data $c $v; close_service issp $c }
proc dbg_read_watch {}  { set c [dbg_claim DBGW]; set r [issp_read_probe_data $c]; close_service issp $c; return $r }
