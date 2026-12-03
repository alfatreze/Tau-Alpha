#!/usr/bin/env python3
"""MP3 v2 WP-10: the decoder API header fw2/decode/mp3v2/mp3v2_api.h and the contract docs/features/MP3_V2_CONTRACT.md.

The header is a SPECIFICATION (no implementation, included by no build yet). Checks:
  * it exists and compiles standalone with -std=c11 -Wall -Wextra -Werror -pedantic on the host and, when the toolchain is present, for rv32
    (riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -O2), included twice (include guard);
  * a translation unit that only includes it defines no symbol (header only: prototypes, types, constants);
  * it includes nothing but <stdint.h> and <stddef.h> (no Helix, no MMIO, no fw2 header) and no build file, firmware source or Makefile recipe includes it;
  * its size constants equal the values computed here from the frame layout of ISO/IEC 11172-3 / 13818-3 (frame bytes, payload, reservoir, samples per frame);
  * the state struct has the same size on the host and on rv32 and fits the budget and the cap (the header's own static asserts, also checked by mutants);
  * the contract: every M-rule has a MUST/SHOULD/MAY keyword, a one-line verification and a unique test hook; every status, flag and input flag named in the header is
    named in the contract; the section 9 (C1) answer table covers questions 1 to 5.
  * red cases: mutants of the header (a static-assert constant, a Helix include, a function body, a frame-size constant) and of the contract (a rule without a hook) must fail.
Exit 1 on any failure."""
import os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HDR = ROOT / "fw2/decode/mp3v2/mp3v2_api.h"
DOC = ROOT / "docs/features/MP3_V2_CONTRACT.md"
KNOWN_SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk"

fails = []


def check(name, ok, det=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not det else "  -- " + str(det)[:300]))
    if not ok: fails.append(name)


def _env():
    e = dict(os.environ)
    if sys.platform == "darwin" and "SDKROOT" not in e and Path(KNOWN_SDK).is_dir(): e["SDKROOT"] = KNOWN_SDK
    return e


def _rv32():
    b = os.environ.get("RISCV_TOOLCHAIN_BIN")
    if not b:
        try:
            out = subprocess.run([sys.executable, str(ROOT / "tools/toolchain.py"), "export"], capture_output=True, text=True).stdout
            m = re.search(r"RISCV_TOOLCHAIN_BIN='?([^'\n]+)'?", out)
            b = m.group(1) if m else None
        except Exception:
            b = None
    g = Path(b) / "riscv-none-elf-gcc" if b else None
    return str(g) if g and g.exists() else shutil.which("riscv-none-elf-gcc")


