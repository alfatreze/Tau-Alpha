// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* lyrics: the lab's twin of LYRICS: the pack's own source (fw2/ui/meter_lyrics.c) compiled to WebAssembly (wasm/lyrics_wasm.c; owner decision D-M15), through the shared adapter _wasm_meter.js.
 * Scaffolded by tools/player2/new_meter.py. sim/test_meter_wasm_golden.py compares its command stream with the native C. */
(function (root) {
  const WM = typeof module !== 'undefined' ? require('./_wasm_meter.js') : root.TauWasmMeter;
  const api = WM.make({ key: 'lyrics', global: 'TauLyricsWasm' });
  if (typeof module !== 'undefined') module.exports = api; else (root.TauMeters = root.TauMeters || {}).lyrics = api;
})(typeof globalThis !== 'undefined' ? globalThis : window);
