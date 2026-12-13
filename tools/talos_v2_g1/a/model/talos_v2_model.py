#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Talos engine v2: behavioural reference model (G1, cold rebuild from contract v0.2 alone). MIT licence.

A transaction-level model: memory requests are whole requests, not clock cycles. It covers the whole contract:
every opcode (D-T18), the build parameters and named sets, capability bits, the SoC registers that reach the engine
(2.2), the queue / dispatch / retirement / fence / idle rules, double buffering, scan-out fills, the viewer half,
reset, the v0.2 text weight tables, the opt-ins FEAT_WIDE / FEAT_OVERLAP and reverse row order (cmd_rev).

API (small on purpose)
  Params(**kw) / Params.named("TAU"|"V"|"GALLERY", **kw)   build parameters; .validate() raises ElaborationError
  e = TalosV2(params, font_rom=None, mutants=())          a powered-up engine plus its SoC registers
  CPU side      e.mmio_write(off, val), e.mmio_read(off)   byte offsets of contract 2.2 (decode width applied)
                e.push(op=.., addr=.., w=.., h=.., fg=.., bg=.., glyph=.., sx=.., sy=.., glyph_hi=.., subop=.., rev=..)
                                                           the cmd_* port push; returns True when accepted
  Memory side   e.set_mem_available(bool)                  p0_available AND sdram_init_complete
                e.mem.load(addr, words), e.mem.read(addr, n), e.mem.crc32()   (2^25 words, plan 2.1 pattern)
  Progress      e.step(n)      n engine steps (a step = one memory request, or one retirement)
                e.dispatch()   start the head command without doing any of its work
                e.wait_idle()  run until every accepted push has retired (raises ModelHang if it cannot)
  Scan-out      e.fill_request(line), e.vblank(), e.flip_request(), e.late_lines = n
  Resets        e.reset() (engine reset port), e.cpu_reset() (CPU / SoC command registers only)
  Observation   e.status() dict of outputs; e.port.log (request log); e.fill_log; e.lb / e.vlb (line buffers);
                e.monitor (protocol, write-rectangle, word-count and retirement monitors, plan 2.4)
  Vectors       run_vector(vec, mutants=()) -> result; compare(vec, result) -> list of mismatch strings

