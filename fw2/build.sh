#!/usr/bin/env bash
# Player 2 firmware build: the player. Output: work/diagnostics/player2/tau.rom + tau-cold.bin (the cold image, bound to the ROM by tools/pack_cold.py).
# Usage: bash fw2/build.sh [NAME=value ...]    e.g. fw2/build.sh DIAG=0 MP3V2=0. Options are environment variables; NAME=value arguments set them (they were silently ignored before, so
# `fw2/build.sh DIAG=0` built the Diagnostic Build). Any other argument is an error.
set -euo pipefail
for _a in "$@"; do
    case "$_a" in [A-Z][A-Z0-9_]*=*) export "$_a" ;; *) echo "*** fw2/build.sh: unknown argument '$_a' (options are NAME=value, e.g. DIAG=0) ***" >&2; exit 2 ;; esac
done
FW2="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"; ROOT="$(cd -- "$FW2/.." && pwd)"
BIN="${RISCV_TOOLCHAIN_BIN:-$(python3 "$ROOT/tools/toolchain.py" bin)}" || exit 1      # tools/toolchain.py: the env, this tree, the main checkout (a worktree), PATH (B-985)
GCC="${CC_RISCV:-$BIN/riscv-none-elf-gcc}"; OBJCOPY="${OBJCOPY_RISCV:-$BIN/riscv-none-elf-objcopy}"; SIZE="${SIZE_RISCV:-$BIN/riscv-none-elf-size}"
OUT="${TAU_BUILD_OUT:-$ROOT/work/diagnostics}/player2"; mkdir -p "$OUT"
rm -f "$OUT/fw2.elf" "$OUT/tau.rom"
# One configuration: the player. (The S2-S4 bring-up firmwares -- tone generator, card list walker -- are archived in archive/player2_bringup/; fw2/transport/tone.c stays only as the aout test
# generator of sim/test_p2_aout.py.) Options: FLAC=0 builds without FLAC (the inherited decoder fw/flac.c is retired from Player 2, S9), LPC=0 leaves the FLAC LPC unit off, POLY=0 builds the software MP3 window (A/B only).
SRCS=("$FW2/platform/start.S" "$FW2/platform/platform.c" "$FW2/stream/cold.c" "$FW2/platform/libc_min.c" "$FW2/gfx/gfx.c" "$FW2/gfx/scroll.c" "$FW2/gfx/font.c" "$FW2/generated/font_data.c" "$FW2/gfx/icon.c" "$FW2/generated/icon_data.c" "$FW2/aout/aout.c"
      "$FW2/diagnostics/info_counters.c" "$FW2/diagnostics/sdram_soak.c" "$FW2/diagnostics/soak_hot.c" "$FW2/diagnostics/preset_probe.c" "$FW2/diagnostics/save_probe.c" "$FW2/diagnostics/name_matrix.c" "$FW2/diagnostics/info_page.c" "$FW2/diagnostics/report_record.c" "$FW2/diagnostics/report_page.c" "$FW2/diagnostics/check_page.c" "$FW2/diagnostics/about_page.c" "$FW2/diagnostics/blit_check.c"
      "$FW2/ui/nowplaying.c" "$FW2/ui/browser_view.c" "$FW2/ui/meters.c" "$FW2/ui/meters_settings.c" "$FW2/ui/meterlist_thumb.c" "$FW2/ui/meterlist_view.c" "$FW2/ui/meter_winamp_bars.c" "$FW2/ui/fullscreen_view.c" "$FW2/ui/configure_view.c" "$FW2/ui/xfade.c" "$FW2/ui/theme.c" "$FW2/ui/theme_file.c" "$FW2/ui/appearance.c" "$FW2/ui/settings_view.c" "$FW2/ui/views.c" "$FW2/ui/helios.c" "$FW2/art/art.c" "$FW2/transport/browser.c"
      "$FW2/aout/halcyon.c" "$FW2/ui/halcyon_view.c" "$FW2/ui/controls_view.c" "$FW2/ui/help_view.c" "$FW2/stream/assets.c" "$FW2/stream/packfile.c" "$FW2/stream/slot.c" "$FW2/stream/library.c" "$FW2/stream/skiplist.c" "$FW2/settings/settings.c" "$FW2/transport/mp3play.c" "$FW2/app/main_player.c")
