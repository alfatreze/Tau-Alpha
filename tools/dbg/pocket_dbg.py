#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host side of the Tau debug port (docs/specs/features/build-release/AUTOMATED_POCKET_TESTING_PLAN.md steps 4-6).

Bit layouts (src/fpga/core/tau_dbg_port.sv and tau_dbg_watch.sv, both behind TAU_DBG_PORT; a build without the macro has no port):
  port source (ISSP "DBGP", 32 bits): [15:0] pad bits, [16] override enable, [17] clear counters
  port probe  (129 bits): [15:0] pad as the CPU sees it, [47:16] cycles, [79:48] busy cycles, [95:80] window slots, [127:96] under-runs, [128] override on
  watch source (ISSP "DBGW", 124 bits): [30*i +: 30] word address of slot i (byte address >> 2), [120+i] enable of slot i
  watch probe  (208 bits): slot i at [52*i +: 52] = {count[15:0], vmask[3:0], value[31:0]}

STATUS: the bit packing and decoding are proven against the RTL (sim/test_dbg_tools.py). The system-console calls in dbg_port.tcl have NOT been run on a
Pocket (no hardware yet); `--dry-run` prints the Tcl without touching anything.

  pocket_dbg.py press A --hold 150 [--dry-run]       hold buttons (names below), then release
  pocket_dbg.py clear [--dry-run]                    zero the counters (starts a measurement window)
  pocket_dbg.py read [--dry-run]                     read the port counters
  pocket_dbg.py measure SECONDS [--dry-run]          clear, wait SECONDS inside ONE system-console session (a call alone takes ~20 s), read; the cycle counter is 32 bits and wraps at ~64 s, so keep SECONDS under 60
  pocket_dbg.py watch NAME[,NAME2...] --elf tau.elf [--dry-run]   watch firmware variables by symbol (nm), clear, enable
  pocket_dbg.py readwatch [--dry-run]                read the watched values
