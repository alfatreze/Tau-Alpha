#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 decoder v2 (Mera), WP-16: writes fw2/decode/mp3v2/imdct_tables.h, the coefficient tables of the back end's alias reduction and IMDCT, from the FORMULAS of
ISO/IEC 11172-3 (Layer III) and the factorisation derived in docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md. Own code (Tau Alpha, Apache-2.0); no decoder's tables are read.

  gen_imdct_tables.py           write the header
  gen_imdct_tables.py --check   exit 1 if the header in the tree differs from what this script writes

Every coefficient is round(c * 2^31) of a value |c| < 1 (Q31, int32), except the two unsigned Q32 alias tables (round(c * 2^32), 0 < c < 1). Section numbers refer to the derivation note."""
import math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "fw2/decode/mp3v2/imdct_tables.h"
CI = [-0.6, -0.535, -0.33, -0.185, -0.095, -0.041, -0.0142, -0.0037]      # the standard's alias-reduction table c_i


def q31(v):
    r = int(math.floor(v * 2 ** 31 + 0.5))
    assert -2 ** 31 < r < 2 ** 31, v
    return r


def q32u(v):
    r = int(math.floor(v * 2 ** 32 + 0.5))
    assert 0 < r < 2 ** 32, v
    return r


def windows():
    """the standard's IMDCT windows (block types 0, 1, 3 over 36 points; type 2 over 12 points)"""
    s36 = [math.sin(math.pi / 36 * (i + 0.5)) for i in range(36)]
    s12 = [math.sin(math.pi / 12 * (i + 0.5)) for i in range(12)]
    w = {0: s36[:]}
    w[1] = [s36[i] if i < 18 else 1.0 if i < 24 else s12[i - 18] if i < 30 else 0.0 for i in range(36)]
    w[3] = [0.0 if i < 6 else s12[i - 6] if i < 12 else 1.0 if i < 18 else s36[i] for i in range(36)]
    return w, s12


def ymap(n_half, i):
    """IMDCT output x_i (i = 0 .. 2 n_half - 1, n_half = N = 18 or 6) as sign * y(n) of the DCT-IV y (section 3): x_i = y(i + N/2) extended by
    y(-1-n) = y(n), y(2N-1-n) = -y(n), y(n + 2N) = -y(n). Returns (sign, n)."""
    N = n_half
    n = i + N // 2
    sign = 1
    while n >= 2 * N: n -= 2 * N; sign = -sign
    if n >= N: n = 2 * N - 1 - n; sign = -sign
    return sign, n


def post_coefs(N, win):
    """z_i = w_i x_i = Ur_p A_i + Ui_p B_i (section 4): y(2p) = Ur c_p + Ui s_p, y(N-1-2p) = Ur s_p - Ui c_p, theta_p = pi (p + 1/8) / N.
    -> list over i of (p, A_i, B_i) as floats."""
    out = []
    for i in range(2 * N):
        sg, n = ymap(N, i)
        if n % 2 == 0:
            p = n // 2; th = math.pi * (p + 0.125) / N; a, b = math.cos(th), math.sin(th)
        else:
            p = (N - 1 - n) // 2; th = math.pi * (p + 0.125) / N; a, b = math.sin(th), -math.cos(th)
        out.append((p, sg * win[i] * a, sg * win[i] * b))
    return out


def tables():
    T = {}
    T["mp3v2_aa_cs"] = [q31(1 / math.sqrt(1 + c * c)) for c in CI]
    T["mp3v2_aa_ca"] = [q31(c / math.sqrt(1 + c * c)) for c in CI]
    T["mp3v2_aa_cs_u32"] = [q32u(1 / math.sqrt(1 + c * c)) for c in CI]
    T["mp3v2_aa_ca_u32"] = [q32u(-c / math.sqrt(1 + c * c)) for c in CI]
    pre18 = []
    for m in range(9):
        th = math.pi * (m + 0.125) / 18; pre18 += [q31(math.cos(th)), q31(math.sin(th))]
    T["mp3v2_pre18"] = pre18
    pre6 = []
    for m in range(3):
        th = math.pi * (m + 0.125) / 6; pre6 += [q31(math.cos(th)), q31(math.sin(th))]
    T["mp3v2_pre6"] = pre6
    tw = []
    for k in (1, 2, 4):
        th = 2 * math.pi * k / 9; tw += [q31(math.cos(th)), q31(math.sin(th))]
    T["mp3v2_tw9"] = tw
    T["mp3v2_k3"] = [q31(math.sqrt(3) / 2)]
    w, s12 = windows()
    # long blocks: per window type (0, 1, 3) and p = 0..8 eight coefficients: the outputs q, 17-q (overlap-add region, i < 18) and 18+q, 35-q (stored region)
    post18 = []
    Q = [8, 6, 4, 2, 0, 1, 3, 5, 7]
    for t in (0, 1, 3):
        pc = post_coefs(18, w[t])
        for p in range(9):
            q = Q[p]
            for i in (q, 17 - q, 18 + q, 35 - q):
                assert pc[i][0] == p, (t, p, i)
                post18 += [q31(pc[i][1]), -q31(pc[i][2])]          # (A, -B): the fast pair forms floor(U_r A) - floor(U_i (-B)) (section 6)
    T["mp3v2_post18"] = post18
    T["mp3v2_q18"] = Q
    # short blocks: per output i = 0..11 of one window: (A_i, B_i); source p in mp3v2_p6
    pc6 = post_coefs(6, s12)
    T["mp3v2_post6"] = [q31(v) for _, a, b in pc6 for v in (a, b)]
    T["mp3v2_p6"] = [p for p, _, _ in pc6]
    return T