MAINC=""
DEFS=(-DP2_COLD=1 -DP2_MP3PLAY -DP2_LISTPLAY)
INCS=()
LDFLAGS=()
# PACKS=1: loadable meters (a pack in the MPKB section of tau-assets.bin replaces a built-in meter; the built-in stays as the fallback). Reserves a 4 KB scratch under the tag zone (fw2/platform/link.ld).
if [ "${PACKS:-0}" = "1" ]; then TAUMM="$(python3 "$ROOT/tools/tau_mm.py")" || exit 1; DEFS+=(-DP2_PACKS=1 -DMTR_TAU_MM=${TAUMM}u);      # MTR_TAU_MM: the firmware's own major.minor for the meters' tau_min, from core.json (tools/tau_mm.py)
   LDFLAGS+=(-Wl,--defsym=_packs=1); SRCS+=("$FW2/art/mpreset_host.c"); fi
# MP3V2=1 (default 1 since D-C19, 2026-12-10; MP3V2=0 builds the Helix fallback): the MP3 decoder is Mera (fw2/decode/mp3v2/, docs/features/MP3_DECODER_V2_PLAN_2026-11-25.md WP-19) behind the same frame driver
# (fw2/cores/mp3_frames_core.h with P2_MP3V2) instead of Helix; it needs the window unit driver (POLY=1). MP3V2=0 builds the Helix image byte-identically to the
# build before the flag existed (sim/test_p2_mp3v2_build.py compares the hashes).
MP3V2="${MP3V2:-1}"
if [ "$MP3V2" = "1" ]; then
    [ "${POLY:-1}" = "1" ] || { echo "*** MP3V2=1 needs POLY=1 (Mera has no software window) ***" >&2; exit 1; }
    M="$FW2/decode/mp3v2"
    SRCS+=("$M/mp3v2_decode.c" "$M/front_a.c" "$M/front_b.c" "$M/front_c.c" "$M/imdct.c" "$M/dct32.c" "$M/unit_glue.c")
    INCS+=(-I "$FW2/cores"); DEFS+=(-DP2_MP3V2=1 -DMP3V2_COLD_SECTION)      # MP3V2_COLD_SECTION: intensity stereo, init/reset/self-test in the cold image
else
H="$(python3 "$ROOT/tools/helix_tree.py")"      # pristine third_party/libhelix-mp3 + tau.patch + Tau files (tools/helix_tree.py)
SRCS+=("$H/mp3dec.c" "$H/mp3tabs.c" "$H"/real/{bitstream,buffers,dct32,dequant,dqchan,huffman,hufftabs,imdct,polyphase,scalfact,stproc,subband,trigtabs}.c)
INCS+=(-I "$H/pub" -I "$H/real" -I "$FW2/cores")
fi
if [ "${POLY:-1}" = "1" ]; then DEFS+=(-DTAU_POLY_FW=1 -DTAU_POLY_REQUIRED=1); INCS+=(-I "$ROOT/fw"); SRCS+=("$FW2/decode/poly_hw.c"); fi
if [ "${FLAC:-1}" = "1" ]; then
    DEFS+=(-DP2_FLAC=1 -DP2_FLAC2=1); SRCS+=("$FW2/decode/flac2_unit.c")
    if [ "${LPC:-1}" = "1" ]; then DEFS+=(-DTAU_LPC_FW=1); SRCS+=("$FW2/decode/lpc_hw.c"); INCS+=(-I "$ROOT/fw"); fi
fi
# DIAG=1 (default): the Diagnostic Build (every counter, the Check, the raw Info page, Settings > Diagnostics). DIAG=0: the normal build (the About page, the support Report from the support set of counters,
# no Check and no raw counter table: docs/DECISIONS.md D-U01/D-U02, docs/features/ABOUT_PAGE_SPEC.md). The pieces left out are listed in fw2/diag_features.json and checked by sim/test_p2_diag_split.py.
DIAG="${DIAG:-1}"
if [ "$DIAG" = "0" ]; then
    FILTERED=(); for s in "${SRCS[@]}"; do case "$s" in */diagnostics/check_page.c|*/diagnostics/blit_check.c|*/diagnostics/info_page.c|*/diagnostics/sdram_soak.c|*/diagnostics/soak_hot.c|*/diagnostics/preset_probe.c|*/diagnostics/save_probe.c|*/diagnostics/name_matrix.c) ;; *) FILTERED+=("$s");; esac; done
    SRCS=("${FILTERED[@]}"); DEFS+=(-DP2_DIAG=0)