Mutants (plan section 5 style, for the model's own red-then-green tests; never set in normal use): see MUTANTS.
"""
import base64
import struct
import zlib

GEN_MODEL_VERSION = "talos-v2-g1-cold-model 1.0"

MASK25 = (1 << 25) - 1
MASK19 = (1 << 19) - 1
FRAME_MOD = 1 << 19
BUF1 = 1 << 20            # 1,048,576
DBUF_LIMIT = 184320       # 360 * 512
QUEUE_DEPTH = 255
FONT_RAM_WORDS = 6112
FONT_ROM_WORDS = 3040

TEXT_W_DARK_V02 = (0, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16)
TEXT_W_LIGHT_V02 = (0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16)

OP_NAMES = {0: "RUN", 1: "RECT", 2: "CHAR", 3: "COPY", 4: "BLIT", 5: "BAR", 6: "SBLIT", 7: "CBLIT", 8: "RRECT",
            9: "FENCE", 10: "CORNERS", 11: "DSBLIT", 12: "RSV12", 13: "RSV13", 14: "RSV14", 15: "ESC"}
FRAME_OFFSET_OPS = {0, 1, 2, 3, 5, 8, 10}
BLIT_CLASS_OPS = {4, 6, 7, 11}

# MMIO byte offsets (contract 2.2)
R = dict(FB_ADDR=0x048, FB_SIZE=0x04C, FB_COLOR=0x050, FB_GO=0x054, FB_STALL=0x058,
         BLT_IDX=0x0C0, BLT_DATA=0x0C4, CLUT_IDX=0x0C8, CLUT_DATA=0x0CC, RC_IDX=0x0D4, RC_DATA=0x0D8,
         TEXT_MODE=0x114, DBUF_CPU=0x118, DBUF_DISP=0x11C, FONT_CTRL=0x1A0, FONT_IDX=0x1A4, FONT_DATA=0x1A8,
         GFX_FENCE=0x1B8, GFX_STATUS=0x1BC, GFX_COUNTS=0x1C0, SDA_SEL=0x1D4, SDA_VAL=0x1D8,
         VID_MODE=0x280, VIEW_BASE=0x284, VIEW_STRIDE=0x288, VIEW_CAPS=0x28C, VIEW_CTRL=0x290)

SCALE_RATIO = {0: (1, 1), 1: (2, 3), 2: (1, 2), 3: (1, 3)}       # CHAR and SBLIT (num, den)
CHAR_EXTENT = {0: 16, 1: 24, 2: 32, 3: 48}
DSB_RATIO = {0: (3, 4), 1: (2, 3), 2: (1, 2), 3: (1, 3)}         # DSBLIT output:source

MUTANTS = {
    "M1": "RECT one column short",
    "M2": "BAR without the lit clamp (paints above the bar)",
    "M3": "glyph index without bit 7",
    "M4": "text tables swapped",
    "M5": "text mix rounded instead of floored",
    "M6": "blend mode 0 with 255 instead of 256",
    "M7": "BLIT key ignored",
    "M8": "SBLIT without the row clamp",
    "M9": "CBLIT without REINDEX",
    "M10": "RRECT/CORNERS corners in fg",
    "M11": "DSBLIT truncating average",
    "M12": "double-buffer offset applied to blit-class",
    "M13": "flip immediate instead of at vblank",
    "M14": "FENCE count steps on every command",
    "M15": "idle ignores the in-flight command",
    "M16": "overflow not counted",
    "M17": "fill of FILL_WORDS-1 words",
    "M18": "zero-length request for a zero-width command",
    "M19": "row written word by word before its source row is read",
    "M20": "viewer stride ignored",
    "M21": "buffer-1 offset applied to fill lines >= 360",
    "M22": "fill_seen / fill_done_line cleared by reset",
    "M23": "second of two close fill requests dropped",
    "M25": "old (shipped) dark table built in",
    "M26": "wide rows taken modulo 128",
    "M28": "top-down order kept with FEAT_OVERLAP",
    "M29": "cmd_rev ignored",
    "M30": "SBLIT source span one word short",
    "M31": "capability bit 22 wrong",
    "M32": "CPU buffer decided per word (row split)",
}


class ElaborationError(Exception):
    pass


class ModelHang(Exception):
    pass


def pattern(k):
    return (k * 0x9E37 + 0x1234) & 0xFFFF


_PATTERN_BLOCK = struct.pack("<65536H", *[pattern(k) for k in range(65536)])


def words_to_b64(words):
    return base64.b64encode(struct.pack("<%dH" % len(words), *words)).decode("ascii")


def b64_to_words(s):
    raw = base64.b64decode(s)
    return list(struct.unpack("<%dH" % (len(raw) // 2), raw))


def words32_to_b64(words):
    return base64.b64encode(struct.pack("<%dI" % len(words), *words)).decode("ascii")


def b64_to_words32(s):
    raw = base64.b64decode(s)
    return list(struct.unpack("<%dI" % (len(raw) // 4), raw))


# ---------------------------------------------------------------------------------------------------------------------
class Params:
    DEFAULTS = dict(BLIT_BLEND_ENABLE=0, DBUF_ENABLE=0, FONT_RAM_ENABLE=0, FILL_WORDS=400, CBLIT_BURST=1,
                    FEAT_CORNERS=0, FEAT_DSBLIT=0, FEAT_ESC=0, FEAT_WIDE=0, FEAT_OVERLAP=0,
                    VIEW_ENABLE=0, VIEW_DBL_EN=0, VIEW_LINE_WORDS=1200,
                    TEXT_W_DARK=TEXT_W_DARK_V02, TEXT_W_LIGHT=TEXT_W_LIGHT_V02,
                    SOC_DECODE_BITS=None, CAP_REV_BIT=1)
    NAMED = {"TAU": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1),
             "V": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1),
             "GALLERY": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_CORNERS=1, FEAT_DSBLIT=1,
                             VIEW_ENABLE=1, VIEW_DBL_EN=1)}

    def __init__(self, **kw):
        for k in kw:
            if k not in self.DEFAULTS:
                raise ElaborationError("unknown parameter " + k)
        d = dict(self.DEFAULTS)
        d.update(kw)
        d["TEXT_W_DARK"] = tuple(d["TEXT_W_DARK"])
        d["TEXT_W_LIGHT"] = tuple(d["TEXT_W_LIGHT"])
        if d["SOC_DECODE_BITS"] is None:
            d["SOC_DECODE_BITS"] = 10 if d["VIEW_ENABLE"] else 9
        self.__dict__.update(d)

    @classmethod
    def named(cls, name, **kw):
        d = dict(cls.NAMED[name])
        d.update(kw)
        return cls(**d)

    def as_dict(self):
        d = {k: getattr(self, k) for k in self.DEFAULTS}
        d["TEXT_W_DARK"] = list(d["TEXT_W_DARK"])
        d["TEXT_W_LIGHT"] = list(d["TEXT_W_LIGHT"])
        return d

    def validate(self):
        for k in ("BLIT_BLEND_ENABLE", "DBUF_ENABLE", "FONT_RAM_ENABLE", "FEAT_CORNERS", "FEAT_DSBLIT", "FEAT_ESC",
                  "FEAT_WIDE", "FEAT_OVERLAP", "VIEW_ENABLE", "VIEW_DBL_EN", "CAP_REV_BIT"):
            if getattr(self, k) not in (0, 1):
                raise ElaborationError("%s must be 0 or 1" % k)
        if self.FILL_WORDS not in (400, 512):
            raise ElaborationError("FILL_WORDS must be 400 or 512")
        if self.VIEW_DBL_EN and not self.VIEW_ENABLE:
            raise ElaborationError("VIEW_DBL_EN requires VIEW_ENABLE")
        if self.VIEW_ENABLE:                                                   # C-PAR-2
            if self.FILL_WORDS != 400:
                raise ElaborationError("C-PAR-2: VIEW needs FILL_WORDS 400")
            if self.VIEW_LINE_WORDS <= 0 or self.VIEW_LINE_WORDS % self.FILL_WORDS or self.VIEW_LINE_WORDS > 2048:
                raise ElaborationError("C-PAR-2: VIEW_LINE_WORDS must be a multiple of FILL_WORDS, at most 2048")
            if self.SOC_DECODE_BITS != 10:
                raise ElaborationError("C-IF-5: a VIEW build needs the 10-bit decode")
        for name in ("TEXT_W_DARK", "TEXT_W_LIGHT"):                           # C-PAR-3
            t = getattr(self, name)
            if len(t) != 16 or any((not isinstance(x, int)) or x < 0 or x > 16 for x in t):
                raise ElaborationError("C-PAR-3: %s entries must be 0..16" % name)
        if self.SOC_DECODE_BITS not in (9, 10):
            raise ElaborationError("SOC_DECODE_BITS must be 9 or 10")
        if not isinstance(self.CBLIT_BURST, int) or self.CBLIT_BURST < 0:   # C-PAR-1: accepted, no effect
            raise ElaborationError("CBLIT_BURST must be a non-negative integer")
        return self

    def caps(self):
        """gfx_caps[7:0] = R_GFX_STATUS[24:17] (C-CAP-1)."""
        return (self.FEAT_CORNERS | self.FEAT_DSBLIT << 1 | self.FEAT_ESC << 2 | self.VIEW_ENABLE << 3 |
                self.VIEW_DBL_EN << 4 | self.FEAT_WIDE << 5 | self.FEAT_OVERLAP << 6 | self.CAP_REV_BIT << 7)


# ---------------------------------------------------------------------------------------------------------------------
class Memory:
    """2^25 words; untouched words hold the plan 2.1 pattern."""

    def __init__(self):
        self.w = {}

    def get(self, a):
        a &= MASK25
        v = self.w.get(a)
        return pattern(a) if v is None else v

    def read(self, a, n):
        g = self.w.get
        out = []
        for i in range(n):
            k = (a + i) & MASK25
            v = g(k)
            out.append(pattern(k) if v is None else v)
        return out

    def put(self, a, v):
        self.w[a & MASK25] = v & 0xFFFF

    def load(self, a, words):
        for i, v in enumerate(words):
            self.w[(a + i) & MASK25] = v & 0xFFFF

    def crc32(self):
        blocks = {}
        for a, v in self.w.items():
            blocks.setdefault(a >> 16, []).append((a & 0xFFFF, v))
        crc = 0
        for b in range(512):
            if b in blocks:
                ba = bytearray(_PATTERN_BLOCK)
                for o, v in blocks[b]:
                    ba[2 * o] = v & 0xFF
                    ba[2 * o + 1] = v >> 8
                crc = zlib.crc32(ba, crc)
            else:
                crc = zlib.crc32(_PATTERN_BLOCK, crc)
        return crc & 0xFFFFFFFF


class Port:
    """The p0 master port at request level (C-MEM-1..8) with the plan 2.4 protocol monitor."""

    def __init__(self, mem, monitor):
        self.mem, self.mon, self.log = mem, monitor, []

    def _check(self, kind, addr, n, fill, seq):
        self.log.append((kind, addr & MASK25, n, fill, seq))
        if not 1 <= n <= 512:
            self.mon.violation("C-MEM-5: %s request of length %d (cmd %s)" % (kind, n, seq))
        if fill and kind != "rd":
            self.mon.violation("C-MEM-7: is_fill on a write")

    def read(self, addr, n, seq, fill=False):
        self._check("rd", addr, n, fill, seq)
        if seq is not None:
            self.mon.count(seq, n, 0)
        return self.mem.read(addr, max(n, 0))

    def write(self, addr, words, seq):
        self._check("wr", addr, len(words), False, seq)
        self.mon.count(seq, 0, len(words))
        for i, v in enumerate(words):
            a = (addr + i) & MASK25
            self.mon.wrote(seq, a)
            self.mem.put(a, v)

    def write_const(self, addr, n, value, seq):
        self._check("wc", addr, n, False, seq)
        self.mon.count(seq, 0, n)
        for i in range(n):
            a = (addr + i) & MASK25
            self.mon.wrote(seq, a)
            self.mem.put(a, value)


class Monitor:
    """Write-rectangle, word-count, retirement and protocol monitors (plan 2.4)."""

    def __init__(self):
        self.violations = []
        self.allowed = {}      # seq -> predicate(addr)
        self.ceiling = {}      # seq -> (reads, writes)
        self.counts = {}       # seq -> [reads, writes]
        self.retired = []      # seqs in retirement order

    def violation(self, s):
        self.violations.append(s)

    def count(self, seq, r, w):
        c = self.counts.setdefault(seq, [0, 0])
        c[0] += r
        c[1] += w

    def wrote(self, seq, a):
        ok = self.allowed.get(seq)
        if ok is not None and not ok(a):
            self.violation("write-rectangle: cmd %s wrote 0x%07x" % (seq, a))

    def retire(self, seq):
        if self.retired and seq != self.retired[-1] + 1:
            self.violation("C-RET-1: retirement out of order (%s after %s)" % (seq, self.retired[-1]))
        self.retired.append(seq)
        c = self.counts.get(seq, [0, 0])
        lim = self.ceiling.get(seq)
        if lim is not None and (c[0] > lim[0] or c[1] > lim[1]):
            self.violation("7.3 word ceiling: cmd %s read %d write %d > %s" % (seq, c[0], c[1], lim))


class Cmd:
    __slots__ = ("op", "addr", "w", "h", "fg", "bg", "glyph", "sx", "sy", "glyph_hi", "subop", "rev", "seq", "st")
    FIELDS = (("op", 4), ("addr", 19), ("w", 9), ("h", 9), ("fg", 16), ("bg", 16), ("glyph", 7), ("sx", 2),
              ("sy", 2), ("glyph_hi", 2), ("subop", 6), ("rev", 1))

    def __init__(self, **kw):
        for k, bits in self.FIELDS:
            setattr(self, k, int(kw.get(k, 0)) & ((1 << bits) - 1))
        self.seq = None
        self.st = None


# ---------------------------------------------------------------------------------------------------------------------
class TalosV2:
    def __init__(self, params=None, font_rom=None, mutants=()):
        self.p = (params or Params()).validate()
        self.mut = set(mutants)
        self.mem = Memory()
        self.monitor = Monitor()
        self.port = Port(self.mem, self.monitor)
        # memories the CPU writes (not cleared by any reset, C-RST-3)
        self.clut = [None] * 256                        # C-CBLIT-4: never-written entries are undefined
        self.font = [0] * FONT_RAM_WORDS
        self.font_rom = list(font_rom) if font_rom is not None else [0] * FONT_ROM_WORDS
        self.corners = [0] * 16
        # sticky SoC registers (power-up values of 2.2.2; changed by neither reset)
        self.blt = dict(src_base=0, src_stride=512, dst_base=0, dst_stride=512, key_en=0, key=0,
                        blend_en=0, blend_mode=0, alpha=0, reindex=0)
        self.blt_sel = 0
        self.clut_idx = 0
        self.rc_idx = 0
        self.text_light = 0
        self.dbuf_cpu = 0
        self.font_idx = 0
        self.font_loads = 0
        # SoC command registers (cleared by the CPU reset)
        self.fb_addr = self.fb_size = self.fb_color = self.fb_stall = 0
        # viewer SoC registers
        self.vid_mode_req = 0
        self.vid_switches = 0
        self.view_base = 0
        self.view_stride = 1200
        self.view_ctrl = 0
        # engine state
        self.available = True
        self.queue = []
        self.running = None
        self.gen = None
        self.accepted = 0
        self.retired = 0
        self.fence_count = 0
        self.ovf = 0
        self.seq = 0
        self.disp_buf = 0
        self.flip_pending = 0
        self.pending_fills = []
        self.fill_log = []              # (line, mode) per served request, in service order
        self.fill_done_line = 0
        self.fill_done_inc = 0
        self.fill_seen = 0
        self.lb = [None] * 1024
        self.vlb = [None] * 4096
        self.view_active = 0
        self.view_l = (0, 1200, 0)      # latched base, stride, doubler
        self.late_lines = 0

    # ---------------------------------------------------------------- status outputs
    def idle(self):
        if "M15" in self.mut:
            return int(not self.queue)
        return int((self.accepted - self.retired) & 0xFFFF == 0)

    def free(self):
        return max(0, QUEUE_DEPTH - len(self.queue))

    def full(self):
        return int(len(self.queue) >= QUEUE_DEPTH)

    def caps(self):
        c = self.p.caps()
        if "M31" in self.mut:
            c ^= 1 << 5
        return c

    def status(self):
        return dict(gfx_idle=self.idle(), gfx_fence=self.fence_count & 0xFFFFFFFF, gfx_free=self.free(),
                    gfx_ovf=self.ovf, cmd_full=self.full(), gfx_caps=self.caps(), dbuf_disp_buf=self.disp_buf,
                    dbuf_flip_pending=self.flip_pending, fill_done_line=self.fill_done_line,
                    fill_done_inc=self.fill_done_inc, fill_seen=self.fill_seen, view_active=self.view_active)

    # ---------------------------------------------------------------- MMIO (SoC layer of contract 2.2)
    def _decode(self, off):
        return off & (0x1FC if self.p.SOC_DECODE_BITS == 9 else 0x3FC)

    def mmio_write(self, off, val, repeat=1):
        off = self._decode(off)
        val &= 0xFFFFFFFF
        if off == R["FONT_DATA"] and repeat > 1 and self.p.FONT_RAM_ENABLE:
            n = repeat                                                      # closed form of n identical writes
            if n >= FONT_RAM_WORDS:
                self.font = [val] * FONT_RAM_WORDS
            else:
                for i in range(n):
                    self.font[(self.font_idx + i) % FONT_RAM_WORDS] = val
            tot = self.font_idx + n
            self.font_loads = (self.font_loads + tot // FONT_RAM_WORDS) % 4096
            self.font_idx = tot % FONT_RAM_WORDS
            return
        for _ in range(repeat):
            self._mmio_write1(off, val)

    def _mmio_write1(self, off, val):
        p = self.p
        if off == R["FB_ADDR"]:
            self.fb_addr = val & MASK19
        elif off == R["FB_SIZE"]:
            self.fb_size = val & 0x3FFFF
        elif off == R["FB_COLOR"]:
            self.fb_color = val
        elif off == R["FB_GO"]:
            self.push(**self.decode_go(val))
        elif off == R["BLT_IDX"]:
            self.blt_sel = val & 7
        elif off == R["BLT_DATA"]:
            s, b = self.blt_sel, self.blt
            if s == 0:
                b["src_base"] = val & MASK25
            elif s == 1:
                b["src_stride"] = val & 0x3FF
            elif s == 2:
                b["dst_base"] = val & MASK25
            elif s == 3:
                b["dst_stride"] = val & 0x3FF
            elif s == 4:
                b["key_en"], b["key"] = (val >> 16) & 1, val & 0xFFFF
            elif s == 5:
                b["blend_en"], b["blend_mode"], b["alpha"] = val & 1, (val >> 1) & 7, (val >> 8) & 0xFF
            else:                                                           # 6, and 7 (C-REG-1)
                b["reindex"] = val & 0xFF
            self.blt_sel = s + 1 if s < 6 else 0
        elif off == R["CLUT_IDX"]:
            self.clut_idx = val & 0xFF
        elif off == R["CLUT_DATA"]:
            self.clut[self.clut_idx] = val & 0xFFFF
            self.clut_idx = (self.clut_idx + 1) & 0xFF
        elif off == R["RC_IDX"]:
            self.rc_idx = val & 0xF
        elif off == R["RC_DATA"]:
            self.corners[self.rc_idx] = val & 0x1F
            self.rc_idx = (self.rc_idx + 1) & 0xF
        elif off == R["TEXT_MODE"]:
            self.text_light = val & 1
        elif off == R["DBUF_CPU"]:
            if p.DBUF_ENABLE:                                               # C-REG-3: unobservable otherwise
                self.dbuf_cpu = val & 1
        elif off == R["DBUF_DISP"]:
            if val & 1:
                self.flip_request()
        elif off == R["FONT_CTRL"]:
            if p.FONT_RAM_ENABLE and val & 1:
                self.font_idx = 0
        elif off == R["FONT_IDX"]:
            if p.FONT_RAM_ENABLE:
                self.font_idx = val if val < FONT_RAM_WORDS else 0
        elif off == R["FONT_DATA"]:
            if p.FONT_RAM_ENABLE:
                self.font[self.font_idx] = val
                self.font_idx += 1
                if self.font_idx == FONT_RAM_WORDS:
                    self.font_idx = 0
                    self.font_loads = (self.font_loads + 1) % 4096          # C-REG-2
        elif p.VIEW_ENABLE and off == R["VID_MODE"]:
            self.vid_mode_req = val & 1
        elif p.VIEW_ENABLE and off == R["VIEW_BASE"]:
            self.view_base = val & MASK25
        elif p.VIEW_ENABLE and off == R["VIEW_STRIDE"]:
            self.view_stride = val & 0xFFFF
        elif p.VIEW_ENABLE and off == R["VIEW_CTRL"]:
            self.view_ctrl = val & 1

    def mmio_read(self, off):
        off = self._decode(off)
        p = self.p
        if off == R["FB_GO"]:
            return self.full() | self.idle() << 1
        if off == R["FB_STALL"]:
            return self.fb_stall
        if off == R["TEXT_MODE"]:
            return 0x80000000 | self.text_light
        if off == R["DBUF_CPU"]:
            return (0x80000000 | self.dbuf_cpu) if p.DBUF_ENABLE else 0
        if off == R["DBUF_DISP"]:
            return (0x80000000 | self.flip_pending << 1 | self.disp_buf) if p.DBUF_ENABLE else 0
        if off == R["FONT_CTRL"]:
            return (0x80000000 | self.font_loads << 16 | FONT_RAM_WORDS) if p.FONT_RAM_ENABLE else 0
        if off == R["FONT_IDX"]:
            return self.font_idx if p.FONT_RAM_ENABLE else 0
        if off == R["GFX_FENCE"]:
            return self.fence_count & 0xFFFFFFFF
        if off == R["GFX_STATUS"]:
            return 0x80000000 | self.caps() << 17 | self.idle() << 16 | self.free()
        if off == R["GFX_COUNTS"]:
            return (self.late_lines & 0xFFFF) << 16 | self.ovf
        if p.VIEW_ENABLE:
            if off == R["VID_MODE"]:
                return ((self.vid_switches & 0xFFFF) << 16 | self.vid_mode_req << 2 |
                        int(self.vid_mode_req != self.view_active) << 1 | self.view_active)
            if off == R["VIEW_BASE"]:
                return self.view_base
            if off == R["VIEW_STRIDE"]:
                return self.view_stride
            if off == R["VIEW_CAPS"]:
                return 0x80000000 | self.p.VIEW_DBL_EN << 3
            if off == R["VIEW_CTRL"]:
                return self.view_ctrl
        return 0                                                            # W registers and unknown offsets

    def decode_go(self, v):
        """FB_GO packing (C-IF-1, C-IF-6) with the three held registers."""
        return dict(op=((v >> 14) & 1) << 3 | (v & 7), glyph=(v >> 3) & 0x7F, sx=(v >> 10) & 3, sy=(v >> 12) & 3,
                    glyph_hi=(v >> 15) & 3, subop=((v >> 17) & 0x3F) if self.p.FEAT_ESC else 0, rev=(v >> 23) & 1,
                    addr=self.fb_addr, w=self.fb_size & 0x1FF, h=(self.fb_size >> 9) & 0x1FF,
                    fg=self.fb_color & 0xFFFF, bg=(self.fb_color >> 16) & 0xFFFF)

    def sys_cycles(self, n):
        """n clk_sys cycles pass with no push (FB_STALL counts the full ones; SoC counter)."""
        if self.full():
            self.fb_stall = (self.fb_stall + n) & 0xFFFFFFFF

    # ---------------------------------------------------------------- queue
    def push(self, **f):
        if self.full():                                                     # C-Q-3
            if "M16" not in self.mut:
                self.ovf = min(0xFFFF, self.ovf + 1)
            return False
        c = Cmd(**f)
        c.seq = self.seq
        self.seq += 1
        self.queue.append(c)
        self.accepted += 1
        return True

    def set_mem_available(self, v):
        self.available = bool(v)
        self._service_fills()                                               # fills go ahead of any drawing

    def dispatch(self):
        if self.running is None and self.queue and self.available:
            self._dispatch()

    def _dispatch(self):
        c = self.queue.pop(0)
        self.running = c
        c.st = dict(self.blt)                                               # sticky fields sampled at dispatch
        c.st["text_light"] = self.text_light
        self._arm_monitor(c)
        self.gen = self._exec(c)

    def _retire(self):
        c = self.running
        self.running = None
        self.gen = None
        self.retired += 1
        if c.op == 9 or "M14" in self.mut:
            self.fence_count = (self.fence_count + 1) & 0xFFFFFFFF
        self.monitor.retire(c.seq)

    def step(self, n=1):
        done = 0
        while done < n:
            if not self._one_step():
                break
            done += 1
        return done

    def _one_step(self):
        if not self.available:
            return False
        self._service_fills()
        if self.running is None:
            if not self.queue:
                return False
            self._dispatch()
        try:
            next(self.gen)
        except StopIteration:
            self._retire()
        return True

    def wait_idle(self, limit=50_000_000):
        while self.queue or self.running is not None:
            if not self.available:
                raise ModelHang("wait_idle with the memory unavailable")
            self._one_step()
            limit -= 1
            if limit <= 0:
                raise ModelHang("step limit")
        self._service_fills()

    # ---------------------------------------------------------------- resets
    def reset(self):
        """Engine reset (C-RST-1, -3, -4, C-DBUF-3 kept, C-VIEW-1 mode to UI)."""
        self.queue = []
        self.running = None
        self.gen = None
        self.accepted = self.retired = 0
        self.fence_count = 0
        self.ovf = 0
        self.view_active = 0
        if "M22" in self.mut:
            self.fill_seen = 0
            self.fill_done_line = 0

    def cpu_reset(self):
        """CPU reset: the SoC command registers only; never the engine (C-RST-5)."""
        self.fb_addr = self.fb_size = self.fb_color = self.fb_stall = 0

    # ---------------------------------------------------------------- double buffer, scan-out
    def flip_request(self):
        if not self.p.DBUF_ENABLE:
            return
        if "M13" in self.mut:
            self.disp_buf ^= 1
            return
        self.flip_pending = 1

    def vblank(self):
        if self.p.DBUF_ENABLE and self.flip_pending:
            self.disp_buf ^= 1
            self.flip_pending = 0
        if self.p.VIEW_ENABLE:                                              # C-VIEW-1 latch
            en = self.vid_mode_req
            if en != self.view_active:
                self.vid_switches += 1
            self.view_active = en
            dbl = self.view_ctrl if self.p.VIEW_DBL_EN else 0
            self.view_l = (self.view_base, self.view_stride, dbl)

    def fill_request(self, line):
        line &= 0x3FF
        if "M23" in self.mut and self.pending_fills:
            return
        self.pending_fills.append(line)
        self._service_fills()

    def _service_fills(self):
        while self.pending_fills and self.available:
            n = self.pending_fills.pop(0)
            if self.view_active:
                self._view_fill(n)
            else:
                self._ui_fill(n)

    def _ui_fill(self, n):
        fw = self.p.FILL_WORDS - (1 if "M17" in self.mut else 0)
        base = 512 * n
        if self.disp_buf and (n < 360 or "M21" in self.mut):
            base += BUF1
        words = self.port.read(base, fw, None, fill=True)
        for i, v in enumerate(words):
            self.lb[(n & 1) << 9 | (i & 0x1FF)] = v
        self._fill_done(n, "ui")

    def _view_fill(self, n):
        base, stride, dbl = self.view_l
        if "M20" in self.mut:
            stride = 1200
        p = n >> 1 if dbl else n
        start = (base + p * stride) & MASK25
        fw, vlw = self.p.FILL_WORDS, self.p.VIEW_LINE_WORDS
        i = 0
        for _ in range(vlw // fw):
            words = self.port.read((start + i) & MASK25, fw, None, fill=True)
            for v in words:
                self.vlb[(n & 1) << 11 | (i & 0x7FF)] = v
                i += 1
        self._fill_done(n, "view")

    def _fill_done(self, n, mode):
        self.fill_done_line = n
        self.fill_done_inc += 1
        self.fill_seen = 1
        self.fill_log.append((n, mode))

    # ---------------------------------------------------------------- address helpers
    def _cpu_buf(self):
        return self.dbuf_cpu if self.p.DBUF_ENABLE else 0

    def _fo_segs(self, first, n, buf):
        """Segments (phys, length, offset-in-row) of one frame-offset row of n words starting at 19-bit `first`."""
        first &= MASK19
        if n <= 0:
            return []
        if buf and "M32" in self.mut:
            segs, a, off = [], first, 0
            while off < n:
                moved = (a < DBUF_LIMIT)
                k = 1
                while off + k < n and ((a + k) & MASK19 < DBUF_LIMIT) == moved and (a + k) < FRAME_MOD:
                    k += 1
                segs.append((a + (BUF1 if moved else 0), k, off))
                a = (a + k) & MASK19
                off += k
            return segs
        if buf and first < DBUF_LIMIT:                                      # C-DBUF-1: the row moves whole
            return [(first + BUF1, n, 0)]
        segs, a, off = [], first, 0
        while n > 0:
            k = min(n, FRAME_MOD - a)
            segs.append((a, k, off))
            a = (a + k) & MASK19
            off += k
            n -= k
        return segs

    def _bc_segs(self, start, n):
        """Blit-class row (modulo 2^25), split at the 2^25 wrap."""
        start &= MASK25
        if "M12" in self.mut and self._cpu_buf():
            start = (start + BUF1) & MASK25
        segs, a, off = [], start, 0
        while n > 0:
            k = min(n, (1 << 25) - a)
            segs.append((a, k, off))
            a = (a + k) & MASK25
            off += k
            n -= k
        return segs

    # request generators: perform one request, then yield (one engine step)
    def _rd(self, segs):
        out = []
        for a, k, _ in segs:
            out += self.port.read(a, k, self.running.seq)
            yield
        return out

    def _wr(self, segs, words):
        for a, k, off in segs:
            self.port.write(a, words[off:off + k], self.running.seq)
            yield

    def _wc(self, segs, value):
        for a, k, _ in segs:
            self.port.write_const(a, k, value, self.running.seq)
            yield

    # ---------------------------------------------------------------- monitors armed per command
    def _arm_monitor(self, c):
        op, p, st = c.op, self.p, c.st
        mon = self.monitor
        noop = (op in (9, 12, 13, 14, 15) or (op == 10 and not p.FEAT_CORNERS) or (op == 11 and not p.FEAT_DSBLIT))
        if noop:
            mon.allowed[c.seq] = lambda a: False
            mon.ceiling[c.seq] = (0, 0)
            return
        if op in FRAME_OFFSET_OPS:
            if op == 2:
                w, h = CHAR_EXTENT[c.sx], CHAR_EXTENT[c.sy]
            elif op == 0:
                w, h = c.w, 1
            else:
                w, h = c.w, c.h
            offs = set(((c.addr + 512 * y + x) & MASK19) for y in range(h) for x in range(w))

            def ok(a, offs=offs):
                if a < FRAME_MOD:
                    return a in offs
                if BUF1 <= a < BUF1 + FRAME_MOD:
                    return (a - BUF1) in offs
                return False
            mon.allowed[c.seq] = ok
            E = w * h
            if op == 8 or op == 10:
                r = min(c.glyph, 15)
                cuts = sum(self.corners[r - k] for k in range(r))
                mon.ceiling[c.seq] = (0, (E if op == 8 else 0) + 4 * cuts)
            elif op == 3:
                mon.ceiling[c.seq] = (E, E)
            else:
                mon.ceiling[c.seq] = (0, E)
            return
        # blit class
        if op == 6:
            (nx, dx), (ny, dy) = SCALE_RATIO[c.sx], SCALE_RATIO[c.sy]
            w, h = min(127, c.w * dx // nx), min(127, c.h * dy // ny)
            rd = w * h
        elif op == 11:
            (nx, dx), (ny, dy) = DSB_RATIO[c.sx], DSB_RATIO[c.sy]
            w, h = min(127, c.w * nx // dx), min(127, c.h * ny // dy)
            rd = 4 * w * h
        else:
            w, h = c.w, c.h
            pre = op == 4 and (st["key_en"] or (p.BLIT_BLEND_ENABLE and st["blend_en"]))
            rd = (2 if pre else 1) * w * h
        base = st["dst_base"] + c.addr
        ds = st["dst_stride"]
        offs = set(((base + y * ds + x) & MASK25) for y in range(h) for x in range(w))
        mon.allowed[c.seq] = (lambda a, offs=offs: a in offs) if "M12" not in self.mut else None
        mon.ceiling[c.seq] = (rd, w * h)

    # ---------------------------------------------------------------- commands
    def _exec(self, c):
        op, p = c.op, self.p
        if op == 0:
            yield from self._rect(c, 1)
        elif op == 1:
            yield from self._rect(c, c.h)
        elif op == 2:
            yield from self._char(c)
        elif op == 3:
            yield from self._copy(c)
        elif op == 4:
            yield from self._blit(c, "blit")
        elif op == 5:
            yield from self._bar(c)
        elif op == 6:
            yield from self._sblit(c)
        elif op == 7:
            yield from self._blit(c, "cblit")
        elif op == 8:
            yield from self._rrect(c, True)
        elif op == 10 and p.FEAT_CORNERS:
            yield from self._rrect(c, False)
        elif op == 11 and p.FEAT_DSBLIT:
            yield from self._dsblit(c)
        # FENCE (9), reserved 12..14, ESC (15, every sub-opcode a NOP), features off: no memory access (C-OP-1)

    def _rect(self, c, h):
        w = c.w - (1 if "M1" in self.mut and c.w else 0)
        if w == 0 or h == 0:
            if "M18" in self.mut and h:
                self.port.write_const(c.addr, 0, c.fg, c.seq)
                yield
            return
        for y in range(h):
            yield from self._wc(self._fo_segs(c.addr + 512 * y, w, self._cpu_buf()), c.fg)

    def _bar(self, c):
        w, h = c.w, c.h
        if w == 0 or h == 0:
            return
        L = (c.glyph_hi & 3) << 7 | c.glyph
        if "M2" in self.mut:
            top = h - L                                                     # may be negative: paints above
        else:
            top = h - min(L, h)
        for y in range(min(0, top), h):
            colour = c.fg if y >= top else c.bg
            yield from self._wc(self._fo_segs(c.addr + 512 * y, w, self._cpu_buf()), colour)

    # -- text
    def glyph_index(self, c):
        if self.p.FONT_RAM_ENABLE:
            code = ((c.glyph_hi & 1) << 7 | c.glyph) if "M3" not in self.mut else c.glyph
            if 0x20 <= code <= 0x7E:
                return code - 0x20
            if code >= 0xA0:
                return code - 0xA0 + 95
            return 0
        code = c.glyph
        return code - 0x20 if 0x20 <= code <= 0x7E else 0

    def coverage(self, g, r, col):
        idx = 32 * g + 2 * r + (col >> 3)
        mem = self.font if self.p.FONT_RAM_ENABLE else self.font_rom
        word = mem[idx] if idx < len(mem) else 0
        return (word >> (4 * (col & 7))) & 0xF

    def text_table(self, light):
        dark, lt = self.p.TEXT_W_DARK, self.p.TEXT_W_LIGHT
        if "M25" in self.mut:
            dark = (0, 4, 6, 7, 8, 10, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16)
        if "M4" in self.mut:
            dark, lt = lt, dark
        return lt if light else dark

    def mix(self, fg, bg, wt):
        """C-CHAR-3 on the 5/6/5 fields."""
        out = 0
        rnd = 8 if "M5" in self.mut else 0
        for sh, m in ((11, 31), (5, 63), (0, 31)):
            f, b = (fg >> sh) & m, (bg >> sh) & m
            out |= ((f * wt + b * (16 - wt) + rnd) // 16) << sh
        return out

    def _char(self, c):
        g = self.glyph_index(c)
        T = self.text_table(c.st["text_light"])
        (nx, dx), (ny, dy) = SCALE_RATIO[c.sx], SCALE_RATIO[c.sy]
        ex, ey = CHAR_EXTENT[c.sx], CHAR_EXTENT[c.sy]
        for j in range(ey):
            r = j * ny // dy
            row = [self.mix(c.fg, c.bg, T[self.coverage(g, r, i * nx // dx)]) for i in range(ex)]
            yield from self._wr(self._fo_segs(c.addr + 512 * j, ex, self._cpu_buf()), row)

    # -- COPY / BLIT / CBLIT (shared row engine)
    def _blend(self, b, f, mode, a):
        out = 0
        for sh, m in ((11, 31), (5, 63), (0, 31)):
            bc, fc = (b >> sh) & m, (f >> sh) & m
            if mode == 0:
                v = (fc * a + bc * ((255 if "M6" in self.mut else 256) - a)) // 256
            elif mode == 1:
                v = (bc + fc) // 2
            elif mode == 2:
                v = min(m, bc + fc)
            elif mode == 3:
                v = bc - fc if fc <= bc else 0
            else:
                v = min(m, bc + fc // 4)
            out |= (v & m) << sh
        return out

    def _copy(self, c):
        yield from self._rows(c, "copy")

    def _blit(self, c, kind):
        yield from self._rows(c, kind)

    def _rows(self, c, kind):
        p, st = self.p, c.st
        w, h = c.w, c.h
        if p.FEAT_WIDE and "M26" in self.mut:
            w &= 127
        if w == 0 or h == 0:
            return
        S = (c.fg & 7) << 16 | c.bg
        key = kind == "blit" and st["key_en"] and "M7" not in self.mut
        blend = kind == "blit" and p.BLIT_BLEND_ENABLE and st["blend_en"]
        pre = kind == "blit" and (st["key_en"] or blend)
        rev = c.rev and "M29" not in self.mut
        order = range(h - 1, -1, -1) if rev else range(h)
        snapshot = (p.FEAT_OVERLAP and "M28" not in self.mut and
                    (kind == "copy" or (kind == "blit" and st["src_stride"] == st["dst_stride"] >= w)))

        def segs(y, buf):
            if kind == "copy":
                return self._fo_segs(S + 512 * y, w, buf), self._fo_segs(c.addr + 512 * y, w, buf)
            return (self._bc_segs(st["src_base"] + S + y * st["src_stride"], w),
                    self._bc_segs(st["dst_base"] + c.addr + y * st["dst_stride"], w))

        def compute(src, dst):
            if kind == "cblit":
                tab = self.clut
                ri = 0 if "M9" in self.mut else st["reindex"]
                return [(tab[(s + ri) & 0xFF] or 0) for s in src]
            out = []
            for i, s in enumerate(src):
                if key and s == st["key"]:
                    out.append(dst[i])
                elif blend:
                    out.append(self._blend(dst[i], s, st["blend_mode"], st["alpha"]))
                else:
                    out.append(s)
            return out

        chunk = None
        if "M19" in self.mut:
            chunk = 1
        if snapshot:
            saved = []
            for y in order:
                buf = self._cpu_buf()
                ss, ds = segs(y, buf)
                src = yield from self._rd(ss)
                dst = (yield from self._rd(ds)) if pre else None
                saved.append((ds, src, dst))
            for ds, src, dst in saved:
                yield from self._wr(ds, compute(src, dst))
            return
        for y in order:
            buf = self._cpu_buf()                                           # once per row (C-DBUF-4)
            ss, ds = segs(y, buf)
            if chunk:
                # mutant: interleave word reads and writes inside the row
                sw = [(a + o, 1, o) for a, k, o0 in ss for o in range(k)]
                dw = [(a + o, 1, o0 + o) for a, k, o0 in ds for o in range(k)]
                for i in range(len(sw)):
                    sv = yield from self._rd([(sw[i][0], 1, 0)])
                    dv = (yield from self._rd([(dw[i][0], 1, 0)])) if pre else [0]
                    yield from self._wr([(dw[i][0], 1, 0)], compute(sv, dv))
                continue
            src = yield from self._rd(ss)                                   # C-ORD-1: the whole row first
            dst = (yield from self._rd(ds)) if pre else None
            yield from self._wr(ds, compute(src, dst))

    # -- SBLIT
    def _sblit(self, c):
        st = c.st
        (nx, dx), (ny, dy) = SCALE_RATIO[c.sx], SCALE_RATIO[c.sy]
        ew = min(127, c.w * dx // nx)
        eh = c.h * dy // ny
        if "M8" not in self.mut:
            eh = min(127, eh)
        if ew == 0 or eh == 0:
            return
        S = (c.fg & 7) << 16 | c.bg
        span = (ew - 1) * nx // dx + 1
        if "M30" in self.mut:
            span = max(1, span - 1)
        for j in range(eh):
            Y = j * ny // dy
            src = yield from self._rd(self._bc_segs(st["src_base"] + S + Y * st["src_stride"], span))
            src = src + [0] * (span + 1 - len(src))
            row = [src[i * nx // dx] for i in range(ew)]
            yield from self._wr(self._bc_segs(st["dst_base"] + c.addr + j * st["dst_stride"], ew), row)

    # -- DSBLIT
    def _dsblit(self, c):
        st = c.st
        (nx, dx), (ny, dy) = DSB_RATIO[c.sx], DSB_RATIO[c.sy]
        ew, eh = min(127, c.w * nx // dx), min(127, c.h * ny // dy)
        if ew == 0 or eh == 0:
            return
        S = (c.fg & 7) << 16 | c.bg
        span = (ew - 1) * dx // nx + 2
        trunc = "M11" in self.mut
        for j in range(eh):
            Y = j * dy // ny
            base = st["src_base"] + S + Y * st["src_stride"]
            if 2 * span <= 4 * ew:                                          # one span per source row
                r0 = yield from self._rd(self._bc_segs(base, span))
                r1 = yield from self._rd(self._bc_segs(base + st["src_stride"], span))
            else:                                                           # sparse ratio: only the tap pairs
                r0, r1 = [0] * span, [0] * span
                for i in range(ew):
                    X = i * dx // nx
                    r0[X:X + 2] = yield from self._rd(self._bc_segs(base + X, 2))
                    r1[X:X + 2] = yield from self._rd(self._bc_segs(base + st["src_stride"] + X, 2))
            row = []
            for i in range(ew):
                X = i * dx // nx
                taps = (r0[X], r0[X + 1], r1[X], r1[X + 1])
                out = 0
                for sh, m in ((11, 31), (5, 63), (0, 31)):
                    s = sum((t >> sh) & m for t in taps)
                    out |= ((s // 4) if trunc else ((s + 2) // 4)) << sh
                row.append(out)
            yield from self._wr(self._bc_segs(st["dst_base"] + c.addr + j * st["dst_stride"], ew), row)

    # -- RRECT / CORNERS
    def _rrect(self, c, fill):
        w, h = c.w, c.h
        if w == 0 or h == 0:
            return
        r = min(c.glyph, 15)
        colour = c.fg if "M10" in self.mut else c.bg
        for y in range(h):
            buf = self._cpu_buf()                                           # once per row, fill + corner words (C-DBUF-4 v0.3)
            rowa = c.addr + 512 * y
            left = self._fo_segs(rowa, w, buf)
            if fill:
                yield from self._wc(left, c.fg)
            for k in range(r):
                if y not in (k, h - 1 - k):
                    continue
                cut = min(self.corners[r - k], w)                           # clamp: C-GEN-2 safety out of domain
                if cut == 0:
                    continue
                # write [0, cut) and [w - cut, w)
                for lo in (0, w - cut):
                    segs = [(a + max(lo - o, 0), min(o + k2, lo + cut) - max(o, lo), max(o, lo))
                            for a, k2, o in left if o < lo + cut and o + k2 > lo]
                    yield from self._wc(segs, colour)


# ---------------------------------------------------------------------------------------------------------------------
# Vector replay (plan 2.1 format, see model/gen_vectors.py for the writer)

def build_engine(vec, mutants=()):
    pd = dict(vec["params"])
    p = Params(**pd)
    init = vec.get("init", {})
    rom = b64_to_words32(init["font_rom"]) if init.get("font_rom") else None
    e = TalosV2(p, font_rom=rom, mutants=mutants)
    for a, s in init.get("regions", []):
        e.mem.load(a, b64_to_words(s))
    if init.get("clut") is not None:
        e.clut = list(init["clut"])
    if init.get("font") is not None:
        e.font = b64_to_words32(init["font"])
    if init.get("corners") is not None:
        e.corners = list(init["corners"])
    return e


def run_vector(vec, mutants=()):
    res = dict(reads=[], accepted=[], elaboration_error=False)
    try:
        e = build_engine(vec, mutants)
    except ElaborationError as ex:
        res["elaboration_error"] = True
        res["error"] = str(ex)
        return res
    for act in vec["actions"]:
        (k, v), = act.items()
        if k == "mmio_w":
            e.mmio_write(v[0], v[1], v[2] if len(v) > 2 else 1)
        elif k == "mmio_r":
            res["reads"].append(e.mmio_read(v))
        elif k == "push":
            f = dict(v)
            n = f.pop("repeat", 1)
            res["accepted"].append(sum(e.push(**f) for _ in range(n)))
        elif k == "mem_available":
            e.set_mem_available(v)
        elif k == "step":
            e.step(v)
        elif k == "dispatch":
            e.dispatch()
        elif k == "wait_idle":
            e.wait_idle()
        elif k == "fence":
            e.push(op=9)
            e.wait_idle()
        elif k == "fill":
            e.fill_request(v)
        elif k == "vblank":
            e.vblank()
        elif k == "flip":
            e.flip_request()
        elif k == "reset":
            e.reset()
        elif k == "cpu_reset":
            e.cpu_reset()
        elif k == "sys_cycles":
            e.sys_cycles(v)
        elif k == "late_lines":
            e.late_lines = v
        elif k == "text_light":
            e.mmio_write(R["TEXT_MODE"], v)
        elif k == "dbuf_cpu":
            e.mmio_write(R["DBUF_CPU"], v)
        else:
            raise ValueError("unknown action " + k)
    ex = vec.get("expect", {})
    res["regions"] = [[a, words_to_b64(e.mem.read(a, n))] for a, n in vec.get("observe", {}).get("regions", [])]
    res["lb"] = [[a, words_to_b64([x if x is not None else 0 for x in e.lb[a:a + n]])]
                 for a, n in vec.get("observe", {}).get("lb", [])]
    res["vlb"] = [[a, words_to_b64([x if x is not None else 0 for x in e.vlb[a:a + n]])]
                  for a, n in vec.get("observe", {}).get("vlb", [])]
    res["crc32"] = e.mem.crc32() if ex.get("crc32", 0) is not None else None
    res["fills"] = [list(f) for f in e.fill_log]
    st = e.status()
    res["status"] = st
    res["violations"] = list(e.monitor.violations)
    res["retired"] = len(e.monitor.retired)
    res["engine"] = e
    return res


def compare(vec, res):
    """-> list of mismatch strings (empty = pass). Fields with value None in the expectation are FREE."""
    ex = vec["expect"]
    bad = []
    if ex.get("elaboration_error", False) != res["elaboration_error"]:
        return ["elaboration_error expected %s got %s" % (ex.get("elaboration_error"), res["elaboration_error"])]
    if res["elaboration_error"]:
        return bad
    if res["violations"]:
        bad.append("monitor: " + "; ".join(res["violations"][:3]))
    for key in ("regions", "lb", "vlb"):
        for (a, s), (a2, s2) in zip(ex.get(key, []), res[key]):
            if s is None:
                continue
            if s != s2:
                w1, w2 = b64_to_words(s), b64_to_words(s2)
                i = next(i for i in range(len(w1)) if w1[i] != w2[i])
                bad.append("%s at 0x%x+%d: expected 0x%04x got 0x%04x" % (key, a, i, w1[i], w2[i]))
    if ex.get("crc32") is not None and ex["crc32"] != res["crc32"]:
        bad.append("crc32 expected %08x got %08x" % (ex["crc32"], res["crc32"]))
    for i, (x, y) in enumerate(zip(ex.get("reads", []), res["reads"])):
        if x is not None and x != y:
            bad.append("read %d expected 0x%x got 0x%x" % (i, x, y))
    if "accepted" in ex and ex["accepted"] != res["accepted"]:
        bad.append("accepted %s != %s" % (ex["accepted"], res["accepted"]))
    if ex.get("fills") is not None and vec.get("fills_merge_ok"):           # C-FILL-3: n, n may be served once
        dd = lambda fl: [f for i, f in enumerate(fl) if i == 0 or f != fl[i - 1]]   # noqa: E731
        if dd(ex["fills"]) != dd(res["fills"]):
            bad.append("fills %s != %s (consecutive duplicates merged)" % (ex["fills"][:6], res["fills"][:6]))
    elif ex.get("fills") is not None and ex["fills"] != res["fills"]:
        bad.append("fills %s != %s" % (ex["fills"][:6], res["fills"][:6]))
    rw = vec.get("row_whole")
    if rw is not None:                                                      # C-DBUF-4: each row whole in one buffer
        e = res["engine"]
        A, w, h, fg = rw
        for y in range(h):
            r0 = e.mem.read(A + 512 * y, w)
            r1 = e.mem.read(BUF1 + A + 512 * y, w)
            if not (all(x == fg for x in r0) or all(x == fg for x in r1)):
                bad.append("C-DBUF-4: row %d split or missing" % y)
                break
    for k, v in (ex.get("status") or {}).items():
        if v is not None and res["status"].get(k) != v:
            bad.append("status %s expected %s got %s" % (k, v, res["status"].get(k)))
    return bad