"""
import argparse, subprocess, sys, shlex
from pathlib import Path

BUTTONS = {"up": 0, "down": 1, "left": 2, "right": 3, "a": 4, "b": 5, "x": 6, "y": 7, "select": 14, "start": 15}
N_WATCH = 4
VM = ["ssh", "-i", str(Path.home() / ".ssh/taualpha_vm_ed25519"), "-p", "2222", "-o", "ConnectTimeout=10", "taualpha@127.0.0.1"]
SC_PATH = "/home/taualpha/intelFPGA_lite/25.1std/quartus/sopc_builder/bin:/home/taualpha/intelFPGA_lite/25.1std/quartus/bin"


# The probes are 129 and 208 bits wide. Tcl's `format %x` keeps only the low 64 bits of a wider integer (B-1205: that hid busy cycles above bit 15,
# slots and under-runs on the first Pocket run), so the value is printed as returned and parsed here (decimal or 0x hex, any width).
PORT_READ_TCL = "puts \"PORT [dbg_read_port]\""
WATCH_READ_TCL = "puts \"WATCH [dbg_read_watch]\""


def parse_probe(tok):
    return int(tok, 0)


def pad_bits(names):
    v = 0
    for n in names:
        if n.lower() not in BUTTONS:
            raise SystemExit(f"unknown button {n!r}; known: {', '.join(BUTTONS)}")
        v |= 1 << BUTTONS[n.lower()]
    return v


def pack_port_src(pad=0, enable=False, clear=False):
    if not 0 <= pad < 1 << 16:
        raise ValueError("pad must be 16 bits")
    return pad | (int(bool(enable)) << 16) | (int(bool(clear)) << 17)


def decode_port_probe(v):
    return {"keys": v & 0xFFFF, "cycles": (v >> 16) & 0xFFFFFFFF, "busy_cycles": (v >> 48) & 0xFFFFFFFF,
            "slots": (v >> 80) & 0xFFFF, "underruns": (v >> 96) & 0xFFFFFFFF, "override": bool((v >> 128) & 1)}


def pack_watch_src(byte_addrs):
    """byte_addrs: up to 4 byte addresses (or None for a disabled slot); each must be word aligned"""
    if len(byte_addrs) > N_WATCH:
        raise ValueError(f"at most {N_WATCH} watch slots")
    v = 0
    for i, a in enumerate(byte_addrs):
        if a is None:
            continue
        if a & 3:
            raise ValueError(f"watch address {a:#x} is not word aligned; watch the word that holds the variable")
        if not 0 <= a < 1 << 32:
            raise ValueError("address out of range")
        v |= (a >> 2) << (30 * i)
        v |= 1 << (30 * N_WATCH + i)
    return v


def decode_watch_probe(v, n=N_WATCH):
    out = []
    for i in range(n):
        f = (v >> (52 * i)) & ((1 << 52) - 1)
        out.append({"value": f & 0xFFFFFFFF, "vmask": (f >> 32) & 0xF, "count": (f >> 36) & 0xFFFF})
    return out


def mp_dec_avg_us(busy_cycles, slots, clk_hz=66_666_667):
    """window-unit busy time per slot in microseconds (hardware view; MP DEC AVG itself is the firmware's counter, read through the watch capture)"""
    return None if slots == 0 else busy_cycles / slots / clk_hz * 1e6


def _nm(nm=None):
    """the nm to run: the one given, else the project toolchain's (tools/toolchain.py: RISCV_TOOLCHAIN_BIN, the xPack folder, a worktree's main checkout), else the one on PATH"""
    if nm:
        return nm
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import toolchain
        return toolchain.riscv("nm")
    except Exception:
        return "riscv-none-elf-nm"


def symbol_addr(elf, name, nm=None):
    out = subprocess.run([_nm(nm), str(elf)], capture_output=True, text=True, check=True).stdout
    hits = [l.split() for l in out.splitlines() if len(l.split()) == 3 and l.split()[2] == name]
    if not hits:
        raise SystemExit(f"symbol {name!r} not in {elf}")
    if len(hits) > 1:
        raise SystemExit(f"symbol {name!r} appears {len(hits)} times in {elf} (static in several files?); pass an address as 0x... instead")
    return int(hits[0][0], 16)


def symbol_size(elf, name, nm=None):
    """the size nm -S gives a symbol, or None when nm prints none"""
    out = subprocess.run([_nm(nm), "-S", str(elf)], capture_output=True, text=True, check=True).stdout
    hits = [l.split() for l in out.splitlines() if len(l.split()) == 4 and l.split()[3] == name]
    return int(hits[0][1], 16) if len(hits) == 1 else None


def struct_fields(header, struct_end="} mp_t;"):
    """field names of the all-uint32 struct that ends with `struct_end` in a C header, in order (offset = 4 * index). Preprocessor lines inside the struct are
    dropped, so the fields of a conditional tail (mp's `#if P2_DIAG` stage counters, B-1219) are counted as present: they are last, so they never move
    an earlier field, and resolve_watch checks the ELF's size of mp before it watches one."""
    import re
    txt = Path(header).read_text()
    end = txt.index(struct_end)
    start = txt.rindex("typedef struct {", 0, end)
    body = re.sub(r"/\*.*?\*/", "", txt[start + len("typedef struct {"):end], flags=re.S)
    body = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#"))
    names = []
    for stmt in body.split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        if not stmt.startswith("uint32_t"):
            raise SystemExit(f"struct member {stmt[:40]!r} is not uint32_t: offsets cannot be derived by counting")
        names += [n.strip() for n in stmt[len("uint32_t"):].split(",")]
    return names


def resolve_watch(spec, elf, header):
    """0x... address, a symbol, or STRUCT.FIELD (only mp.<field> from fw2/transport/mp3play.h)"""
    if spec.lower().startswith("0x"):
        return int(spec, 0)
    if spec.startswith("mp."):
        names = struct_fields(header)
        f = spec[3:]
        if f not in names:
            raise SystemExit(f"mp has no field {f!r}")
        i = names.index(f)
        size = symbol_size(elf, "mp")
        if size is not None and 4 * i + 4 > size:
            raise SystemExit(f"mp.{f} is at offset {4 * i} but mp is {size} bytes in {elf}: a field of a build this ELF is not (the st_* stage counters need DIAG=1)")
        return symbol_addr(elf, "mp") + 4 * i
    return symbol_addr(elf, spec)


def tcl_for(cmd_lines):
    lib = (Path(__file__).with_name("dbg_port.tcl")).read_text()
    return lib + "\n" + "\n".join(cmd_lines) + "\n"


def run_tcl(tcl, dry):
    if dry:
        print(tcl)
        return None
    r = subprocess.run(VM + [f"export PATH={SC_PATH}:$PATH; cat > /tmp/dbg_run.tcl; system-console --script=/tmp/dbg_run.tcl"],
                       input=tcl, capture_output=True, text=True)
    sys.stderr.write(r.stderr)
    return r.stdout


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("press", "clear", "read", "measure", "watch", "readwatch", "watchdelta"):
        p = sub.add_parser(n); p.add_argument("--dry-run", action="store_true")
        if n == "press": p.add_argument("buttons", nargs="+"); p.add_argument("--hold", type=int, default=150, help="ms")
        if n == "measure": p.add_argument("seconds", type=float)
        if n == "watchdelta":
            p.add_argument("names", help="comma list of 0x address, symbol or mp.FIELD (up to 4)"); p.add_argument("seconds", type=float); p.add_argument("--elf", required=True)
            p.add_argument("--header", default=str(Path(__file__).resolve().parents[2] / "fw2/transport/mp3play.h"))
        if n == "watch": p.add_argument("names"); p.add_argument("--elf", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "press":
        v = pad_bits(a.buttons)
        run_tcl(tcl_for([f"dbg_write_port {pack_port_src(v, True, False)}", f"after {a.hold}", f"dbg_write_port {pack_port_src(0, False, False)}"]), a.dry_run)
    elif a.cmd == "clear":
        run_tcl(tcl_for([f"dbg_write_port {pack_port_src(0, False, True)}", "after 5", f"dbg_write_port {pack_port_src(0, False, False)}"]), a.dry_run)
    elif a.cmd == "read":
        out = run_tcl(tcl_for([PORT_READ_TCL]), a.dry_run)
        if out:
            for l in out.splitlines():
                if l.startswith("PORT "):
                    d = decode_port_probe(parse_probe(l.split()[1])); print(d, "window busy per slot us:", mp_dec_avg_us(d["busy_cycles"], d["slots"]))
    elif a.cmd == "measure":
        if a.seconds >= 60:
            raise SystemExit("the cycle counter wraps at ~64 s at 66.7 MHz: use under 60 s")
        out = run_tcl(tcl_for([f"dbg_write_port {pack_port_src(0, False, True)}", "after 5", f"dbg_write_port {pack_port_src(0, False, False)}",
                               f"after {int(a.seconds * 1000)}", PORT_READ_TCL]), a.dry_run)
        if out:
            for l in out.splitlines():
                if l.startswith("PORT "):
                    d = decode_port_probe(parse_probe(l.split()[1])); print(d, "window busy per slot us:", mp_dec_avg_us(d["busy_cycles"], d["slots"]),
                                                                         "busy share %:", 100.0 * d["busy_cycles"] / max(d["cycles"], 1))
    elif a.cmd == "watch":
        addrs = []
        for n in a.names.split(","):
            addrs.append(int(n, 0) if n.lower().startswith("0x") else symbol_addr(a.elf, n))
        print("watching:", [hex(x) for x in addrs])
        run_tcl(tcl_for([f"dbg_write_watch {pack_watch_src(addrs)}", f"dbg_write_port {pack_port_src(0, False, True)}", "after 5", f"dbg_write_port {pack_port_src(0, False, False)}"]), a.dry_run)
    elif a.cmd == "watchdelta":
        specs = a.names.split(",")
        addrs = [resolve_watch(x, a.elf, a.header) for x in specs]
        print("watching:", dict(zip(specs, [hex(x) for x in addrs])))
        out = run_tcl(tcl_for([f"dbg_write_watch {pack_watch_src(addrs)}", f"dbg_write_port {pack_port_src(0, False, True)}", "after 5", f"dbg_write_port {pack_port_src(0, False, False)}",
                               "after 3000", "puts \"W1 [dbg_read_watch]\"", "puts \"P1 [dbg_read_port]\"",
                               f"after {int(a.seconds * 1000)}", "puts \"W2 [dbg_read_watch]\"", "puts \"P2 [dbg_read_port]\""]), a.dry_run)
        if out:
            got = {l.split()[0]: parse_probe(l.split()[1]) for l in out.splitlines() if l.split() and l.split()[0] in ("W1", "W2", "P1", "P2")}
            w1, w2 = decode_watch_probe(got["W1"]), decode_watch_probe(got["W2"])
            p1, p2 = decode_port_probe(got["P1"]), decode_port_probe(got["P2"])
            dt = (p2["cycles"] - p1["cycles"]) & 0xFFFFFFFF
            print(f"window {dt / 66_666_667:.2f} s ({dt} cycles)")
            res = {}
            for i, sp in enumerate(specs):
                dv = (w2[i]["value"] - w1[i]["value"]) & 0xFFFFFFFF
                dc = w2[i]["count"] - w1[i]["count"]
                res[sp] = (w1[i]["value"], w2[i]["value"], dv, dc)
                print(f"  {sp}: {w1[i]['value']} -> {w2[i]['value']} (delta {dv}), {dc} stores")
                print(f"      raw slot {i}: before {w1[i]}, after {w2[i]}")
            if "mp.dec_us" in res and "mp.dec_blocks" in res and res["mp.dec_blocks"][2]:
                print(f"  window average decode time: {res['mp.dec_us'][2] / res['mp.dec_blocks'][2]:.0f} us per block (budget 26122 us at 44.1 kHz) = {100.0 * res['mp.dec_us'][2] / res['mp.dec_blocks'][2] / 26122:.1f} %")
            if "mp.poly_slots" in res:
                print(f"  firmware window slots per second: {res['mp.poly_slots'][2] / (dt / 66_666_667):.0f}")
    elif a.cmd == "readwatch":
        out = run_tcl(tcl_for([WATCH_READ_TCL]), a.dry_run)
        if out:
            for l in out.splitlines():
                if l.startswith("WATCH "):
                    for i, s in enumerate(decode_watch_probe(parse_probe(l.split()[1]))):
                        print(f"slot {i}: value {s['value']:#010x} (bytes seen {s['vmask']:04b}) stores {s['count']}")


if __name__ == "__main__":
    main()
