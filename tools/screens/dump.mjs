// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Renders the states of sim/test_screens_preview.py: node dump.mjs OUT_DIR PACKS_BIN [METER_BIN ...] writes raw RGBA pictures, and one JSON line per extra meter bin. */
import fs from 'node:fs';
import { load, KEY, VIEW } from './screens.mjs';
const [out, packs, ...extra] = process.argv.slice(2), wasm = await WebAssembly.compile(fs.readFileSync(new URL('./out/screens.wasm', import.meta.url))), meters = fs.readFileSync(packs);
const start = async (m = meters) => { const s = await load(wasm); if (!s.boot({ meters: m })) throw new Error('the meter bin was refused: ' + s.state.binError); s.run(100); return s; };
const save = (s, n) => fs.writeFileSync(`${out}/${n}.rgba`, s.pixels());
let s = await start(); s.press(KEY.start); s.press(KEY.down); save(s, 'menu'); s.press(KEY.a); save(s, 'meters_dark');
s = await start(); s.meter(1); s.theme(0, 1, 1); s.run(100); s.press(KEY.start); s.press(KEY.down); s.press(KEY.a); save(s, 'meters_light');
s = await start(); s.view(VIEW.configure); s.run(200); save(s, 'configure_bars');
s = await start(); s.track({ title: 'Uoon I', artist: 'Alva Noto + Ryuichi Sakamoto', album: 'Vrioon' }); s.x.scr_place(28100, 0, 0, 79, 94); s.step(16); save(s, 'nowplaying_text');
s = await start(); s.x.scr_place(14900, 278000, 0, 13, 94); s.step(16); save(s, 'nowplaying_foot');
for (const f of [packs, ...extra]) {
  const m = await start(fs.readFileSync(f)), rows = [];
  for (let r = 0; r < m.state.meters; r++) { m.view(VIEW.nowplaying); m.meter(r); m.run(1500); m.view(VIEW.fullscreen); m.run(1500); const st = m.state; rows.push({ name: m.meterName(r), shown: st.meter === r, fault: st.fault, struck: st.struck }); if (f !== packs) save(m, 'extra_' + r); }
  console.log(JSON.stringify({ file: f, rows }));
}
{ const s = await start(), n = s.x.scr_theme_count(), broken = [];
  for (let t = 0; t < n; t++) for (const m of [0, 1]) { s.theme(t, m, 0); s.run(700); const r = s.raw(), bg = s.x.scr_role(1); for (let y = 140; y < 320; y++) if (r[y * 400 + 4] !== bg || r[y * 400 + 395] !== bg) { broken.push(`${t}/${m}`); break; } }
  console.log(JSON.stringify({ themes: n, broken })); }