else DEFS+=(-DP2_DIAG=1); fi
# SAVE_PROBE=1 (default 0): the S1 spike's boot self-test of the save slot (fw2/diagnostics/save_probe.c). It overwrites the whole save RAM, so it must NEVER run in a package whose slot 11 is the real settings file (W2 S2).
SAVE_PROBE="${SAVE_PROBE:-0}"; DEFS+=(-DP2_SAVE_PROBE="$SAVE_PROBE")
# Every source is compiled to its own object (OUT/obj/<name>.o): fw2/platform/link.ld puts the cold objects (UI, diagnostics, art, library, settings) in the PSRAM cold image BY FILE NAME.
OBJ="$OUT/obj"; rm -rf "$OBJ"; mkdir -p "$OBJ"; : > "$OUT/build.log"; OBJS=()
CFLAGS=(-march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostartfiles -nostdlib -ffunction-sections -fdata-sections -Wall -Wextra -Wno-unused-parameter)
for src in "${SRCS[@]}"; do
    o="$OBJ/$(basename "${src%.*}").o"
    [ ! -e "$o" ] || { echo "*** two sources with the same file name: $src ***" >&2; exit 1; }
    "$GCC" ${DEFS[@]+"${DEFS[@]}"} ${INCS[@]+"${INCS[@]}"} "${CFLAGS[@]}" -c "$src" -o "$o" 2>> "$OUT/build.log" || { grep -v "LOAD segment with RWX" "$OUT/build.log" >&2; echo "*** Player 2 COMPILE FAILED ***" >&2; exit 1; }
    OBJS+=("$o")
done
"$GCC" "${CFLAGS[@]}" -Wl,--gc-sections ${LDFLAGS[@]+"${LDFLAGS[@]}"} -T "$FW2/platform/link.ld" -o "$OUT/fw2.elf" "${OBJS[@]}" -lgcc 2>> "$OUT/build.log" || { grep -v "LOAD segment with RWX" "$OUT/build.log" >&2; echo "*** Player 2 COMPILE FAILED ***" >&2; exit 1; }
grep -v "LOAD segment with RWX" "$OUT/build.log" >&2 || true
"$SIZE" "$OUT/fw2.elf"
# the entry point and the hot loop must be in hot RAM: a link.ld pattern that is too greedy (it once took start.o) would otherwise only show as a black screen
NM="${BIN}/riscv-none-elf-nm"
for sym in _start main; do
    ad="$("$NM" "$OUT/fw2.elf" | awk -v s="$sym" '$3 == s { print $1 }')"
    case "$ad" in 000*) ;; *) echo "*** $sym is at 0x$ad, not in hot RAM: check the cold object patterns in fw2/platform/link.ld ***" >&2; exit 1 ;; esac
done
[ "$("$NM" "$OUT/fw2.elf" | awk '$3 == "_start" { print $1 }')" = "00000000" ] || { echo "*** _start is not at address 0 ***" >&2; exit 1; }
"$OBJCOPY" -O binary -R .cold_data -R .cold_text "$OUT/fw2.elf" "$OUT/tau.rom"; chmod 0644 "$OUT/tau.rom"      # the cold sections are not part of the ROM image
if true; then python3 "$ROOT/tools/pack_cold.py" pack "$OUT/fw2.elf" "$OUT" --rom "$OUT/tau.rom"; else cp "$ROOT/dist/Assets/tau/alfatreze.TAU/tau-cold.bin" "$OUT/tau-cold.bin" 2>/dev/null || cp "$ROOT/dist/Assets/tau/common/tau-cold.bin" "$OUT/tau-cold.bin" 2>/dev/null || : > "$OUT/tau-cold.bin"; fi
python3 - <<PY
import os
n = os.path.getsize("$OUT/tau.rom"); print("tau.rom: %d bytes" % n)
PY
echo "built [player2] -> $OUT/tau.rom"
