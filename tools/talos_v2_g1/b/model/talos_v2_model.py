#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Talos engine v2: behavioural reference model of contract v0.2 (G1 cold rebuild, author B). MIT licence.

Written from docs/specs/features/talos/TALOS_ENGINE_V2_CONTRACT.md alone (plus the public SDK artefacts it names). Python 3,
standard library only. Transaction level: one "step" is one unit of engine work (a dispatch, one memory request of a
command, one fill line, or a retirement); there is no cycle timing. Where the contract is silent the choice made is
marked "CHOICE" and listed in REPORT.md.

API (small on purpose)
----------------------
    p   = elaborate(params_dict)            # full, validated parameter dict; ElaborationError on an illegal set
    m   = TalosV2(params_dict=None, decode_bits=None, mutants=())
    # memory image (2^25 words; untouched words hold the plan's pattern (k*0x9E37 + 0x1234) mod 2^16)
    m.mem.load(regions) / m.mem.read(a) / m.mem.write(a, v) / m.mem.crc32() / m.mem.dump(a, n)
    # memories and inputs that are not commands
    m.load_clut(list256); m.load_font(words, base=0); m.load_font_rom(words); m.load_corners(list16)
    m.set_mem_ready(bool)                   # p0_available & sdram_init_complete
    m.set_text_light(v); m.set_dbuf_cpu(v); m.set_view_en(v); m.set_late_lines(n)
    m.flip_request(); m.vblank(); m.fill_request(line)
    # CPU side (the SoC registers of 2.2, byte offsets of the MMIO page)
    m.mmio_write(off, val); m.mmio_read(off)
    # the engine command port (section 2.1): returns True when accepted
    m.push(op, addr=0, w=0, h=0, fg=0, bg=0, glyph=0, sx=0, sy=0, glyph_hi=0, subop=0, rev=0)
    # time
    m.step(n=1); m.run(max_steps); m.wait_idle(); m.tick_sys(n)
    m.reset()        # engine reset (port `reset`); m.cpu_reset(): CPU/SoC command registers only
    # observation
    m.status() -> dict(idle, fence, free, ovf, full, caps, fill_seen, fill_done_line, fill_done_count, disp, pending,
                       view_active, pushes, retired)
    m.lb, m.vlb (line buffers, dict addr->word), m.fill_reports (lines in report order),
    m.reqs (request log: (kind, addr, length, is_fill, cmd_seq)), m.writes (set of word addresses written by commands),
    m.violations (protocol monitor findings; must stay empty)

Mutants (`mutants=`) are the model's own test hooks (red-then-green); they are never set for vector generation.
"""
import zlib

MASK16 = 0xFFFF
MASK19 = (1 << 19) - 1
MASK25 = (1 << 25) - 1
MEM_WORDS = 1 << 25
BUF1 = 1 << 20                 # buffer 1 offset, 1,048,576 words
DBUF_LIMIT = 184320            # 360 * 512: rows below it are visible-frame rows
QUEUE_SLOTS = 255
FONT_WORDS = 6112
FONT_ROM_WORDS = 3040

OP_RUN, OP_RECT, OP_CHAR, OP_COPY, OP_BLIT, OP_BAR, OP_SBLIT, OP_CBLIT, OP_RRECT, OP_FENCE = range(10)
OP_CORNERS, OP_DSBLIT, OP_ESC = 10, 11, 15
OP_NAMES = {0: "RUN", 1: "RECT", 2: "CHAR", 3: "COPY", 4: "BLIT", 5: "BAR", 6: "SBLIT", 7: "CBLIT", 8: "RRECT",
            9: "FENCE", 10: "CORNERS", 11: "DSBLIT", 12: "RSV12", 13: "RSV13", 14: "RSV14", 15: "ESC"}

TEXT_W_DARK_V02 = (0, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16)
TEXT_W_LIGHT_V02 = (0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16)

# MMIO offsets (2.2)
R_FB_ADDR, R_FB_SIZE, R_FB_COLOR, R_FB_GO, R_FB_STALL = 0x048, 0x04C, 0x050, 0x054, 0x058
R_BLT_IDX, R_BLT_DATA, R_CLUT_IDX, R_CLUT_DATA, R_RC_IDX, R_RC_DATA = 0x0C0, 0x0C4, 0x0C8, 0x0CC, 0x0D4, 0x0D8
R_TEXT_MODE, R_DBUF_CPU, R_DBUF_DISP = 0x114, 0x118, 0x11C
R_FONT_CTRL, R_FONT_IDX, R_FONT_DATA = 0x1A0, 0x1A4, 0x1A8
R_GFX_FENCE, R_GFX_STATUS, R_GFX_COUNTS, R_SDA_SEL, R_SDA_VAL = 0x1B8, 0x1BC, 0x1C0, 0x1D4, 0x1D8
R_VID_MODE, R_VIEW_BASE, R_VIEW_STRIDE, R_VIEW_CAPS, R_VIEW_CTRL = 0x280, 0x284, 0x288, 0x28C, 0x290

DEFAULT_PARAMS = {
    "BLIT_BLEND_ENABLE": 0, "DBUF_ENABLE": 0, "FONT_RAM_ENABLE": 0, "FILL_WORDS": 400, "CBLIT_BURST": 1,
    "FEAT_CORNERS": 0, "FEAT_DSBLIT": 0, "FEAT_ESC": 0, "FEAT_WIDE": 0, "FEAT_OVERLAP": 0,
    "VIEW_ENABLE": 0, "VIEW_DBL_EN": 0, "VIEW_LINE_WORDS": 1200,
    "TEXT_W_DARK": list(TEXT_W_DARK_V02), "TEXT_W_LIGHT": list(TEXT_W_LIGHT_V02),
}
_BASE3 = {"BLIT_BLEND_ENABLE": 1, "DBUF_ENABLE": 1, "FONT_RAM_ENABLE": 1}
NAMED_SETS = {
    "ALL_DEFAULTS": {},
    "TAU": dict(_BASE3),
    "V": dict(_BASE3),
    "GALLERY": dict(_BASE3, FEAT_CORNERS=1, FEAT_DSBLIT=1, VIEW_ENABLE=1, VIEW_DBL_EN=1),
}
BINARY = ("BLIT_BLEND_ENABLE", "DBUF_ENABLE", "FONT_RAM_ENABLE", "FEAT_CORNERS", "FEAT_DSBLIT", "FEAT_ESC",
          "FEAT_WIDE", "FEAT_OVERLAP", "VIEW_ENABLE", "VIEW_DBL_EN")


class ElaborationError(Exception):
    pass


def elaborate(params=None):
    """Full parameter dict with the elaboration rules of 1.3 applied (C-PAR-1..3)."""
    p = dict(DEFAULT_PARAMS)
    for k, v in (params or {}).items():
        if k not in p:
            raise ElaborationError("unknown parameter " + k)
        p[k] = v
    for k in BINARY:
        if p[k] not in (0, 1):
            raise ElaborationError("%s must be 0 or 1" % k)
    if p["FILL_WORDS"] not in (400, 512):
        raise ElaborationError("FILL_WORDS must be 400 or 512")
    if not isinstance(p["CBLIT_BURST"], int) or p["CBLIT_BURST"] < 0:      # C-PAR-1: accepted, no effect
        raise ElaborationError("CBLIT_BURST must be a non-negative integer")
    if p["VIEW_DBL_EN"] and not p["VIEW_ENABLE"]:
        raise ElaborationError("VIEW_DBL_EN requires VIEW_ENABLE")
    if p["VIEW_ENABLE"]:                                                    # C-PAR-2
        lw = p["VIEW_LINE_WORDS"]
        if p["FILL_WORDS"] != 400:
            raise ElaborationError("VIEW_ENABLE needs FILL_WORDS 400")
        if not isinstance(lw, int) or lw <= 0 or lw % p["FILL_WORDS"] or lw > 2048:
            raise ElaborationError("VIEW_LINE_WORDS must be a positive multiple of FILL_WORDS, at most 2048")
    for k in ("TEXT_W_DARK", "TEXT_W_LIGHT"):                               # C-PAR-3
        t = list(p[k])
        if len(t) != 16 or any((not isinstance(x, int)) or x < 0 or x > 16 for x in t):
            raise ElaborationError("%s: 16 entries in 0..16" % k)
        p[k] = t
    return p


def caps_of(p, mutants=()):
    """gfx_caps[7:0] (bit 0 = R_GFX_STATUS bit 17); bit 7 (status 24) = cmd_rev honoured, 1 in every v2 build."""
    c = (p["FEAT_CORNERS"] | p["FEAT_DSBLIT"] << 1 | p["FEAT_ESC"] << 2 | p["VIEW_ENABLE"] << 3
         | p["VIEW_DBL_EN"] << 4 | p["FEAT_WIDE"] << 5 | p["FEAT_OVERLAP"] << 6 | 1 << 7)
    if "M31_caps_wrong" in mutants:
        c = (c & ~3) | ((c & 1) << 1) | ((c >> 1) & 1)
    return c


def pattern_word(k):
    return (k * 0x9E37 + 0x1234) & MASK16


_PATTERN_BLOCK = None


def _pattern_block_bytes():
    global _PATTERN_BLOCK
    if _PATTERN_BLOCK is None:
        b = bytearray(2 * 65536)
        for k in range(65536):
            v = pattern_word(k)
            b[2 * k] = v & 0xFF
            b[2 * k + 1] = v >> 8
        _PATTERN_BLOCK = bytes(b)
    return _PATTERN_BLOCK


class Memory:
    """The 2^25-word SDRAM as a sparse overlay on the plan's pattern."""

    def __init__(self):
        self.over = {}

    def read(self, a):
        a &= MASK25
        v = self.over.get(a)
        return pattern_word(a) if v is None else v

    def write(self, a, v):
        self.over[a & MASK25] = v & MASK16

    def load(self, regions):
        for addr, words in regions:
            for i, v in enumerate(expand_words(words)):
                self.write(addr + i, v)

    def dump(self, a, n):
        return [self.read(a + i) for i in range(n)]

    def crc32(self):
        """zlib CRC-32 over all 2^25 words, ascending, each word low byte first (plan 2.1 (e))."""
        blocks = {}
        for a, v in self.over.items():
            blocks.setdefault(a >> 16, []).append((a & 0xFFFF, v))
        pat = _pattern_block_bytes()
        crc = 0
        for blk in range(MEM_WORDS >> 16):
            if blk in blocks:
                b = bytearray(pat)
                for off, v in blocks[blk]:
                    b[2 * off] = v & 0xFF
                    b[2 * off + 1] = v >> 8
                crc = zlib.crc32(b, crc)
            else:
                crc = zlib.crc32(pat, crc)
        return crc & 0xFFFFFFFF


