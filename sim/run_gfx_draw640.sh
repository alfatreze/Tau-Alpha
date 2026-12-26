#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
# The 1,024-word draw engine (tb_tau_gfx_draw640.v): the comparison with today's engine, the picture, and the mutants, up to JOBS at a time (default 4).
set -euo pipefail
cd "$(dirname "$0")/.."
B="${RTL_BUILD_DIR:-build/rtl}/draw640"; mkdir -p "$B"; J="${JOBS:-4}"; IV="${IVERILOG:-iverilog}"; export VVP="${VVP:-vvp}"
C=src/fpga/core; T=tb_tau_gfx_draw640
REST=("$C/tau_scanout.sv" "$C/tau_scanout_wide.sv" "$C/tau_dock_probe.sv" "$C/tau_cdc_gray_ctr.sv" "$C/tau_cdc_gray_bus.sv" "$C/tau_cdc_sync1.sv" "$C/font_rom.v" "$C/font_ram.v")
rm -f "$B"/*.vvp "$B"/*.out
build() { local n=$1 talos=$2; shift 2; "$IV" -g2012 -I$C "$@" -o "$B/$n.vvp" sim/$T.v $C/tau_gfx.sv "$talos" "${REST[@]}" 2> "$B/$n.cc.log" || { cat "$B/$n.cc.log"; exit 1; }; }
build ok_in_place $C/tau_talos.sv -P$T.OX=0 -P$T.SEED=1
build ok_shifted  $C/tau_talos.sv -P$T.OX=500 -P$T.SEED=2
build ok_shifted2 $C/tau_talos.sv -P$T.OX=240 -P$T.SEED=3
build ok_picture  $C/tau_talos.sv -P$T.SCAN=1
mut() { python3 - "$C/tau_talos.sv" "$B/$1.sv" "$2" "$3" <<'P'
import sys
s = open(sys.argv[1]).read(); assert s.count(sys.argv[3]) == 1, ("mutation site", s.count(sys.argv[3]), sys.argv[3]); open(sys.argv[2], "w").write(s.replace(sys.argv[3], sys.argv[4]))
P
  build "$1" "$B/$1.sv" -P$T.NCMD=400; }
mut mut_visible_words "= 20'd360 << SL;" "= 20'd184320;"
mut mut_source_bit19  "{(WIDE_DRAW != 0) && q_fg[3], q_fg[2:0]" "{1'b0, q_fg[2:0]"
mut mut_dest_bit19    "(WIDE_DRAW != 0) && cmd_addr[19]}" "1'b0}"
mut mut_bar_row       "({11'd0, bar_unlit} << SL)" "({11'd0, bar_unlit} << 9)"
mut mut_rrect_mirror  "({11'd0, h - 9'd1 - {5'd0, row}} << SL)" "({11'd0, h - 9'd1 - {5'd0, row}} << 9)"
mut mut_rect_step     "rect_addr + ROW;" "rect_addr + 20'd512;"
build mut_fill_400 $C/tau_talos.sv -P$T.SCAN=1 -P$T.BUG_WIDE_FILL=1
ls "$B"/*.vvp | xargs -P "$J" -I{} sh -c '"$VVP" "{}" > "{}.out" 2>&1 || true'
bad=0
for f in "$B"/*.vvp.out; do n=$(basename "$f" .vvp.out)
  case $n in ok_*) if grep -q "^PASSED" "$f"; then grep "^PASSED" "$f"; else echo "FAILED: $n"; head -12 "$f"; bad=1; fi ;;
             mut_*) if grep -q "^FAILED" "$f"; then echo "mutant killed: $n"; else echo "MUTANT SURVIVED: $n"; bad=1; fi ;; esac; done
[ $bad = 0 ] && echo "test-rtl-gfx-draw640: PASSED"; exit $bad
