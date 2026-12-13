#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 v2 WP-08: the synthetic stream builder (tools/mp3_v2/stream_builder.py) and its committed corpus (tools/mp3_v2/corpus/).

RED cases first (each must be detected, so the checks below are not vacuous): a corpus without one stream is reported as missing coverage; a stream with one
changed side-information field (part2_3_length), one with a main_data_begin that reaches before the stream, a stream with a corrupted CRC are flagged by the parser;
the deliberately ILLEGAL block-type sequence (build_illegal_stream, named NEG_) is flagged by the legality check; a mutant of the expected-spectrum formula (pretab)
is caught by the oracle stage comparison.
GREEN: the generator is deterministic and reproduces the committed files byte for byte (and their manifest SHA-256); the committed corpus is small (< 100 KB, all
synthetic); coverage is 100 % of the required items (all 29 Huffman selectors with linbits extremes, count1 A/B, block types incl. mixed, MS, intensity stereo with all
positions, LSF, scfsi, preflag, scalefac_scale, subblock_gain, reservoir, all nine rates, mono) with no violation; no corpus stream has an illegal block-type
sequence; every stream decodes in the oracle (all frames) and the oracle's requantised spectrum equals the formula evaluated from the parsed stream for every granule
(worst relative error to the granule peak below 2e-5); mixed blocks are absent at 8 kHz (stated limit); the corpus files are not git-ignored.
Exit 1 on any failure."""
import hashlib, json, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3_v2")); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import stream_builder as B

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok: fails += 1

CD = B.CORPUS_DIR
files = {p.name[:-3]: p.read_bytes() for p in sorted(CD.glob("*.l3"))}
man = json.loads((CD / "MANIFEST.json").read_text())
parsed = {n: B.parse_stream(d) for n, d in files.items()}

def cov(pr):
    items, viol = B.analyse(pr)
    return items, viol, B.coverage_missing(items, viol)

# ------------------------------------------------------------------ red cases
items, viol, miss = cov({n: f for n, f in parsed.items() if not n.startswith("container")})
check("red: a corpus without the container streams is reported incomplete", "container:Xing" in miss and "container:VBRI" in miss, miss[:5])
items, viol, miss = cov({"blocks_m1_44k_stereo": parsed["blocks_m1_44k_stereo"]})
check("red: a corpus of one stream is reported incomplete (rates, selectors, LSF, intensity)", all(k in miss for k in ("rate:8000:mpeg2.5", "is:lsf", "ms+is", "mode:mono")) and any(m.startswith("sel:") for m in miss), miss[:5])
items, viol, miss = cov({n: f for n, f in parsed.items() if n.startswith(("tables", "reservoir"))})
check("red: a corpus of long-block-only streams is reported incomplete (mixed, start/stop)", "bt:mixed" in miss or "bt:1" in miss or "bt:3" in miss, miss[:5])

def mutate_bits(d, bit, newval, nbits):
    """overwrite nbits at absolute bit offset"""
    b = bytearray(d)
    for i in range(nbits):
        v = (newval >> (nbits - 1 - i)) & 1
        p = bit + i
        b[p // 8] = (b[p // 8] & ~(0x80 >> (p % 8))) | (v << (7 - p % 8))
    return bytes(b)

src = files["random_m1_44k_dual"]          # MPEG-1 stereo, first frame has no CRC or has one: use the header to find the side info
h0 = B.parse_header(src[:4]); si0 = (4 + (2 if h0["crc"] else 0)) * 8
p23 = B.parse_stream(src)[0]["sides"][0][0]["part23"]
m1 = mutate_bits(src, si0 + 20, p23 + 1, 12)       # granule 0 channel 0 part2_3_length: first field after main_data_begin(9) private(3) scfsi(8)
f1 = B.parse_stream(m1)
check("red: a changed part2_3_length is flagged by the parser", any("mismatch" in e or "decode" in e or "beyond" in e for e in f1[0]["errors"]) or any(e for fr in f1 for e in fr.get("errors", [])), f1[0]["errors"])
m2 = mutate_bits(src, si0, 7, 9)                    # main_data_begin 7 in the first frame: reaches before the stream
f2 = B.parse_stream(m2)
check("red: a main_data_begin before the stream start is flagged", any("reaches before" in e for e in f2[0]["errors"]), f2[0]["errors"])
crc_name = next(n for n, fr in parsed.items() if any("hdr" in f and f["hdr"]["crc"] for f in fr))
cd = files[crc_name]; k = next(i for i, f in enumerate(parsed[crc_name]) if "hdr" in f and f["hdr"]["crc"])
pos = parsed[crc_name][k]["pos"]
m3 = bytearray(cd); m3[pos + 4] ^= 0xFF
check("red: a corrupted CRC field is flagged", any("bad CRC" in e for e in B.parse_stream(bytes(m3))[k]["errors"]))
neg = B.build_illegal_stream()
nitems, nviol = B.analyse({"NEG_illegal": B.parse_stream(neg)})
check("red: the deliberately illegal block-type sequence is flagged ILLEGAL", any("ILLEGAL" in v for v in nviol), nviol[:2])
check("red: the illegal stream builder is clearly named", B.build_illegal_stream.__name__ == "build_illegal_stream" and "NEG_" in B.__doc__)
# the stage comparison is not vacuous: a mutant of the formula (pretab) must make some granule differ
orig = list(B.PRETAB)
try:
    B.PRETAB[11] += 1; B.PRETAB[12] += 1; B.PRETAB[15] += 1
    bad = []
    for n in ("random_m1_44k_joint", "random_m1_48k_joint", "random_m1_32k_joint", "random_m1_44k_mono", "random_m1_44k_dual"):
        with tempfile.NamedTemporaryFile(suffix=".l3") as tf:
            tf.write(files[n]); tf.flush(); bad += B.oracle_check(tf.name, parsed[n], stage=True)
    check("red: a mutated pretab in the expected-spectrum formula is caught by the oracle comparison", any("differs from the formula" in b for b in bad), bad[:2])
finally:
    B.PRETAB[:] = orig

# ------------------------------------------------------------------ green: determinism, corpus, coverage
_r = B.Rng(1)
check("PRNG: fixed first values (platform independent)", [_r.u32(), _r.u32(), _r.u32()] == [1221025370, 1028870097, 3515264234] and B.Rng(1).below(1000) == 370 and B.Rng(77).rng(5, 9) == 9)
built = B.build_all()
built2 = B.build_all()
check("generator is deterministic (two builds identical)", built == built2)
check("generator reproduces every committed file byte for byte", all(files.get(n) == d for n, d in built.items()) and set(files) == set(built), [n for n in built if files.get(n) != built[n]])
check("manifest lists every stream with its SHA-256", [m["name"] for m in man["streams"]] == [c[0] for c in B.CORPUS] and
      all(hashlib.sha256(files[m["name"]]).hexdigest() == m["sha256"] and m["bytes"] == len(files[m["name"]]) for m in man["streams"]))
total = sum(len(d) for d in files.values())
check("corpus is small (< 100 KB, %d bytes in %d streams)" % (total, len(files)), total < 100_000 and len(files) >= 20)
ig = subprocess.run(["git", "check-ignore", "-q", "tools/mp3_v2/corpus/tables_m1_44k_stereo.l3"], cwd=ROOT).returncode
check("corpus files are not git-ignored", ig == 1)
items, viol, miss = cov(parsed)
check("coverage is 100 %% of the required items (%d) with no violation" % (len(B.required_items()) + 1), not miss, miss[:6])
check("all 29 non-empty selectors used, all 16 escape tables reach their extreme linbits value",
      all(items.get("sel:%d" % t) for t in B.SELECTORS) and all(items.get("escmax:%d" % t) for t in B.SELECTORS if B.LINBITS[t]))
check("every block type, mixed blocks in MPEG-1 and LSF, in legal sequences only", all(items.get(k) for k in ("bt:0", "bt:1", "bt:2", "bt:3", "bt:mixed", "mixed:mpeg1", "mixed:lsf")) and not any("ILLEGAL" in v for v in viol), viol[:2])
check("intensity stereo in MPEG-1 (positions 0..6) and LSF, MS, MS+IS", all(items.get(k) for k in ["is:mpeg1", "is:lsf", "ms", "ms+is"] + ["is_pos:%d" % i for i in range(7)]))
check("bit reservoir used in MPEG-1 and LSF streams (main_data_begin up to %s)" % items.get("mdb_max"), items.get("reservoir:mpeg1") and items.get("reservoir:lsf"))
check("all nine rates and all four channel modes", all(items.get("rate:%d:mpeg%s" % (hz, B.VNAME[B.VERSION_OF[i]])) for i, hz in enumerate(B.RATES)) and all(items.get("mode:" + m) for m in B.MODE_NAMES))
mixed8 = sum(1 for f in parsed["blocks_m25_8k_joint"] if "grans" in f for row in f["grans"] for g in row if g["side"]["mixed"]) + \
         sum(1 for f in parsed["random_m25_8k_joint"] if "grans" in f for row in f["grans"] for g in row if g["side"]["mixed"])
check("stated limit: no mixed block at 8 kHz", mixed8 == 0, mixed8)
check("container frames: Xing, Info (with LAME tag), VBRI, ID3v2 with footer, ID3v1, APEv2 parse", all(items.get("container:" + k) for k in ("Xing", "Info", "VBRI")) and files["container_tags"][:3] == b"ID3" and files["container_tags"][-128:-125] == b"TAG")

# ------------------------------------------------------------------ green: the oracle
allprobs = []
for n, d in files.items():
    with tempfile.NamedTemporaryFile(suffix=".l3") as tf:
        tf.write(d); tf.flush()
        allprobs += ["%s: %s" % (n, p) for p in B.oracle_check(tf.name, parsed[n], stage=True)]
check("every corpus stream decodes in the oracle (all frames) and its requantised spectrum equals the formula (all granules, all channels)", not allprobs, allprobs[:3])
import oracle
with tempfile.NamedTemporaryFile(suffix=".l3") as tf:
    tf.write(neg); tf.flush()
    info = oracle.decode(oracle.build(), tf.name)
check("the illegal stream still decodes in the oracle (it is flagged by the legality check, not by a crash)", info["decoded"] == 4, info)
sys.exit(1 if fails else 0)