def render():
    T = tables()
    L = ["// SPDX-License-Identifier: Apache-2.0", "// Copyright 2026 alfatreze", "/* GENERATED FILE: do not edit. Written by tools/mp3v2/gen_imdct_tables.py (Mera WP-16); `--check` reproduces it byte for byte.",
         " * Source: the formulas of ISO/IEC 11172-3 Layer III (alias-reduction c_i, IMDCT, windows) and the factorisation of the IMDCT derivation.",
         " * Own code (Tau Alpha, Apache-2.0). Every value is round(c * 2^31), |c| < 1 (Q31), except the *_u32 tables: round(c * 2^32), 0 < c < 1 (unsigned Q32). */",
         "#ifndef FW2_DECODE_MP3V2_IMDCT_TABLES_H", "#define FW2_DECODE_MP3V2_IMDCT_TABLES_H", "#include <stdint.h>", ""]
    doc = {
        "mp3v2_aa_cs": "alias reduction cs_i = 1/sqrt(1 + c_i^2), i = 0..7 (derivation section 1)",
        "mp3v2_aa_ca": "alias reduction ca_i = c_i/sqrt(1 + c_i^2)",
        "mp3v2_aa_cs_u32": "alias reduction cs_i as unsigned Q32 (for mulhsu; the fast arithmetic, section 6)",
        "mp3v2_aa_ca_u32": "alias reduction -ca_i = |ca_i| as unsigned Q32 (every c_i is negative)",
        "mp3v2_pre18": "long DCT-IV pre-twiddle, m = 0..8: cos, sin of pi (m + 1/8) / 18 (section 3)",
        "mp3v2_pre6": "short DCT-IV pre-twiddle, m = 0..2: cos, sin of pi (m + 1/8) / 6",
        "mp3v2_tw9": "9-point DFT inner twiddles W9^k, k = 1, 2, 4: cos, sin of 2 pi k / 9 (section 3.2)",
        "mp3v2_k3": "sqrt(3)/2 of the 3-point DFT",
        "mp3v2_post18": "long post-twiddle x window x sign, [type 0,1,3][p 0..8][outputs q, 17-q, 18+q, 35-q][A, -B] (section 4; B stored negated, section 6)",
        "mp3v2_q18": "long blocks: output position q of each p (section 4)",
        "mp3v2_post6": "short post-twiddle x window x sign, [i 0..11][A, B]",
        "mp3v2_p6": "short blocks: the p each output i = 0..11 reads",
    }
    for name, vals in T.items():
        ty = "uint8_t" if name in ("mp3v2_q18", "mp3v2_p6") else "uint32_t" if name.endswith("_u32") else "int32_t"
        L.append("/* %s */" % doc[name])
        L.append("static const %s %s[%d] = {" % (ty, name, len(vals)))
        for k in range(0, len(vals), 8):
            L.append("    " + ", ".join(str(v) for v in vals[k:k + 8]) + ",")
        L.append("};")
    L += ["", "#endif /* FW2_DECODE_MP3V2_IMDCT_TABLES_H */", ""]
    return "\n".join(L)


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        ok = OUT.exists() and OUT.read_text() == text
        print("imdct_tables.h", "matches" if ok else "DIFFERS")
        sys.exit(0 if ok else 1)
    OUT.write_text(text)
    print("wrote", OUT.relative_to(ROOT))
