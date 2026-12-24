// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The page's side of the exact screen preview (tools/screens/app.c): loads screens.wasm, hands it the files a card would hold, feeds it a demo audio signal and returns 400 x 360 pictures. */
export const KEY = { up: 1, down: 2, left: 4, right: 8, a: 16, b: 32, x: 64, y: 128, l1: 256, r1: 512, select: 16384, start: 32768 };
export const VIEW = { nowplaying: 0, library: 1, settings: 2, equalizer: 5, fullscreen: 6, configure: 7, controls: 9, help: 10, about: 11 };
export const W = 400, H = 360;
const WINDOW_MS = 1024 / 44.1;                       // the spectrum block publishes one window every 1,024 samples

export async function load(wasm) {
  return new Screens(await WebAssembly.instantiate(wasm instanceof WebAssembly.Module ? wasm : await WebAssembly.compile(wasm), {}));
}
/* A repeating demo signal, pure in the window number: 16 band levels, a 256-column scope trace, the peaks and the statistics words in the hardware's own formats. */
export function demo(n) {
  const t = n * WINDOW_MS / 1000, beat = Math.max(0, 1 - (t % 0.5) / 0.5 * 2.2), hat = Math.max(0, 1 - ((t + 0.25) % 0.5) / 0.5 * 5), level = new Uint8Array(16), wave = new Uint32Array(256);
  const noise = (k) => { let s = Math.imul(n * 7919 + k * 104729 + 1, 1664525) + 1013904223 >>> 0; s ^= s >>> 15; s = Math.imul(s, 0x2C1B3C6D) >>> 0; return ((s ^ s >>> 12) >>> 0) / 4294967296; };
  for (let b = 0; b < 16; b++) {
    const low = Math.max(0, 1 - b / 7), sweep = Math.exp(-(((b - (8 + 6 * Math.sin(t * 0.7))) / 2.6) ** 2));
    level[b] = Math.max(0, Math.min(255, Math.round(70 + 150 * beat * low + 100 * sweep + 70 * hat * Math.max(0, (b - 9) / 6) + 30 * (noise(b) - 0.5))));
  }
  const amp = 0.25 + 0.55 * beat, at = (i) => amp * (0.62 * Math.sin(t * 251 + i * 0.049) + 0.28 * Math.sin(t * 97 + i * 0.131 + 1) + 0.1 * Math.sin(t * 611 + i * 0.37)) * 30000;
  for (let i = 0; i < 256; i++) { const a = Math.round(at(i)), b = Math.round(at(i + 0.5)), j = 200 * (noise(40 + i) - 0.5) | 0, lo = Math.min(a, b) - Math.abs(j), hi = Math.max(a, b) + Math.abs(j); wave[i] = ((lo & 0xFFFF) << 16 | hi & 0xFFFF) >>> 0; }
  const l = Math.round(Math.min(32767, amp * (0.96 + 0.08 * Math.sin(t * 1.3)) * 30000)), r = Math.round(Math.min(32767, amp * (0.96 - 0.08 * Math.sin(t * 1.3)) * 30000));
  return { level, wave, l, r, corr: 0.55 + 0.35 * Math.sin(t * 0.9) };
}
export class Screens {
  constructor(instance) { this.x = instance.exports; this.n = 0; this.ms = 0; this.source = demo; this.booted = false; }
  get mem() { return new Uint8Array(this.x.memory.buffer); }
  _text(s) { const p = this.x.scr_text(), b = new TextEncoder().encode(s).slice(0, 127); this.mem.set(b, p); this.mem[p + b.length] = 0; }
  _str(p) { const m = this.mem; let e = p; while (m[e]) e++; return new TextDecoder('latin1').decode(m.slice(p, e)); }
  file(path, bytes) { this._text(path); if (bytes.length > this.x.scr_blob_room()) return false; this.mem.set(bytes, this.x.scr_blob()); return !!this.x.scr_file(bytes.length); }
  /* cover: a TIM1 picture; meters: a tau-packs.bin / tau-meters.bin; presets: { 'tau-presets/<id8>/index.tpi': bytes, ... } */
  boot({ meters, cover, presets } = {}) {
    if (cover) this.file('/cover', cover);
    for (const [p, b] of Object.entries(presets || {})) this.file('/Assets/tau/common/' + p, b);
    if (meters) this.mem.set(meters, this.x.scr_bin());
    const ok = this.x.scr_boot(meters ? meters.length : 0); this.booted = true; return ok === 1;
  }
  _audio(n) {
    const f = this.source(n), p = this.x.scr_audio(), dv = new DataView(this.x.memory.buffer, p), N = 1024;
    for (let b = 0; b < 16; b++) dv.setUint8(b, f.level[b]);
    for (let i = 0; i < 256; i++) dv.setUint32(16 + 4 * i, f.wave[i], true);
    dv.setUint32(1040, (f.r << 16 | f.l) >>> 0, true);
    const rl = f.l * 0.42, rr = f.r * 0.42, w = (i, v) => dv.setUint32(1044 + 4 * i, v >>> 0, true), big = (i, v) => { const q = BigInt(Math.round(v)); w(i, Number(q & 0xFFFFFFFFn)); w(i + 1, Number(q >> 32n & 0xFFFFn)); };
    w(0, 0x53540001); w(1, N); big(2, rl * rl * N); big(4, rr * rr * N); big(6, rl * rr * f.corr * N);
    this.x.scr_window();
  }
  step(ms = 16, keys = 0) {
    this.ms += ms;
    while (this.ms >= WINDOW_MS) { this.ms -= WINDOW_MS; if (!this.x.scr_get(11)) this._audio(this.n++); else { const s = this.source; this.source = () => ({ level: new Uint8Array(16), wave: new Uint32Array(256), l: 0, r: 0, corr: 0 }); this._audio(0); this.source = s; } }
    this.x.scr_step(ms, keys);
  }
  run(ms, keys = 0) { for (let t = 0; t < ms; t += 16) this.step(16, keys); }
  press(keys) { this.run(48, keys); this.run(180); }
  view(v) { this.x.scr_view(v); }
  meter(row) { this.x.scr_meter(row); }
  theme(index, mode, accent) { this.x.scr_theme(index, mode, accent); }
  themes(container) { this.mem.set(container, this.x.scr_assets()); return this.x.scr_themes(container.length); }
  track({ title, artist, album }) { [title, artist, album].forEach((s, i) => { if (s != null) { this._text(s); this.x.scr_track(i); } }); }
  get state() { const g = (i) => this.x.scr_get(i); return { view: g(0), theme: g(1), mode: g(2), accent: g(3), meter: g(4), meters: g(5), font: g(6), fault: g(7), faultPc: g(8), pack: g(9), eq: g(10), paused: !!g(11), binError: g(12), struck: g(13), preset: g(15), presets: g(16) }; }
  meterName(row) { return this._str(this.x.scr_name(row)); }
  pixels() { const p = this.x.scr_pixels(); return new Uint8ClampedArray(this.x.memory.buffer.slice(p, p + W * H * 4)); }
  raw() { const p = this.x.scr_raw(), m = new Uint16Array(this.x.memory.buffer), out = new Uint16Array(W * H); for (let y = 0; y < H; y++) out.set(m.subarray((p >> 1) + y * 512, (p >> 1) + y * 512 + W), y * W); return out; }
}