def expand_words(words):
    """A region payload: a list of words, or {"const": v, "n": len}, or a list mixing ints and such dicts."""
    if isinstance(words, dict):
        return [words["const"]] * words["n"]
    out = []
    for w in words:
        if isinstance(w, dict):
            out.extend([w["const"]] * w["n"])
        else:
            out.append(w)
    return out


def chan_split(v):
    return (v >> 11) & 31, (v >> 5) & 63, v & 31


def chan_join(r, g, b):
    return (r << 11) | (g << 5) | b


def text_mix(fg, bg, wt, mutants=()):
    """C-CHAR-3: each 5/6/5 field mixed on its own value, floor((f*wt + b*(16-wt))/16)."""
    out = []
    for f, b in zip(chan_split(fg), chan_split(bg)):
        num = f * wt + b * (16 - wt)
        out.append((num + 8) // 16 if "M5_mix_round" in mutants else num // 16)
    return chan_join(*out)


def blend_word(f, b, mode, alpha, mutants=()):
    """C-BLIT-3 / C-BLIT-4: source f over destination b, per channel."""
    out = []
    for fc, bc, m in zip(chan_split(f), chan_split(b), (31, 63, 31)):
        if mode == 0:
            if "M6_blend255" in mutants:
                v = (fc * alpha + bc * (255 - alpha)) // 255
            else:
                v = (fc * alpha + bc * (256 - alpha)) // 256
        elif mode == 1:
            v = (bc + fc) // 2
        elif mode == 2:
            v = min(m, bc + fc)
        elif mode == 3:
            v = bc - fc if fc <= bc else 0
        else:                                   # 4 and 5..7
            v = min(m, bc + fc // 4)
        out.append(v)
    return chan_join(*out)


CHAR_SCALE = {0: (1, 1, 16), 1: (2, 3, 24), 2: (1, 2, 32), 3: (1, 3, 48)}       # (num, den, extent)
SBLIT_RATIO = {0: (1, 1), 1: (2, 3), 2: (1, 2), 3: (1, 3)}
DSBLIT_RATIO = {0: (3, 4), 1: (2, 3), 2: (1, 2), 3: (1, 3)}


def glyph_index(code, font_ram, mutants=()):
    """C-CHAR-1. `code` is the 8-bit {glyph_hi[0], glyph[6:0]} with the RAM, glyph[6:0] with the ROM."""
    if font_ram:
        c = code & (0x7F if "M3_glyph_no_bit7" in mutants else 0xFF)
        if 0x20 <= c <= 0x7E:
            return c - 0x20
        if c >= 0xA0:
            return c - 0xA0 + 95
        return 0
    c = code & 0x7F
    return c - 0x20 if 0x20 <= c <= 0x7E else 0


class Cmd:
    __slots__ = ("op", "addr", "w", "h", "fg", "bg", "glyph", "sx", "sy", "glyph_hi", "subop", "rev", "seq")

    def __init__(self, op, addr, w, h, fg, bg, glyph, sx, sy, glyph_hi, subop, rev, seq):
        self.op, self.addr, self.w, self.h = op & 15, addr & MASK19, w & 511, h & 511
        self.fg, self.bg, self.glyph, self.sx, self.sy = fg & MASK16, bg & MASK16, glyph & 127, sx & 3, sy & 3
        self.glyph_hi, self.subop, self.rev, self.seq = glyph_hi & 3, subop & 63, rev & 1, seq


class TalosV2:
    def __init__(self, params=None, decode_bits=None, mutants=()):
        self.p = elaborate(params)
        self.mutants = frozenset(mutants)
        if decode_bits is None:
            decode_bits = 10 if self.p["VIEW_ENABLE"] else 9
        if decode_bits not in (9, 10):
            raise ElaborationError("decode_bits must be 9 or 10")
        if self.p["VIEW_ENABLE"] and decode_bits != 10:
            raise ElaborationError("a VIEW build needs the 10-bit decode (C-IF-5)")
        self.decode_bits = decode_bits
        self.caps = caps_of(self.p, self.mutants)
        self.mem = Memory()
        # memories (not cleared by any reset, C-RST-3)
        self.clut = [0] * 256                       # C-CBLIT-4: power-up contents undefined; model holds 0
        self.font = [0] * FONT_WORDS
        self.font_rom = [0] * FONT_ROM_WORDS
        self.corners = [0] * 16
        # sticky SoC registers (2.2.2), power-up values; neither reset changes them
        self.src_base, self.src_stride, self.dst_base, self.dst_stride = 0, 512, 0, 512
        self.key_en, self.key, self.blend_en, self.blend_mode, self.blend_alpha, self.reindex = 0, 0, 0, 0, 0, 0
        self.blt_idx = 0
        self.clut_idx = 0
        self.rc_idx = 0
        self.text_light = 0
        self.dbuf_cpu = 0
        self.font_idx = 0
        self.font_loads = 0
        self.view_base, self.view_stride, self.view_ctrl, self.vid_mode_req = 0, 1200, 0, 0
        self.view_en_in = 0
        # SoC command registers (CPU reset clears them)
        self.fb_addr = self.fb_size = self.fb_color = 0
        self.fb_stall = 0
        self.late_lines = 0
        # engine state
        self.mem_ready = True
        self.disp = 0
        self.pending = 0
        self.fill_q = []
        self.fill_seen = 0
        self.fill_done_line = 0
        self.fill_done_count = 0
        self.fill_reports = []
        self.view_active = 0
        self.view_latched = (0, 0, 1200, 0)          # (mode, base, stride, dbl)
        self.view_switches = 0
        self.lb = {}
        self.vlb = {}
        self.reqs = []
        self.writes = set()
        self.write_log = []                          # (cmd_seq, start addr, length) per write request
        self.violations = []
        self._seq = 0
        self._engine_reset_state()

    # ------------------------------------------------------------------------------------------------ resets
    def _engine_reset_state(self):
        self.held = []
        self.cur = None
        self.cur_cmd = None
        self.pushes = 0
        self.retired = 0
        self.fence = 0
        self.ovf = 0
        self._snap = None

    def reset(self):
        """Engine reset (C-RST-1, -3, -4, C-VIEW-1). [v0.3] pending fill requests are NOT discarded (C-RST-1,
        C-FILL-3): they are served once memory is available after reset falls. The displayed buffer and flip
        pending are kept (C-DBUF-3 FREE)."""
        self._engine_reset_state()
        self.view_active = 0
        self.view_latched = (0, self.view_latched[1], self.view_latched[2], 0)
        if "M22_reset_clears_fill" in self.mutants:
            self.fill_seen = 0
            self.fill_done_line = 0

    def cpu_reset(self):
        """CPU reset: only the SoC command registers and FB_STALL (2.2, C-RST-5); never the engine."""
        self.fb_addr = self.fb_size = self.fb_color = 0
        self.fb_stall = 0

    # ------------------------------------------------------------------------------------------------ loaders / inputs
    def load_clut(self, entries):
        for i, v in enumerate(entries):
            self.clut[i & 255] = v & MASK16

    def load_font(self, words, base=0):
        for i, v in enumerate(words):
            self.font[(base + i) % FONT_WORDS] = v & 0xFFFFFFFF

    def load_font_rom(self, words):
        for i, v in enumerate(words[:FONT_ROM_WORDS]):
            self.font_rom[i] = v & 0xFFFFFFFF

    def load_corners(self, entries):
        for i, v in enumerate(entries):
            self.corners[i & 15] = v & 31

    def set_mem_ready(self, v):
        self.mem_ready = bool(v)

    def set_text_light(self, v):
        self.text_light = v & 1

    def set_dbuf_cpu(self, v):
        self.dbuf_cpu = v & 1

    def set_view_en(self, v):
        self.view_en_in = v & 1

    def set_late_lines(self, n):
        self.late_lines = n & MASK16

    def flip_request(self):
        """A change of dbuf_flip_req_tgl (C-DBUF-2)."""
        if not self.p["DBUF_ENABLE"]:
            return
        if "M13_flip_immediate" in self.mutants:
            self.disp ^= 1
            return
        self.pending = 1

    def vblank(self):
        """One vertical-blank edge (C-FILL-4): flip (C-DBUF-2) and the viewer latch (C-VIEW-1)."""
        if self.p["DBUF_ENABLE"] and self.pending:
            self.disp ^= 1
            self.pending = 0
        if self.p["VIEW_ENABLE"]:
            dbl = (self.view_ctrl & 1) if self.p["VIEW_DBL_EN"] else 0
            mode = self.view_en_in
            if mode != self.view_active:
                self.view_switches = (self.view_switches + 1) & MASK16
            self.view_latched = (mode, self.view_base & MASK25, self.view_stride & MASK16, dbl)
            self.view_active = mode

    def fill_request(self, line):
        """A change of fill_req_tgl with fill_line_req = line (C-FILL-3, -4): queued, served in order."""
        line &= 1023
        if "M23_fill_drop_second" in self.mutants and self.fill_q:
            return
        self.fill_q.append(line)

    def tick_sys(self, n=1):
        """n clk_sys cycles pass with nothing else happening (only FB_STALL observes them)."""
        if self._full():
            self.fb_stall = (self.fb_stall + n) & 0xFFFFFFFF

    # ------------------------------------------------------------------------------------------------ queue
    def _full(self):
        return len(self.held) >= QUEUE_SLOTS

    def push(self, op, addr=0, w=0, h=0, fg=0, bg=0, glyph=0, sx=0, sy=0, glyph_hi=0, subop=0, rev=0):
        """cmd_push with the cmd_* fields (C-Q-2, C-Q-3). Returns True when accepted."""
        if self._full() and "M16_full_accepts" not in self.mutants:
            self.ovf = min(0xFFFF, self.ovf + 1)
            return False
        if not self.p["FEAT_ESC"]:
            subop = 0                                    # ignored when FEAT_ESC = 0
        self._seq += 1
        self.held.append(Cmd(op, addr, w, h, fg, bg, glyph, sx, sy, glyph_hi, subop, rev, self._seq))
        self.pushes += 1
        return True

    def idle(self):
        if "M15_idle_ignores_inflight" in self.mutants:
            return not self.held
        return (self.pushes - self.retired) % 65536 == 0

    def status(self):
        return {"idle": int(self.idle()), "fence": self.fence, "free": max(0, QUEUE_SLOTS - len(self.held)),
                "ovf": self.ovf, "full": int(self._full()), "caps": self.caps, "fill_seen": self.fill_seen,
                "fill_done_line": self.fill_done_line, "fill_done_count": self.fill_done_count,
                "disp": self.disp, "pending": self.pending, "view_active": self.view_active,
                "pushes": self.pushes, "retired": self.retired}

    # ------------------------------------------------------------------------------------------------ MMIO (SoC side)
    def _decode(self, off):
        return off & (0x1FC if self.decode_bits == 9 else 0x3FC)

    def mmio_write(self, off, val):
        off = self._decode(off)
        val &= 0xFFFFFFFF
        p = self.p
        if off == R_FB_ADDR:
            self.fb_addr = val & MASK19
        elif off == R_FB_SIZE:
            self.fb_size = val & 0x3FFFF
        elif off == R_FB_COLOR:
            self.fb_color = val
        elif off == R_FB_GO:                                  # C-IF-1, C-IF-6
            op = ((val >> 14) & 1) << 3 | (val & 7)
            self.push(op, self.fb_addr, self.fb_size & 511, (self.fb_size >> 9) & 511, self.fb_color & MASK16,
                      self.fb_color >> 16, (val >> 3) & 127, (val >> 10) & 3, (val >> 12) & 3, (val >> 15) & 3,
                      (val >> 17) & 63 if p["FEAT_ESC"] else 0, (val >> 23) & 1)
        elif off == R_BLT_IDX:
            self.blt_idx = val & 7
        elif off == R_BLT_DATA:                               # C-REG-1
            f = self.blt_idx
            if f == 0:
                self.src_base = val & MASK25
            elif f == 1:
                self.src_stride = val & 1023
            elif f == 2:
                self.dst_base = val & MASK25
            elif f == 3:
                self.dst_stride = val & 1023
            elif f == 4:
                self.key_en, self.key = (val >> 16) & 1, val & MASK16
            elif f == 5:
                self.blend_en, self.blend_mode, self.blend_alpha = val & 1, (val >> 1) & 7, (val >> 8) & 255
            else:                                             # 6 and 7
                self.reindex = val & 255
            self.blt_idx = 0 if f >= 6 else f + 1
        elif off == R_CLUT_IDX:
            self.clut_idx = val & 255
        elif off == R_CLUT_DATA:
            self.clut[self.clut_idx] = val & MASK16
            self.clut_idx = (self.clut_idx + 1) & 255
        elif off == R_RC_IDX:
            self.rc_idx = val & 15
        elif off == R_RC_DATA:
            self.corners[self.rc_idx] = val & 31
            self.rc_idx = (self.rc_idx + 1) & 15
        elif off == R_TEXT_MODE:
            self.text_light = val & 1
        elif off == R_DBUF_CPU:                               # C-REG-3: stored or not is unobservable without DBUF
            self.dbuf_cpu = val & 1
        elif off == R_DBUF_DISP:
            if val & 1:
                self.flip_request()
        elif off == R_FONT_CTRL:
            if p["FONT_RAM_ENABLE"] and val & 1:
                self.font_idx = 0
        elif off == R_FONT_IDX:
            if p["FONT_RAM_ENABLE"]:
                self.font_idx = val if val < FONT_WORDS else 0
        elif off == R_FONT_DATA:                              # C-REG-2
            if p["FONT_RAM_ENABLE"]:
                self.font[self.font_idx] = val
                self.font_idx += 1
                if self.font_idx >= FONT_WORDS:
                    self.font_idx = 0
                    self.font_loads = (self.font_loads + 1) % 4096
        elif p["VIEW_ENABLE"] and off == R_VID_MODE:          # [v0.3] write [0]: requested mode; view_en follows
            self.vid_mode_req = val & 1
            self.view_en_in = val & 1
        elif p["VIEW_ENABLE"] and off == R_VIEW_BASE:
            self.view_base = val & MASK25
        elif p["VIEW_ENABLE"] and off == R_VIEW_STRIDE:
            self.view_stride = val & MASK16
        elif p["VIEW_ENABLE"] and off == R_VIEW_CTRL:
            self.view_ctrl = val & 1
        # anything else: ignored

    def mmio_read(self, off):
        off = self._decode(off)
        p = self.p
        if off == R_FB_GO:
            return int(self._full()) | int(self.idle()) << 1
        if off == R_FB_STALL:
            return self.fb_stall
        if off == R_TEXT_MODE:
            return 1 << 31 | self.text_light
        if off == R_DBUF_CPU:
            return (1 << 31 | self.dbuf_cpu) if p["DBUF_ENABLE"] else 0
        if off == R_DBUF_DISP:
            return (1 << 31 | self.pending << 1 | self.disp) if p["DBUF_ENABLE"] else 0
        if off == R_FONT_CTRL:
            return (1 << 31 | self.font_loads << 16 | FONT_WORDS) if p["FONT_RAM_ENABLE"] else 0
        if off == R_FONT_IDX:
            return self.font_idx if p["FONT_RAM_ENABLE"] else 0
        if off == R_GFX_FENCE:
            return self.fence
        if off == R_GFX_STATUS:
            return 1 << 31 | self.caps << 17 | int(self.idle()) << 16 | max(0, QUEUE_SLOTS - len(self.held))
        if off == R_GFX_COUNTS:
            return self.late_lines << 16 | self.ovf
        if p["VIEW_ENABLE"]:
            if off == R_VID_MODE:                   # [31:16] and [1] belong to the second-step contract (model: see REPORT)
                pend = int(self.vid_mode_req != self.view_active)       # [v0.3] until the latching vblank edge
                return self.view_switches << 16 | self.vid_mode_req << 2 | pend << 1 | self.view_active
            if off == R_VIEW_BASE:
                return self.view_base
            if off == R_VIEW_STRIDE:
                return self.view_stride
            if off == R_VIEW_CAPS:
                return 1 << 31 | p["VIEW_DBL_EN"] << 3
            if off == R_VIEW_CTRL:
                return self.view_ctrl
        return 0                                    # W-only registers, SDA_* (not the engine's), unmapped

    # ------------------------------------------------------------------------------------------------ memory access
    def _req(self, kind, addr, n, is_fill=False):
        if not 1 <= n <= 512:
            self.violations.append(("C-MEM-5 length", kind, addr, n))
        if is_fill and kind != "rd":
            self.violations.append(("C-MEM-7 fill flag on a write", addr))
        seq = self.cur_cmd.seq if (self.cur_cmd is not None and not is_fill) else 0
        self.reqs.append((kind, addr & MASK25, n, is_fill, seq))

    def _mread(self, a):
        a &= MASK25
        if self._snap is not None and a in self._snap:
            return self._snap[a]
        return self.mem.read(a)

    def _read(self, addrs):
        """One read request over consecutive (or command-defined) addresses."""
        for part in self._split(addrs):                      # [v0.3] C-MEM-1: split at a 2^19 / 2^25 crossing
            self._req("rd", part[0], len(part))
        return [self._mread(a) for a in addrs]

    @staticmethod
    def _split(addrs):
        """Consecutive-address runs: a row is split where the next address is not previous + 1 (the wrap)."""
        parts, cur = [], [addrs[0]]
        for a in addrs[1:]:
            if a == cur[-1] + 1:
                cur.append(a)
            else:
                parts.append(cur)
                cur = [a]
        parts.append(cur)
        return parts

    def _write(self, addrs, vals, kind="wr"):
        """Write the words; None values are skipped (keyed). Each run of non-skipped words is one request."""
        i, n = 0, len(addrs)
        while i < n:
            if vals[i] is None:
                i += 1
                continue
            j = i
            while j < n and vals[j] is not None and (j == i or addrs[j] == addrs[j - 1] + 1):
                j += 1
            self._req(kind, addrs[i], j - i)
            self.write_log.append((self.cur_cmd.seq, addrs[i] & MASK25, j - i))
            for k in range(i, j):
                a = addrs[k] & MASK25
                if self._snap is not None and a not in self._snap:
                    self._snap[a] = self.mem.read(a)
                self.mem.write(a, vals[k])
                self.writes.add(a)
            i = j

    def _cpu_buf(self):
        return self.dbuf_cpu if self.p["DBUF_ENABLE"] else 0

    def _fo_row(self, A, y, x0, n, buf):
        """Addresses of n words starting at column x0 of row y of a frame-offset command (C-DBUF-1: decided once
        per row on the row's first word, column 0 of the command's rectangle; CHOICE, see REPORT)."""
        first = (A + 512 * y) & MASK19
        if "M32_dbuf_per_word" in self.mutants:
            out = []
            for x in range(x0, x0 + n):
                a = (A + 512 * y + x) & MASK19
                out.append(a + (BUF1 if (buf and a < DBUF_LIMIT) else 0))
            return out
        off = BUF1 if (buf and first < DBUF_LIMIT) else 0
        return [((A + 512 * y + x) & MASK19) + off for x in range(x0, x0 + n)]

    def _bc_addrs(self, base, off, stride, y, x0, n):
        """Blit-class addresses, modulo 2^25 (never touched by the double-buffer rule)."""
        a0 = base + off + y * stride
        extra = BUF1 if ("M12_dbuf_blit" in self.mutants and self._cpu_buf()) else 0
        return [(a0 + x + extra) & MASK25 for x in range(x0, x0 + n)]

    # ------------------------------------------------------------------------------------------------ engine loop
    def step(self, n=1):
        """Advance n units of engine work. Returns the number of units that did something."""
        done = 0
        for _ in range(n):
            if self._step1():
                done += 1
        return done

    def _step1(self):
        if not self.mem_ready:
            return False                              # C-MEM-2: nothing is issued or dispatched
        if self.fill_q:                               # fills win over command work (C-FILL-2)
            self._serve_fill(self.fill_q.pop(0))
            return True
        if self.cur is not None:
            try:
                next(self.cur)
            except StopIteration:
                self._retire()
            return True
        if self.held:
            self.cur_cmd = self.held.pop(0)
            self.cur = self._gen(self.cur_cmd)
            return True
        return False

    def _retire(self):
        c = self.cur_cmd
        self.retired += 1
        if c.op == OP_FENCE or "M14_fence_counts_all" in self.mutants:
            self.fence = (self.fence + 1) & 0xFFFFFFFF
        self.cur = None
        self.cur_cmd = None
        self._snap = None

    def run(self, max_steps=50_000_000):
        """Run until there is nothing left to do (no command, no fill) or memory is unavailable."""
        for _ in range(max_steps):
            if not self._step1():
                return
        raise RuntimeError("engine did not settle")

    def wait_idle(self, max_steps=50_000_000):
        self.run(max_steps)
        if not self.idle():
            raise RuntimeError("wait_idle: engine cannot become idle (memory unavailable?)")

    # ------------------------------------------------------------------------------------------------ fills
    def _serve_fill(self, n):
        p = self.p
        fw = p["FILL_WORDS"]
        mode, vbase, vstride, vdbl = self.view_latched
        if p["VIEW_ENABLE"] and self.view_active:                       # C-VIEW-2, -6, C-DBL-1
            pl = n // 2 if vdbl else n
            if "M20_view_stride_ignored" in self.mutants:
                vstride = p["VIEW_LINE_WORDS"]
            base = vbase + pl * vstride
            lw = p["VIEW_LINE_WORDS"]
            for k in range(lw // fw):                                    # C-VIEW-3: chunks back to back
                addrs = [(base + k * fw + i) & MASK25 for i in range(fw)]
                self.reqs.append(("rd", addrs[0], fw, True, 0))
                for i, a in enumerate(addrs):
                    self.vlb[((n & 1) << 11) | ((k * fw + i) & 2047)] = self.mem.read(a)
        else:                                                            # C-FILL-1
            if "M17_fill_399" in self.mutants:
                fw -= 1
            buf1 = self.disp == 1 and (n < 360 or "M21_fill_offset_all" in self.mutants)
            base = 512 * n + (BUF1 if buf1 else 0)
            self.reqs.append(("rd", base, fw, True, 0))
            if not 1 <= fw <= 512:
                self.violations.append(("C-MEM-5 length", "fill", base, fw))
            for i in range(fw):
                self.lb[((n & 1) << 9) | (i & 511)] = self.mem.read(base + i)
        rep = n
        if "M24_fill_report_first" in self.mutants and self.fill_reports:
            rep = self.fill_reports[0]
        self.fill_done_line = rep
        self.fill_done_count += 1
        self.fill_seen = 1
        self.fill_reports.append(rep)

    # ------------------------------------------------------------------------------------------------ commands
    def _gen(self, c):
        p = self.p
        op = c.op
        if op == OP_RUN:
            return self._g_rect(c, 1)
        if op == OP_RECT:
            return self._g_rect(c, c.h)
        if op == OP_BAR:
            return self._g_bar(c)
        if op == OP_CHAR:
            return self._g_char(c)
        if op == OP_COPY:
            return self._g_copy(c)
        if op == OP_BLIT:
            return self._g_blit(c)
        if op == OP_SBLIT:
            return self._g_sblit(c)
        if op == OP_CBLIT:
            return self._g_cblit(c)
        if op == OP_RRECT:
            return self._g_rrect(c, True)
        if op == OP_CORNERS and p["FEAT_CORNERS"]:
            return self._g_rrect(c, False)
        if op == OP_DSBLIT and p["FEAT_DSBLIT"]:
            return self._g_dsblit(c)
        return self._g_nop()            # FENCE, reserved, feature off, ESC (every sub-opcode a no-op)

    def _g_nop(self):
        return
        yield

    def _rows(self, c):
        rev = c.rev and c.op in (OP_BLIT, OP_COPY, OP_CBLIT) and "M29_rev_ignored" not in self.mutants
        if "M29_rev_on_rect" in self.mutants and c.rev and c.op in (OP_RECT,):
            rev = True
        return range(c.h - 1, -1, -1) if rev else range(c.h)

    def _g_rect(self, c, h):
        w = c.w - 1 if ("M1_rect_short" in self.mutants and c.w > 0) else c.w
        if w == 0 or h == 0:
            return
        rows = range(h - 1, -1, -1) if ("M29_rev_on_rect" in self.mutants and c.rev) else range(h)
        for y in rows:
            self._write(self._fo_row(c.addr, y, 0, w, self._cpu_buf()), [c.fg] * w, "wrc")
            yield

    def _g_bar(self, c):
        w, h = c.w, c.h
        if w == 0 or h == 0:
            return
        L = (c.glyph_hi << 7) | c.glyph
        lit = L if "M2_bar_noclamp" in self.mutants else min(L, h)
        for y in range(min(0, h - lit), h):
            v = c.bg if y < h - lit else c.fg
            self._write(self._fo_row(c.addr, y, 0, w, self._cpu_buf()), [v] * w, "wrc")
            yield

    def _font_word(self, idx):
        if self.p["FONT_RAM_ENABLE"]:
            return self.font[idx % FONT_WORDS]
        return self.font_rom[idx % FONT_ROM_WORDS]

    def _g_char(self, c):
        p = self.p
        code = ((c.glyph_hi & 1) << 7 | c.glyph) if p["FONT_RAM_ENABLE"] else c.glyph
        g = glyph_index(code, p["FONT_RAM_ENABLE"], self.mutants)
        nx, dx, ex = CHAR_SCALE[c.sx]
        ny, dy, ey = CHAR_SCALE[c.sy]
        for j in range(ey):
            buf = self._cpu_buf()
            light = self.text_light
            if "M4_tables_swapped" in self.mutants:
                light ^= 1
            table = p["TEXT_W_LIGHT"] if light else p["TEXT_W_DARK"]
            if "M25_old_dark" in self.mutants and not light:
                table = (0, 4, 6, 7, 8, 10, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16)
            r = (j * ny) // dy
            w0, w1 = self._font_word(32 * g + 2 * r), self._font_word(32 * g + 2 * r + 1)
            row = []
            for i in range(ex):
                s = (i * nx) // dx
                word = w0 if s < 8 else w1
                cov = (word >> (4 * (s & 7))) & 15
                row.append(text_mix(c.fg, c.bg, table[cov], self.mutants))
            self._write(self._fo_row(c.addr, j, 0, ex, buf), row, "wr")
            yield

    def _width(self, c):
        w = c.w
        if "M26_wide_mod128" in self.mutants and self.p["FEAT_WIDE"]:
            w &= 127
        return w

    def _snapshot_on(self, c):
        if self.p["FEAT_OVERLAP"] and c.op in (OP_BLIT, OP_COPY) and "M28_overlap_topdown" not in self.mutants:
            if self._src_hits_dst(c):                 # [v0.3] C-OVL-2: only a real source/destination overlap
                self._snap = {}

    def _src_hits_dst(self, c):
        """Some source word of the command is also a destination word of the same command (C-OVL-2)."""
        w = self._width(c)
        S = ((c.fg & 7) << 16) | c.bg
        src, dst = set(), set()
        buf = self._cpu_buf()
        for y in range(c.h):
            if c.op == OP_COPY:
                src.update(self._fo_row(S, y, 0, w, buf))
                dst.update(self._fo_row(c.addr, y, 0, w, buf))
            else:
                src.update(self._bc_addrs(self.src_base, S, self.src_stride, y, 0, w))
                dst.update(self._bc_addrs(self.dst_base, c.addr, self.dst_stride, y, 0, w))
        return not src.isdisjoint(dst)

    def _row_copy(self, src, dst, compute, need_dst):
        """C-ORD-1: every source word of the row read before any destination word of the row is written."""
        if "M19_word_by_word" in self.mutants:
            for k in range(len(src)):
                s = self._read([src[k]])
                d = self._read([dst[k]]) if need_dst else [None]
                self._write([dst[k]], compute(s, d))
            return
        if "M27_wide_chunked" in self.mutants and len(src) > 128:
            for k0 in range(0, len(src), 128):
                s = self._read(src[k0:k0 + 128])
                d = self._read(dst[k0:k0 + 128]) if need_dst else [None] * len(s)
                self._write(dst[k0:k0 + 128], compute(s, d))
            return
        s = self._read(src)
        d = self._read(dst) if need_dst else [None] * len(s)
        self._write(dst, compute(s, d))

    def _g_copy(self, c):
        w = self._width(c)
        if w == 0 or c.h == 0:
            return
        S = ((c.fg & 7) << 16) | c.bg
        self._snapshot_on(c)
        for y in self._rows(c):
            buf = self._cpu_buf()
            self._row_copy(self._fo_row(S, y, 0, w, buf), self._fo_row(c.addr, y, 0, w, buf),
                           lambda s, d: s, False)
            yield

    def _g_blit(self, c):
        w = self._width(c)
        if w == 0 or c.h == 0:
            return
        S = ((c.fg & 7) << 16) | c.bg
        key_on = self.key_en and "M7_key_ignored" not in self.mutants
        key = self.key
        blend_on = bool(self.p["BLIT_BLEND_ENABLE"] and self.blend_en)
        mode, alpha = self.blend_mode, self.blend_alpha
        mut = self.mutants

        def compute(s, d):
            out = []
            for k in range(len(s)):
                if key_on and s[k] == key:
                    out.append(None)                      # C-BLIT-7: skipped (CHOICE)
                elif blend_on:
                    out.append(blend_word(s[k], d[k], mode, alpha, mut))
                else:
                    out.append(s[k])
            return out
        self._snapshot_on(c)
        for y in self._rows(c):
            self._row_copy(self._bc_addrs(self.src_base, S, self.src_stride, y, 0, w),
                           self._bc_addrs(self.dst_base, c.addr, self.dst_stride, y, 0, w), compute, blend_on)
            yield

    def _g_cblit(self, c):
        w = self._width(c)
        if w == 0 or c.h == 0:
            return
        S = ((c.fg & 7) << 16) | c.bg
        ri = 0 if "M9_cblit_no_reindex" in self.mutants else self.reindex
        clut = self.clut

        def compute(s, d):
            return [clut[((v & 255) + ri) & 255] for v in s]
        for y in self._rows(c):
            self._row_copy(self._bc_addrs(self.src_base, S, self.src_stride, y, 0, w),
                           self._bc_addrs(self.dst_base, c.addr, self.dst_stride, y, 0, w), compute, False)
            yield

    def _g_sblit(self, c):
        nx, dx = SBLIT_RATIO[c.sx]
        ny, dy = SBLIT_RATIO[c.sy]
        ew = min(127, (c.w * dx) // nx)
        eh = (c.h * dy) // ny
        if "M8_sblit_no_row_clamp" not in self.mutants:
            eh = min(127, eh)
        if ew == 0 or eh == 0:
            return
        S = ((c.fg & 7) << 16) | c.bg
        cols = [(i * nx) // dx for i in range(ew)]
        span = cols[-1] + 1
        for j in range(eh):
            Y = (j * ny) // dy
            src = self._read(self._bc_addrs(self.src_base, S, self.src_stride, Y, 0, span))
            self._write(self._bc_addrs(self.dst_base, c.addr, self.dst_stride, j, 0, ew), [src[x] for x in cols])
            yield

    def _g_dsblit(self, c):
        nx, dx = DSBLIT_RATIO[c.sx]
        ny, dy = DSBLIT_RATIO[c.sy]
        ew = min(127, (c.w * nx) // dx)
        eh = min(127, (c.h * ny) // dy)
        if ew == 0 or eh == 0:
            return
        S = ((c.fg & 7) << 16) | c.bg
        X = [(i * dx) // nx for i in range(ew)]
        need = sorted(set(X) | set(x + 1 for x in X))
        spans = []                                     # contiguous runs of needed columns (read pattern FREE)
        for x in need:
            if spans and spans[-1][1] == x:
                spans[-1][1] = x + 1
            else:
                spans.append([x, x + 1])
        trunc = "M11_dsb_trunc" in self.mutants
        for j in range(eh):
            Y = (j * dy) // ny
            rows = {}
            for yy in (Y, Y + 1):
                vals = {}
                for x0, x1 in spans:
                    got = self._read(self._bc_addrs(self.src_base, S, self.src_stride, yy, x0, x1 - x0))
                    for k, v in enumerate(got):
                        vals[x0 + k] = v
                rows[yy] = vals
            out = []
            for x in X:
                px = (rows[Y][x], rows[Y][x + 1], rows[Y + 1][x], rows[Y + 1][x + 1])
                ch = []
                for f in range(3):
                    tot = sum(chan_split(v)[f] for v in px)
                    ch.append(tot // 4 if trunc else (tot + 2) // 4)
                out.append(chan_join(*ch))
            self._write(self._bc_addrs(self.dst_base, c.addr, self.dst_stride, j, 0, ew), out)
            yield

    def _g_rrect(self, c, fill):
        """RRECT (fill = True) and CORNERS. Row by row: fill, then that row's corner words (C-RRECT-2 FREE)."""
        w, h = c.w, c.h
        r = min(c.glyph, 15)
        if w == 0 or h == 0 or (not fill and r == 0):
            return
        cuts = []
        for k in range(r):
            idx = k if "M10_cut_index_k" in self.mutants else r - k
            cut = self.corners[idx]
            if cut > 0:
                cuts.append((k, cut))
        colour = c.fg if "M10_corners_fg" in self.mutants else c.bg
        do_fill = fill or "M10_corners_fill" in self.mutants
        for y in range(h):
            segs = []
            for k, cut in cuts:
                if y == k or y == h - 1 - k:
                    a0, a1 = 0, min(cut, w)                       # clipped to the rectangle (C-GEN-2)
                    b0, b1 = max(0, w - cut), w
                    segs.append((a0, a1))
                    if (b0, b1) != (a0, a1):
                        segs.append((b0, b1))
            if not do_fill and not segs:
                continue
            buf = self._cpu_buf()
            if do_fill:
                self._write(self._fo_row(c.addr, y, 0, w, buf), [c.fg] * w, "wrc")
            for x0, x1 in segs:
                if x1 > x0:
                    self._write(self._fo_row(c.addr, y, x0, x1 - x0, buf), [colour] * (x1 - x0), "wrc")
            yield


# ---------------------------------------------------------------------------------------------------- vector runner
def _regions_of(addrs, mem):
    """Group a set of addresses into ascending contiguous regions with their words, constant runs compressed."""
    out = []
    for a in sorted(addrs):
        if out and out[-1][0] + out[-1][2] == a:
            out[-1][2] += 1
        else:
            out.append([a, None, 1])
    res = []
    for a, _, n in out:
        res.append([a, compress_words(mem.dump(a, n))])
    return res


def compress_words(words):
    out, i = [], 0
    while i < len(words):
        j = i
        while j < len(words) and words[j] == words[i]:
            j += 1
        if j - i >= 8:
            out.append({"const": words[i], "n": j - i})
        else:
            out.extend(words[i:j])
        i = j
    return out


def build_model(vec, mutants=()):
    m = TalosV2(vec.get("params"), vec.get("decode_bits"), mutants)
    init = vec.get("init", {})
    m.mem.load(init.get("regions", []))
    if "clut" in vec:
        m.load_clut(vec["clut"])
    font = vec.get("font")
    if font:
        for base, words in font.get("regions", []):
            m.load_font(expand_words(words), base)
    rom = vec.get("font_rom")
    if rom:
        img = [0] * FONT_ROM_WORDS
        for base, words in rom.get("regions", []):
            for i, v in enumerate(expand_words(words)):
                img[base + i] = v
        m.load_font_rom(img)
    if "corners" in vec:
        m.load_corners(vec["corners"])
    return m


def run_actions(m, actions, fill=False):
    """Apply a vector's CPU action list. Returns the list of mismatching checkpoint expectations. With fill=True
    (generation only) missing read expectations are filled in from this model."""
    errs = []
    for k, a in enumerate(actions):
        t = a["a"]
        if t == "push":
            for _ in range(a.get("repeat", 1)):
                ok = m.push(a.get("op", 0), a.get("addr", 0), a.get("w", 0), a.get("h", 0), a.get("fg", 0),
                            a.get("bg", 0), a.get("glyph", 0), a.get("sx", 0), a.get("sy", 0), a.get("glyph_hi", 0),
                            a.get("subop", 0), a.get("rev", 0))
            if fill and a.get("repeat", 1) == 1 and "accepted" not in a:
                a["accepted"] = int(ok)
            if "accepted" in a and int(ok) != a["accepted"]:
                errs.append("action %d push accepted %d, want %d" % (k, ok, a["accepted"]))
        elif t == "mmio_w":
            m.mmio_write(a["off"], a["val"])
        elif t == "mmio_r":
            v = m.mmio_read(a["off"])
            if fill and "expect" not in a:
                a["expect"] = v
            mask = a.get("mask", 0xFFFFFFFF)
            if "expect" in a and (v & mask) != (a["expect"] & mask):
                errs.append("action %d read 0x%x = 0x%x, want 0x%x (mask 0x%x)" % (k, a["off"], v, a["expect"], mask))
        elif t == "text_light":
            m.set_text_light(a["v"])
        elif t == "dbuf_cpu":
            m.set_dbuf_cpu(a["v"])
        elif t == "view_en":
            m.set_view_en(a["v"])
        elif t == "flip_req":
            m.flip_request()
        elif t == "vblank":
            m.vblank()
        elif t == "fill":
            m.fill_request(a["line"])
        elif t == "wait_idle":
            m.wait_idle()
        elif t == "fence":
            target = (m.fence + 1) & 0xFFFFFFFF
            m.push(OP_FENCE)
            m.run()
            if m.fence != target:
                errs.append("action %d fence count %d, want %d" % (k, m.fence, target))
        elif t == "step":
            m.step(a.get("n", 1))
        elif t == "reset":
            m.reset()
        elif t == "cpu_reset":
            m.cpu_reset()
        elif t == "mem":
            m.set_mem_ready(a["ready"])
        elif t == "late_lines":
            m.set_late_lines(a["v"])
        elif t == "tick_sys":
            m.tick_sys(a.get("n", 1))
        elif t == "expect":
            st = m.status()
            if fill:
                a["status"] = {f: st[f] for f in a["status"]}
            for f, want in a["status"].items():
                if st[f] != want:
                    errs.append("action %d status %s = %r, want %r" % (k, f, st[f], want))
        else:
            raise ValueError("unknown action " + t)
    return errs


def observe(m, vec):
    """The observable result of a run in the vector's expected-result shape."""
    exp_shape = vec.get("expect", {})
    free = set()
    for a, n in exp_shape.get("free", []):
        free.update(range(a, a + n))
    addrs = set(a for a in m.writes if a not in free)
    for a, n in vec.get("check", []):
        addrs.update(x & MASK25 for x in range(a, a + n) if x not in free)
    obs = {"mem": _regions_of(addrs, m.mem), "crc32": None if free else m.mem.crc32(),
           "status": {k: v for k, v in m.status().items() if k not in ("pushes", "retired")},
           "fills": list(m.fill_reports)}
    if vec.get("check_lb"):
        obs["lb"] = [[0, compress_words([m.lb.get(i, 0) for i in range(1024)])]]
    if vec.get("check_vlb"):
        obs["vlb"] = [[0, compress_words([m.vlb.get(i, 0) for i in range(4096)])]]
    if vec.get("check_write_order"):
        obs["write_order"] = [a for _, a, _ in m.write_log]
    return obs


def run_vector(vec, mutants=(), fill=False):
    """Run one vector. Returns (observation, checkpoint errors, model). Elaboration vectors return {"elaborates", "caps"}."""
    if vec.get("kind") == "elab":
        try:
            p = elaborate(vec["params"])
            TalosV2(vec["params"], vec.get("decode_bits"), mutants)
            return {"elaborates": True, "caps": caps_of(p, mutants)}, [], None
        except ElaborationError:
            return {"elaborates": False, "caps": None}, [], None
    m = build_model(vec, mutants)
    errs = run_actions(m, vec["actions"], fill)
    obs = observe(m, vec)
    obs["violations"] = list(m.violations)
    if vec.get("allowed"):                         # write-rectangle monitor: every command write inside these
        ok = set()
        for a, n in vec["allowed"]:
            ok.update(range(a, a + n))
        stray = sorted(a for a in m.writes if a not in ok)
        if stray:
            errs.append("write outside the allowed rectangle at %d words, first 0x%x" % (len(stray), stray[0]))
    return obs, errs, m


def check_vector(vec, mutants=()):
    """List of differences between the vector's expected result and this model's run (empty = pass)."""
    obs, errs, m = run_vector(vec, mutants)
    exp = vec["expect"]
    if vec.get("kind") == "elab":
        if obs["elaborates"] != exp["elaborates"]:
            errs.append("elaborates %r, want %r" % (obs["elaborates"], exp["elaborates"]))
        elif exp["elaborates"] and "caps" in exp and obs["caps"] != exp["caps"]:
            errs.append("caps 0x%x, want 0x%x" % (obs["caps"], exp["caps"]))
        return errs
    if obs["violations"]:
        errs.append("protocol monitor: %r" % obs["violations"][:3])
    # memory regions: compare word by word against the final memory
    bad = []
    for a, words in exp.get("mem", []):
        for i, v in enumerate(expand_words(words)):
            if m.mem.read(a + i) != v:
                bad.append((a + i) & MASK25)
    if bad:
        errs.append("%d memory words differ, first at 0x%x" % (len(bad), min(bad)))
    if exp.get("crc32") is not None and obs["crc32"] != exp["crc32"]:
        errs.append("crc32 0x%08x, want 0x%08x" % (obs["crc32"], exp["crc32"]))
    if exp.get("rows_whole"):
        m0 = build_model(vec)
        for a0, w, h, fg in exp["rows_whole"]:
            for y in range(h):
                r0 = [m.mem.read(a0 + 512 * y + x) for x in range(w)]
                r1 = [m.mem.read(a0 + BUF1 + 512 * y + x) for x in range(w)]
                i0 = [m0.mem.read(a0 + 512 * y + x) for x in range(w)]
                i1 = [m0.mem.read(a0 + BUF1 + 512 * y + x) for x in range(w)]
                whole0 = all(v == fg for v in r0) and r1 == i1
                whole1 = all(v == fg for v in r1) and r0 == i0
                if not (whole0 or whole1):
                    errs.append("row %d of the rectangle at 0x%x is split between the buffers" % (y, a0))
    for f, v in exp.get("status", {}).items():
        if obs["status"].get(f) != v:
            errs.append("status %s %r, want %r" % (f, obs["status"].get(f), v))
    def merged(seq):
        return [x for i, x in enumerate(seq) if i == 0 or seq[i - 1] != x]
    if exp.get("fills_merge_repeats"):            # C-FILL-3: two requests for one line in a row may be served once
        if "fills" in exp and merged(obs["fills"]) != merged(exp["fills"]):
            errs.append("fill reports %r, want %r (repeats merged)" % (obs["fills"][:8], exp["fills"][:8]))
    elif "fills" in exp and obs["fills"] != exp["fills"]:
        errs.append("fill reports %r, want %r" % (obs["fills"][:8], exp["fills"][:8]))
    for k in ("lb", "vlb", "write_order"):
        if k in exp and obs.get(k) != exp[k]:
            errs.append("%s differs" % k)
    return errs
