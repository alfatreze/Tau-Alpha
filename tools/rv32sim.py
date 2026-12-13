#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""rv32sim: a small RV32IM instruction-set simulator for the host firmware tests.

CONTRACT (derived from its callers: sim/test_*.py, tools/player2/*.py, tools/host/*.c)
  Command line:   rv32sim.py [--dev=MODEL.py] [--count] [--max=N] ELF [DATAFILE]
      ELF       a 32-bit little-endian RISC-V executable; every PT_LOAD segment is copied to its virtual address
      DATAFILE  optional; its bytes are the "file" the guest reads through the host window (empty when absent)
      --dev=    a Python file exposing load(off) -> int and store(off, value); it answers the device window
      --count   accepted for compatibility; the instruction count is always reported
      --max=N   stop after N instructions (default 4,000,000,000)
  Output:  the guest's console bytes go to stdout, written line by line and flushed at each newline (so a run that is
           killed still shows its finished lines). One summary line goes to stderr at the end:
           "[1,234 instructions, exit 0]" (callers match the regex  \\[([\\d,]+) instructions ).
  Exit code: the code the guest wrote to the exit register; 2 usage error, 3 simulator fault (bad access, illegal
           instruction; a message goes to stderr), 4 EBREAK, 5 instruction limit reached.
  Memory:  one flat 16 MiB RAM at 0x00000000 (little endian). Anything else below 0xF0000000 is a fault.
  Host window at 0xF0000000 (word accesses):
      +0x00 store: console byte (low 8 bits)       +0x04 store: halt, value = exit code
      +0x10 store: DMA destination (RAM address)   +0x14 store: DMA source (offset into the data file)
      +0x18 store n: copy up to n bytes file[src:src+n] to RAM[dst:], clipped at the end of the file;
            load: the number of bytes the last copy moved
      +0x1C load: size of the data file in bytes
  Device window at 0xF0001000..0xF0001FFF: a load calls dev.load(address & 0xFFF), a store calls
      dev.store(address & 0xFFF, value); without --dev loads give 0 and stores are ignored. Word accesses are the
      supported ones (a narrower load is taken from the word at the aligned offset).
  CSRs: cycle, time, instret (and their high halves) read as the instruction count; other CSRs read 0, writes are ignored.
  ECALL halts with the exit code in a0.
  Python API used by the tests: Machine() with attributes dev, blob, icount; load_elf(path); run(max_instr=...) which
      keeps the main loop in the form "while n < max_instr: n += 1" with the current address in the local `pc`
      (sim/test_p2_icache.py, test_p2_lw_guard.py and tools/player2/icache_sweep.py patch that text to add models).
"""
import importlib.util
import struct
import sys

MEMSZ = 16 << 20
MASK = 0xFFFFFFFF
HOST = 0xF0000000
DEVWIN = 0xF0001000
DEFAULT_MAX = 4_000_000_000


class SimError(Exception):
    pass


# instruction kinds (the first element of a decoded tuple)
(ADDI, LW, SW, BEQ, BNE, BLT, BGE, BLTU, BGEU, ADD, JAL, JALR, LUI, AUIPC, SLLI, SRLI, SRAI, ANDI, ORI, XORI, SLTI,
 SLTIU, LB, LBU, LH, LHU, SB, SH, SUB, SLL, SLT, SLTU, XOR, SRL, SRA, OR, AND, MUL, MULH, MULHSU, MULHU, DIV, DIVU,
 REM, REMU, NOP, ECALL, EBREAK, CSR, BAD) = range(50)

_OP = {  # (funct7, funct3) of the register-register group
    (0x00, 0): ADD, (0x20, 0): SUB, (0x00, 1): SLL, (0x00, 2): SLT, (0x00, 3): SLTU, (0x00, 4): XOR,
    (0x00, 5): SRL, (0x20, 5): SRA, (0x00, 6): OR, (0x00, 7): AND,
    (0x01, 0): MUL, (0x01, 1): MULH, (0x01, 2): MULHSU, (0x01, 3): MULHU,
    (0x01, 4): DIV, (0x01, 5): DIVU, (0x01, 6): REM, (0x01, 7): REMU,
}
_PURE = {ADDI, ADD, LUI, AUIPC, SLLI, SRLI, SRAI, ANDI, ORI, XORI, SLTI, SLTIU, SUB, SLL, SLT, SLTU, XOR, SRL, SRA, OR, AND,
         MUL, MULH, MULHSU, MULHU, DIV, DIVU, REM, REMU, LB, LBU, LH, LHU, LW}


def _sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def decode(ins):
    """one instruction word -> (kind, rd, rs1, rs2, imm); instructions that only write x0 become NOP"""
    op = ins & 0x7F
    rd = (ins >> 7) & 31
    f3 = (ins >> 12) & 7
    rs1 = (ins >> 15) & 31
    rs2 = (ins >> 20) & 31
    f7 = ins >> 25
    kind = BAD
    imm = 0
    if op == 0x13:
        imm = _sext(ins >> 20, 12)
        if f3 == 0: kind = ADDI
        elif f3 == 2: kind = SLTI
        elif f3 == 3: kind = SLTIU
        elif f3 == 4: kind = XORI
        elif f3 == 6: kind = ORI
        elif f3 == 7: kind = ANDI
        elif f3 == 1 and f7 == 0: kind = SLLI; imm = rs2
        elif f3 == 5 and f7 == 0: kind = SRLI; imm = rs2
        elif f3 == 5 and f7 == 0x20: kind = SRAI; imm = rs2
    elif op == 0x33:
        kind = _OP.get((f7, f3), BAD)
    elif op == 0x03:
        imm = _sext(ins >> 20, 12)
        kind = {0: LB, 1: LH, 2: LW, 4: LBU, 5: LHU}.get(f3, BAD)
    elif op == 0x23:
        imm = _sext(((ins >> 25) << 5) | ((ins >> 7) & 31), 12)
        kind = {0: SB, 1: SH, 2: SW}.get(f3, BAD)
    elif op == 0x63:
        imm = _sext(((ins >> 31) << 12) | (((ins >> 7) & 1) << 11) | (((ins >> 25) & 0x3F) << 5) | (((ins >> 8) & 15) << 1), 13)
        kind = {0: BEQ, 1: BNE, 4: BLT, 5: BGE, 6: BLTU, 7: BGEU}.get(f3, BAD)
    elif op == 0x37:
        kind = LUI; imm = ins & 0xFFFFF000
    elif op == 0x17:
        kind = AUIPC; imm = ins & 0xFFFFF000
    elif op == 0x6F:
        kind = JAL
        imm = _sext(((ins >> 31) << 20) | (((ins >> 12) & 0xFF) << 12) | (((ins >> 20) & 1) << 11) | (((ins >> 21) & 0x3FF) << 1), 21)
    elif op == 0x67 and f3 == 0:
        kind = JALR; imm = _sext(ins >> 20, 12)
    elif op == 0x0F:
        kind = NOP
    elif op == 0x73:
        if f3 == 0:
            kind = ECALL if (ins >> 20) == 0 else EBREAK if (ins >> 20) == 1 else BAD
        else:
            kind = CSR; imm = ins >> 20
            return (kind, rd, rs1, f3, imm)
    if kind in _PURE and rd == 0:
        kind = NOP
    return (kind, rd, rs1, rs2, imm)


class Machine:
    def __init__(self):
        self.mem = bytearray(MEMSZ)
        self.m32 = memoryview(self.mem).cast("I")
        self.m16 = memoryview(self.mem).cast("H")
        self.x = [0] * 32
        self.pc = 0
        self.dev = None
        self.blob = b""
        self.icount = 0
        self.exit_code = None
        self.dma_dst = self.dma_src = self.dma_len = 0
        self.halted = False
        self.dec = {}
        self.line = bytearray()

    # ---- loading -----------------------------------------------------------------------------------------------
    def load_elf(self, path):
        with open(path, "rb") as f:
            d = f.read()
        if d[:4] != b"\x7fELF" or d[4] != 1 or d[5] != 1:
            raise SimError("not a 32-bit little-endian ELF: %s" % path)
        entry, phoff = struct.unpack_from("<II", d, 24)
        phentsize, phnum = struct.unpack_from("<HH", d, 42)
        for i in range(phnum):
            ptype, off, va, pa, filesz, memsz, flags, align = struct.unpack_from("<8I", d, phoff + i * phentsize)
            if ptype != 1:
                continue
            if va + memsz > MEMSZ:
                raise SimError("segment at 0x%X (+0x%X) does not fit in RAM" % (va, memsz))
            self.mem[va:va + filesz] = d[off:off + filesz]
        self.pc = entry
        return entry

    # ---- console ------------------------------------------------------------------------------------------------
    def _putc(self, b):
        self.line.append(b)
        if b == 10:
            self._flush()

    def _flush(self):
        if self.line:
            sys.stdout.write(self.line.decode("latin-1"))
            sys.stdout.flush()
            self.line = bytearray()

    # ---- slow-path memory access (unaligned, host window, device window, faults) -------------------------------------------
    def _ld(self, ea, size):
        if ea < MEMSZ:
            if ea + size > MEMSZ:
                raise SimError("load of %d bytes at 0x%08X leaves RAM (pc 0x%08X)" % (size, ea, self.pc))
            return int.from_bytes(self.mem[ea:ea + size], "little")
        off = ea - HOST
        if 0 <= off < 0x1000:
            w = {0x10: self.dma_dst, 0x14: self.dma_src, 0x18: self.dma_len, 0x1C: len(self.blob), 0x00: 0, 0x04: 0}.get(off & ~3)
            if w is None:
                raise SimError("load from unknown host register 0x%08X (pc 0x%08X)" % (ea, self.pc))
            return (w >> (8 * (ea & 3))) & ((1 << (8 * size)) - 1)
        if DEVWIN <= ea < DEVWIN + 0x1000:
            w = int(self.dev.load(ea & 0xFFC)) & MASK if self.dev is not None else 0
            return (w >> (8 * (ea & 3))) & ((1 << (8 * size)) - 1)
        raise SimError("load from unmapped address 0x%08X (pc 0x%08X)" % (ea, self.pc))

    def _st(self, ea, size, val):
        if ea < MEMSZ:
            if ea + size > MEMSZ:
                raise SimError("store of %d bytes at 0x%08X leaves RAM (pc 0x%08X)" % (size, ea, self.pc))
            self.mem[ea:ea + size] = (val & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
            return
        off = ea - HOST
        if 0 <= off < 0x1000:
            if off == 0x00:
                self._putc(val & 255)
            elif off == 0x04:
                self.exit_code = val & MASK
                self.halted = True
            elif off == 0x10:
                self.dma_dst = val & MASK
            elif off == 0x14:
                self.dma_src = val & MASK
            elif off == 0x18:
                src, dst = self.dma_src, self.dma_dst
                k = max(0, min(val & MASK, len(self.blob) - src)) if src <= len(self.blob) else 0
                if dst + k > MEMSZ:
                    raise SimError("host copy to 0x%08X (+%d) leaves RAM (pc 0x%08X)" % (dst, k, self.pc))
                self.mem[dst:dst + k] = self.blob[src:src + k]
                self.dma_len = k
            else:
                raise SimError("store to unknown host register 0x%08X (pc 0x%08X)" % (ea, self.pc))
            return
        if DEVWIN <= ea < DEVWIN + 0x1000:
            if self.dev is not None:
                self.dev.store(ea & 0xFFC if size == 4 else ea & 0xFFF, val & ((1 << (8 * size)) - 1))
            return
        raise SimError("store to unmapped address 0x%08X (pc 0x%08X)" % (ea, self.pc))

    # ---- the interpreter ------------------------------------------------------------------------------------------------
    def run(self, max_instr=DEFAULT_MAX):
        try:
            return self._run(max_instr)
        finally:
            self._flush()

    def _run(self, max_instr):
        """runs until the guest halts or max_instr instructions retired; returns the exit code (None at the limit)"""
        x = self.x
        mem = self.mem
        m32 = self.m32
        m16 = self.m16
        dec = self.dec
        pc = self.pc
        n = 0
        M = MASK
        S = 0x80000000
        self.halted = False
        while n < max_instr:
            n += 1
            if pc & 3 or pc >= MEMSZ:
                self.pc = pc; self.icount = n
                raise SimError("instruction fetch from 0x%08X" % pc)
            ins = m32[pc >> 2]
            d = dec.get(ins)
            if d is None:
                d = dec[ins] = decode(ins)
            k, rd, a, b, imm = d
            if k == ADDI:
                x[rd] = (x[a] + imm) & M
                pc += 4
            elif k == LW:
                ea = (x[a] + imm) & M
                if ea & 3 or ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    x[rd] = self._ld(ea, 4)
                else:
                    x[rd] = m32[ea >> 2]
                pc += 4
            elif k == SW:
                ea = (x[a] + imm) & M
                if ea & 3 or ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    self._st(ea, 4, x[b])
                    if self.halted:
                        pc += 4
                        break
                else:
                    m32[ea >> 2] = x[b]
                pc += 4
            elif k == BNE:
                pc = (pc + imm) & M if x[a] != x[b] else pc + 4
            elif k == BEQ:
                pc = (pc + imm) & M if x[a] == x[b] else pc + 4
            elif k == ADD:
                x[rd] = (x[a] + x[b]) & M
                pc += 4
            elif k == BLT:
                pc = (pc + imm) & M if (x[a] ^ S) < (x[b] ^ S) else pc + 4
            elif k == BGE:
                pc = (pc + imm) & M if (x[a] ^ S) >= (x[b] ^ S) else pc + 4
            elif k == BLTU:
                pc = (pc + imm) & M if x[a] < x[b] else pc + 4
            elif k == BGEU:
                pc = (pc + imm) & M if x[a] >= x[b] else pc + 4
            elif k == JAL:
                if rd:
                    x[rd] = (pc + 4) & M
                pc = (pc + imm) & M
            elif k == JALR:
                t = (x[a] + imm) & M & ~1
                if rd:
                    x[rd] = (pc + 4) & M
                pc = t
            elif k == LUI:
                x[rd] = imm
                pc += 4
            elif k == AUIPC:
                x[rd] = (pc + imm) & M
                pc += 4
            elif k == SLLI:
                x[rd] = (x[a] << imm) & M
                pc += 4
            elif k == SRLI:
                x[rd] = x[a] >> imm
                pc += 4
            elif k == SRAI:
                v = x[a]
                x[rd] = ((v - ((v & S) << 1)) >> imm) & M
                pc += 4
            elif k == ANDI:
                x[rd] = x[a] & imm & M
                pc += 4
            elif k == ORI:
                x[rd] = (x[a] | imm) & M
                pc += 4
            elif k == XORI:
                x[rd] = (x[a] ^ imm) & M
                pc += 4
            elif k == SLTI:
                x[rd] = 1 if (x[a] ^ S) < ((imm & M) ^ S) else 0
                pc += 4
            elif k == SLTIU:
                x[rd] = 1 if x[a] < (imm & M) else 0
                pc += 4
            elif k == LBU:
                ea = (x[a] + imm) & M
                if ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    x[rd] = self._ld(ea, 1)
                else:
                    x[rd] = mem[ea]
                pc += 4
            elif k == LB:
                ea = (x[a] + imm) & M
                if ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    v = self._ld(ea, 1)
                else:
                    v = mem[ea]
                x[rd] = v | 0xFFFFFF00 if v & 0x80 else v
                pc += 4
            elif k == LHU or k == LH:
                ea = (x[a] + imm) & M
                if ea & 1 or ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    v = self._ld(ea, 2)
                else:
                    v = m16[ea >> 1]
                x[rd] = (v | 0xFFFF0000 if v & 0x8000 else v) if k == LH else v
                pc += 4
            elif k == SB:
                ea = (x[a] + imm) & M
                if ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    self._st(ea, 1, x[b])
                    if self.halted:
                        pc += 4
                        break
                else:
                    mem[ea] = x[b] & 255
                pc += 4
            elif k == SH:
                ea = (x[a] + imm) & M
                if ea & 1 or ea >= MEMSZ:
                    self.pc = pc; self.icount = n
                    self._st(ea, 2, x[b])
                    if self.halted:
                        pc += 4
                        break
                else:
                    m16[ea >> 1] = x[b] & 0xFFFF
                pc += 4
            elif k == SUB:
                x[rd] = (x[a] - x[b]) & M
                pc += 4
            elif k == SLL:
                x[rd] = (x[a] << (x[b] & 31)) & M
                pc += 4
            elif k == SLT:
                x[rd] = 1 if (x[a] ^ S) < (x[b] ^ S) else 0
                pc += 4
            elif k == SLTU:
                x[rd] = 1 if x[a] < x[b] else 0
                pc += 4
            elif k == XOR:
                x[rd] = x[a] ^ x[b]
                pc += 4
            elif k == SRL:
                x[rd] = x[a] >> (x[b] & 31)
                pc += 4
            elif k == SRA:
                v = x[a]
                x[rd] = ((v - ((v & S) << 1)) >> (x[b] & 31)) & M
                pc += 4
            elif k == OR:
                x[rd] = x[a] | x[b]
                pc += 4
            elif k == AND:
                x[rd] = x[a] & x[b]
                pc += 4
            elif k == MUL:
                x[rd] = (x[a] * x[b]) & M
                pc += 4
            elif k == MULHU:
                x[rd] = (x[a] * x[b]) >> 32
                pc += 4
            elif k == MULH:
                u = x[a]; v = x[b]
                x[rd] = (((u - ((u & S) << 1)) * (v - ((v & S) << 1))) >> 32) & M
                pc += 4
            elif k == MULHSU:
                u = x[a]
                x[rd] = (((u - ((u & S) << 1)) * x[b]) >> 32) & M
                pc += 4
            elif k == DIVU:
                v = x[b]
                x[rd] = x[a] // v if v else M
                pc += 4
            elif k == REMU:
                v = x[b]
                x[rd] = x[a] % v if v else x[a]
                pc += 4
            elif k == DIV:
                u = x[a]; v = x[b]
                su = u - ((u & S) << 1); sv = v - ((v & S) << 1)
                if sv == 0:
                    r = M
                elif su == -0x80000000 and sv == -1:
                    r = u
                else:
                    q = abs(su) // abs(sv)
                    r = (-q if (su < 0) != (sv < 0) else q) & M
                x[rd] = r
                pc += 4
            elif k == REM:
                u = x[a]; v = x[b]
                su = u - ((u & S) << 1); sv = v - ((v & S) << 1)
                if sv == 0:
                    r = u
                elif su == -0x80000000 and sv == -1:
                    r = 0
                else:
                    q = abs(su) % abs(sv)
                    r = (-q if su < 0 else q) & M
                x[rd] = r
                pc += 4
            elif k == NOP:
                pc += 4
            elif k == CSR:
                # decoded as (CSR, rd, rs1, funct3, csr number): every counter reads the instruction count
                c = imm
                x[rd] = (n & M) if rd and c in (0xC00, 0xC01, 0xC02, 0xB00, 0xB02) else (n >> 32) & M if rd and c in (0xC80, 0xC81, 0xC82, 0xB80, 0xB82) else 0
                pc += 4
            elif k == ECALL:
                self.exit_code = x[10]
                self.halted = True
                pc += 4
                break
            elif k == EBREAK:
                self.pc = pc; self.icount = n
                self._flush()
                sys.stderr.write("rv32sim: EBREAK at 0x%08X\n" % pc)
                self.exit_code = 4
                self.halted = True
                break
            else:
                self.pc = pc; self.icount = n
                raise SimError("illegal instruction 0x%08X at 0x%08X" % (ins, pc))
        self.icount = n
        self.pc = pc; self.icount = n
        return self.exit_code if self.halted else None


def _usage():
    sys.stderr.write("usage: rv32sim.py [--dev=MODEL.py] [--count] [--max=N] ELF [DATAFILE]\n")
    return 2


def main(argv):
    dev_path = None
    limit = DEFAULT_MAX
    files = []
    for a in argv:
        if a.startswith("--dev="):
            dev_path = a[6:]
        elif a == "--count":
            pass
        elif a.startswith("--max="):
            try:
                limit = int(a[6:], 0)
            except ValueError:
                return _usage()
        elif a.startswith("--"):
            return _usage()
        else:
            files.append(a)
    if not 1 <= len(files) <= 2:
        return _usage()
    m = Machine()
    try:
        if dev_path:
            spec = importlib.util.spec_from_file_location("rv32sim_dev", dev_path)
            m.dev = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m.dev)
        m.load_elf(files[0])
        if len(files) == 2:
            with open(files[1], "rb") as f:
                m.blob = f.read()
        code = m.run(limit)
    except (SimError, OSError) as e:
        sys.stdout.flush()
        sys.stderr.write("rv32sim: %s\n" % e)
        sys.stderr.write("[%s instructions, fault]\n" % format(m.icount, ","))
        return 3
    if code is None:
        sys.stderr.write("[%s instructions, limit reached]\n" % format(m.icount, ","))
        return 5
    sys.stderr.write("[%s instructions, exit %d]\n" % (format(m.icount, ","), code & MASK))
    return code & 255


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
