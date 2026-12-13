#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Strict FLAC verifier: decode a file completely and check it against what it claims (clean-room rewrite, RFC 9639).

CLI:  python3 tools/flac_verify.py [-q] FILE.flac [FILE ...]
  For each file it decodes every frame with tools/flac_ref.py's primitives and checks: the frame header CRC-8, the
  frame CRC-16, consecutive frame numbers, block sizes within STREAMINFO's limits, the total sample count, and the MD5
  of the decoded PCM against STREAMINFO. Prints a summary line per file and, with a clean result, the word BIT-EXACT:
      <path>: BIT-EXACT (<frames> frames, <samples> samples, <rate> Hz, <bps> bit, <ch> ch, MD5 matches)
  Problems are printed as "<path>: PROBLEM: ..." lines followed by "<path>: FAILED". A stream whose STREAMINFO MD5 is
  all zero is reported "<path>: decoded OK, no MD5 to compare (<md5>)" (no BIT-EXACT claim). -q prints only failures.
  Exit status 0 when every file is BIT-EXACT or has no MD5 and no structural problem, 1 otherwise, 2 on usage error.

Importable: verify(path) -> (ok: bool, problems: list[str], info: dict); subframe, Bits, open_stream, frame_header are
re-exported from flac_ref so a caller can walk a stream the same way.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flac_ref  # noqa: E402
from flac_ref import Bits, open_stream, frame_header, subframe, crc8, crc16  # noqa: E402,F401


def verify(path):
    problems = []
    info = {"frames": 0, "samples": 0}
    try:
        with open(path, "rb") as f:
            data = f.read()
        b = Bits(data)
        si = open_stream(b)
    except (OSError, ValueError, EOFError) as e:
        return False, [f"cannot open stream: {e}"], info
    info.update(rate=si["rate"], bps=si["bps"], ch=si["ch"], total=si["total"])
    cap = si["maxb"]
    ch0, ch1 = [0] * cap, [0] * cap
    md5 = hashlib.md5()
    expect_num = 0
    while True:
        start = b.pos >> 3
        try:
            bs, left, right = flac_ref.decode_frame(b, si, ch0, ch1)
        except EOFError:
            if start < len(data):
                problems.append(f"frame {info['frames']}: truncated")
            break
        except ValueError as e:
            problems.append(f"frame {info['frames']} at byte {start}: {e}")
            break
        end = b.pos >> 3
        h = b.hdr
        if not h["crc8_ok"]:
            problems.append(f"frame {info['frames']}: header CRC-8 mismatch")
        stored = int.from_bytes(data[end - 2:end], "big")
        if stored != crc16(data[start:end - 2]):
            problems.append(f"frame {info['frames']}: frame CRC-16 mismatch")
        if h["strategy"] == 0 and h["number"] != expect_num:
            problems.append(f"frame {info['frames']}: number {h['number']}, expected {expect_num}")
        elif h["strategy"] == 1 and h["number"] != info["samples"]:
            problems.append(f"frame {info['frames']}: sample number {h['number']}, expected {info['samples']}")
        if h["rate"] and h["rate"] != si["rate"]:
            problems.append(f"frame {info['frames']}: sample rate {h['rate']} differs from STREAMINFO")
        if si["minb"] and bs < si["minb"] and (si["total"] == 0 or info["samples"] + bs < si["total"]):
            problems.append(f"frame {info['frames']}: block of {bs} below STREAMINFO minimum {si['minb']}")
        expect_num += 1
        md5.update(flac_ref.pcm_bytes(left, right, si["ch"], si["bps"]))
        info["frames"] += 1
        info["samples"] += bs
    if info["frames"] == 0 and not problems:
        problems.append("no frames")
    if si["total"] and info["samples"] != si["total"]:
        problems.append(f"decoded {info['samples']} samples, STREAMINFO says {si['total']}")
    info["md5"] = md5.hexdigest()
    want = si["md5"].hex()
    info["md5_present"] = want != "0" * 32
    if info["md5_present"] and want != info["md5"]:
        problems.append(f"MD5 mismatch (stream {want}, decoded {info['md5']})")
    return not problems, problems, info


def main(argv):
    quiet = False
    files = []
    for a in argv:
        if a == "-q":
            quiet = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            files.append(a)
    if not files:
        print("usage: flac_verify.py [-q] FILE.flac [FILE ...]", file=sys.stderr)
        return 2
    bad = 0
    for p in files:
        ok, problems, i = verify(p)
        if not ok:
            bad += 1
            for t in problems:
                print(f"{p}: PROBLEM: {t}")
            print(f"{p}: FAILED")
        elif not quiet:
            if i["md5_present"]:
                print(f"{p}: BIT-EXACT ({i['frames']} frames, {i['samples']} samples, {i['rate']} Hz, "
                      f"{i['bps']} bit, {i['ch']} ch, MD5 matches)")
            else:
                print(f"{p}: decoded OK, no MD5 to compare ({i['md5']})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