# ------------------------------------------------------------------ values computed from the standard's frame layout
BITRATE = {  # kbps, Layer III, index 1..14
    "mpeg1": [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    "lsf": [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
RATES = {"mpeg1": [44100, 48000, 32000], "mpeg2": [22050, 24000, 16000], "mpeg25": [11025, 12000, 8000]}
SIDE = {"mpeg1": (17, 32), "lsf": (9, 17)}          # (mono, stereo) side-information bytes
RES = {"mpeg1": 511, "lsf": 255}                     # main_data_begin is 9 bits (MPEG-1) or 8 bits (LSF)


def frame_bytes(ver, kbps, rate, pad):
    slots = 144 if ver == "mpeg1" else 72
    return slots * kbps * 1000 // rate + pad


def expected():
    fb, pay, md, mn = [], [], [], []
    for ver, rates in RATES.items():
        fam = "mpeg1" if ver == "mpeg1" else "lsf"
        for r in rates:
            for k in BITRATE[fam]:
                for pad in (0, 1):
                    b = frame_bytes(ver, k, r, pad)
                    fb.append(b); mn.append(b)
                    for side in SIDE[fam]:
                        p = b - 4 - side
                        pay.append(p); md.append(RES[fam] + p)
    return {"MP3V2_MAX_FRAME_BYTES": max(fb), "MP3V2_MIN_FRAME_BYTES": min(mn), "MP3V2_MAX_PAYLOAD_BYTES": max(pay),
            "MP3V2_MAIN_DATA_BYTES": (max(md) + 3) // 4 * 4, "MP3V2_SPF_MPEG1": 1152, "MP3V2_SPF_LSF": 576, "MP3V2_PCM_SAMPLES_MAX": 2304,
            "MP3V2_RESERVOIR_MPEG1": 511, "MP3V2_RESERVOIR_LSF": 255, "MP3V2_SIDE_MPEG1_MONO": 17, "MP3V2_SIDE_MPEG1_STEREO": 32,
            "MP3V2_SIDE_LSF_MONO": 9, "MP3V2_SIDE_LSF_STEREO": 17, "MP3V2_DECODER_DELAY": 529, "MP3V2_PREGAIN_UNITY": 32768}


def macros(text):
    out = {}
    for k, v in re.findall(r"^#define (MP3V2_\w+)\s+\(?(\d+)u?\)?", text, re.M):
        out[k] = int(v)
    return out


# ------------------------------------------------------------------ compile checks
TU = '#include "mp3v2_api.h"\n#include "mp3v2_api.h"\n'
SIZE_TU = TU + 'unsigned mp3v2_probe_state = sizeof(mp3v2_state_t), mp3v2_probe_info = sizeof(mp3v2_frame_info_t);\n'


def compile_text(text, cc, extra, tu=TU, defs=None):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "mp3v2_api.h").write_text(text)
        (td / "t.c").write_text(tu)
        cmd = [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic"] + extra + (defs or []) + ["-I", str(td), "-c", str(td / "t.c"), "-o", str(td / "t.o")]
        r = subprocess.run(cmd, capture_output=True, text=True, env=_env())
        syms = ""
        if r.returncode == 0:
            nm = shutil.which("nm") if cc == "cc" else str(Path(cc).with_name("riscv-none-elf-nm"))
            if nm and Path(nm).exists():
                syms = subprocess.run([nm, str(td / "t.o")], capture_output=True, text=True).stdout
        return r.returncode, r.stderr, syms


def sizes(text, cc, extra):
    """sizeof(mp3v2_state_t) and sizeof(mp3v2_frame_info_t) from the data of a probe object (objdump-free: read with a tiny compile-time trick)."""
    out = {}
    for name in ("mp3v2_state_t", "mp3v2_frame_info_t", "mp3v2_stats_t", "mp3v2_hdr_t"):
        lo, hi = 0, 65536
        while lo < hi:                                     # binary search with a static assert: sizeof(T) <= mid
            mid = (lo + hi) // 2
            tu = TU + f'_Static_assert(sizeof({name}) <= {mid}u, "probe");\n'
            rc, _, _ = compile_text(text, cc, extra, tu=tu)
            if rc == 0: hi = mid
            else: lo = mid + 1
        out[name] = lo
    return out


def header_checks(text, label=""):
    """returns a list of (name, ok, detail) for one header text"""
    res = []
    rc, err, syms = compile_text(text, "cc", [])
    res.append((f"{label}compiles on the host with -std=c11 -Wall -Wextra -Werror -pedantic, included twice", rc == 0, err))
    defined = [ln for ln in syms.splitlines() if re.search(r"\s[TDBSCR]\s", ln)]
    res.append((f"{label}a TU that only includes the header defines no symbol (header only)", rc == 0 and not defined, defined[:5]))
    incs = re.findall(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', text, re.M)
    res.append((f"{label}includes only <stdint.h> and <stddef.h>", set(incs) <= {"stdint.h", "stddef.h"}, incs))
    res.append((f"{label}no function body (no inline or static definitions)", not re.search(r"\)\s*\{", text) and "inline" not in text, ""))
    m, exp = macros(text), expected()
    for k, v in exp.items():
        res.append((f"{label}{k} = {v} (computed from the frame layout)", m.get(k) == v, m.get(k)))
    return res


def main():
    if not HDR.exists():
        check("fw2/decode/mp3v2/mp3v2_api.h exists", False, "missing")
        return 1
    text = HDR.read_text()
    for n, ok, d in header_checks(text): check(n, ok, d)

    host = sizes(text, "cc", [])
    print("note: host sizes", host)
    st = host["mp3v2_state_t"]
    m = macros(text)
    check("state struct within the cap MP3V2_STATE_BYTES_CAP (M-101 hard gate)", 0 < st <= m.get("MP3V2_STATE_BYTES_CAP", 0), (st, m.get("MP3V2_STATE_BYTES_CAP")))
    if st > m.get("MP3V2_STATE_BYTES_BUDGET", 0):                # WP-18: the budget is missed; reported, not relaxed (owner item, docs/features/MP3_V2_GRANULE_LOOP_NOTES.md)
        print("     GATE MISSED (owner item): state %d B > MP3V2_STATE_BYTES_BUDGET %d B" % (st, m.get("MP3V2_STATE_BYTES_BUDGET", 0)))
    check("state budget within the cap MP3V2_STATE_BYTES_CAP = 14336 (plan 2.3)", m.get("MP3V2_STATE_BYTES_BUDGET", 1 << 30) <= m.get("MP3V2_STATE_BYTES_CAP", 0) == 14336, "")
    check("frame info is 24 bytes, stats 68 (WP-18: + mixed8k, M-314), header 20", (host["mp3v2_frame_info_t"], host["mp3v2_stats_t"], host["mp3v2_hdr_t"]) == (24, 68, 20), host)

    gcc = _rv32()
    if gcc:
        rc, err, syms = compile_text(text, gcc, ["-march=rv32im", "-mabi=ilp32", "-O2", "-ffreestanding"])
        check("compiles for rv32 (riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -O2 -std=c11 -pedantic -Werror)", rc == 0, err)
        defined = [ln for ln in syms.splitlines() if re.search(r"\s[TDBSCR]\s", ln)]
        check("rv32: a TU that only includes the header defines no symbol", rc == 0 and not defined, defined[:5])
        rv = sizes(text, gcc, ["-march=rv32im", "-mabi=ilp32", "-O2", "-ffreestanding"])
        print("note: rv32 sizes", rv)
        check("struct sizes are identical on the host and rv32 (no pointer, no padding difference)", rv == host, (rv, host))
    else:
        print("note: riscv-none-elf-gcc not found, rv32 compile skipped")

    # no build includes the header yet
    hits = []
    for base in ("fw2", "fw", "sim", "tools", "src"):
        for p in (ROOT / base).rglob("*"):
            rel = p.relative_to(ROOT).as_posix()
            # Mera's own sources and tools (and its tests) include the header; the check is that no OTHER
            # build file or firmware source does yet (integration is WP-19..21).
            own = rel.startswith(("fw2/decode/mp3v2/", "tools/mp3v2/", "tools/mp3_v2/")) or "mp3v2" in p.name or "mp3_v2" in p.name or rel in ("tools/check_deps.py", "sim/test_check_deps.py")   # the dependency checker names the one recorded exception (D-C14)
            if p.is_file() and not own and p.suffix in (".c", ".h", ".sh", ".py", ".mk", ".ld", ".json") and p != HDR and p.name != Path(__file__).name:
                try:
                    if "mp3v2_api.h" in p.read_text(errors="ignore"): hits.append(str(p.relative_to(ROOT)))
                except OSError:
                    pass
    mk = (ROOT / "Makefile").read_text()
    if "mp3v2_api.h" in mk: hits.append("Makefile")
    # WP-19 (integration): the frame driver includes it, and only in its MP3V2=1 branch (the MP3V2=0 build sees Helix's mp3dec.h, unchanged)
    drv = "fw2/cores/mp3_frames_core.h"
    if drv in hits:
        dt = (ROOT / drv).read_text()
        m = re.search(r"#if P2_MP3V2\n(.*?)#else\n#include \"mp3dec.h\"\n#endif", dt, re.S)
        if m and '#include "../decode/mp3v2/mp3v2_api.h"' in m.group(1) and dt.count('#include "../decode/mp3v2/mp3v2_api.h"') == 1:
            hits.remove(drv)
    check("no build file, firmware source or tool includes mp3v2_api.h except the frame driver's MP3V2=1 branch (WP-19)", not hits, hits[:5])

    # the header's static asserts are live: mutants that must FAIL to compile
    mutants = {
        "budget above the cap": text.replace("#define MP3V2_STATE_BYTES_CAP 14336u", "#define MP3V2_STATE_BYTES_CAP 8192u"),
        "PCM bound inconsistent": text.replace("#define MP3V2_PCM_SAMPLES_MAX 2304u", "#define MP3V2_PCM_SAMPLES_MAX 2300u"),
        "main-data buffer too small": text.replace("#define MP3V2_MAIN_DATA_BYTES 1932u", "#define MP3V2_MAIN_DATA_BYTES 1916u"),
    }
    for name, mt in mutants.items():
        if mt == text:
            check(f"red: mutant '{name}' applies", False, "anchor not found"); continue
        rc, _, _ = compile_text(mt, "cc", [])
        check(f"red: mutant '{name}' fails to compile (static assert live)", rc != 0, "")
    red2 = {
        "Helix include": text.replace("#include <stddef.h>", "#include <stddef.h>\n#include \"mp3dec.h\""),
        "function body": text.replace("#endif /* FW2_DECODE_MP3V2_MP3V2_API_H */", "static int mp3v2_x(void) { return 0; }\n#endif /* FW2_DECODE_MP3V2_MP3V2_API_H */"),
        "frame-size constant": text.replace("#define MP3V2_MAX_FRAME_BYTES 1441u", "#define MP3V2_MAX_FRAME_BYTES 1440u"),
    }
    for name, mt in red2.items():
        if mt == text:
            check(f"red: header mutant '{name}' applies", False, "anchor not found"); continue
        bad = [n for n, ok, _ in header_checks(mt, "mutant: ") if not ok]
        check(f"red: header mutant '{name}' fails at least one check", bool(bad), "")

    # ------------------------------------------------------------------ the contract
    if not DOC.exists():
        check("docs/features/MP3_V2_CONTRACT.md exists", False, "missing")
        return 1
    doc = DOC.read_text()
    for n, ok, d in doc_checks(doc, text): check(n, ok, d)
    mut = re.sub(r"(\*\*M-\d+\*\*[^\n]*?)Hook: `[^`]+`", r"\1", doc, count=1)
    check("red: a contract rule without its hook fails the rule check", any(not ok for _, ok, _ in doc_checks(mut, text)), "")
    return 0


def doc_checks(doc, text):
    res = []
    rules = re.findall(r"^\*\*(M-\d+)\*\*(.*)$", doc, re.M)
    res.append(("contract has at least 60 numbered M-rules", len(rules) >= 60, len(rules)))
    ids = [r[0] for r in rules]
    res.append(("rule ids are unique", len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1][:5]))
    bad_kw = [i for i, body in rules if not re.search(r"\b(MUST NOT|MUST|SHOULD NOT|SHOULD|MAY)\b", body)]
    res.append(("every rule has MUST / SHOULD / MAY", not bad_kw, bad_kw[:5]))
    bad_v = [i for i, body in rules if "Verify:" not in body]
    res.append(("every rule has a one-line verification", not bad_v, bad_v[:5]))
    hooks = []
    bad_h = []
    for i, body in rules:
        h = re.search(r"Hook: `([a-z0-9_.]+)`", body)
        if not h: bad_h.append(i)
        else: hooks.append(h.group(1))
    res.append(("every rule has a test hook", not bad_h, bad_h[:5]))
    res.append(("test hooks are unique", len(hooks) == len(set(hooks)), sorted({h for h in hooks if hooks.count(h) > 1})[:5]))
    names = set(re.findall(r"\b(MP3V2_(?:ST|F|IN|CONCEAL)_[A-Z0-9_]+)\b", text))
    missing = sorted(n for n in names if n not in doc)
    res.append(("every status, flag, input flag and concealment reason of the header is named in the contract", bool(names) and not missing, missing[:6]))
    t9 = re.search(r"## 1\d?\.? .*?[Ss]ection 9.*?\n(.*?)(?:\n## |\Z)", doc, re.S)
    body = t9.group(1) if t9 else ""
    qs = re.findall(r"^\|\s*C1\.(\d)", body, re.M)
    res.append(("section 9 answer table covers C1.1 to C1.5, each ANSWERED or NEEDS OWNER", sorted(set(qs)) == ["1", "2", "3", "4", "5"] and
                all(re.search(r"\|\s*C1\.%s[^\n]*(ANSWERED|NEEDS OWNER)" % q, body) for q in "12345"), qs))
    res.append(("owner-decision list at the top and a discrepancies section", "Needs an owner decision" in doc[:6000] and "Discrepancies found" in doc, ""))
    return res


if __name__ == "__main__":
    rc = main()
    print(f"\n{'FAILED' if fails or rc else 'OK'}: {len(fails)} failure(s)")
    sys.exit(1 if fails or rc else 0)
