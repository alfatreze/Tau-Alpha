#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera (MP3 decoder v2), WP-17: writes fw2/decode/mp3v2/dct32_core.h, the straight-line fixed-point 32-point DCT-II that turns one slot of subband samples into
the window unit's words. Own code (Tau Alpha, Apache-2.0), derived from the DEFINITION of the transform (X[m] = sum_k S[k] cos(m (2k+1) pi / 64), the unit ABI of
docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md) by the even/odd split and the DCT-IV-through-a-half-length-complex-DFT reduction derived in
docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md section 3 and in docs/specs/features/mera/MP3_V2_DCT32_DERIVATION.md. No decoder's DCT was read.

  gen_dct32.py            write the header
  gen_dct32.py --check    exit 1 if the header in the tree differs from what this script writes
  gen_dct32.py --stats    print the node counts and the largest L1 norm of every node class

The script builds the factorisation as a graph of nodes, each carrying its EXACT linear form over the 32 inputs (float64). It asserts that the outputs equal the
DCT-II matrix to 1e-12, records the L1 norm of every node (the largest magnitude a node can reach per unit of input bound: the no-wrap proof of the derivation
note, section 4) and emits C. Node kinds:
  add: a sum of +-1 times other nodes (exact in int32 under the bound);
  mac: a sum of one or two products by coefficients 0 < |c| < 1, stored as unsigned Q32 magnitudes (the sign is in the code), taken with mulhsu.
Arithmetic of a mac (selected at build time by MP3V2_DCT32_EXACT):
  default: every product truncated (floor, the mulhsu high word) and the bias added back as a constant: (n_plus - n_minus) / 2 for an even number of truncated
           terms (floor(a) + floor(b) + 1, floor(a) - floor(b) + 0: error in (-1, 1], mean 0; the WP-16 rule, D-C11); a single product is rounded;
  exact:   every product rounded half up (mul, mulhsu, the low word's bit 31)."""
import math, os, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "fw2/decode/mp3v2/dct32_core.h"
N = 32


def m_of_p(P):
    """the unit's push order: P0 = X[0], P1..P16 = X[16..31], P17..P31 = X[15..1] (ABI section 3)"""
    return 0 if P == 0 else (15 + P if P <= 16 else 32 - P)


def p_of_m(m):
    return 0 if m == 0 else (m - 15 if m >= 16 else 32 - m)


class Graph:
    """nodes in creation order, which is the emission order of the C code: the order is chosen so that few values are live at once (rv32 has about 27
    usable registers; a spilled value costs a store and a load): the odd half (the DCT-IV) of each level is computed and its outputs are stored before the even
    half starts, and the inputs are loaded again for the even half instead of being kept in registers"""
    def __init__(self):
        self.nodes = []          # (kind, form, payload)

    def load(self, k):
        f = np.zeros(N); f[k] = 1.0
        self.nodes.append(("in", f, k)); return len(self.nodes) - 1

    def add(self, terms):
        """terms: [(node, sign)] -> node"""
        terms = [(a, s) for a, s in terms]
        if len(terms) == 1 and terms[0][1] == 1:
            return terms[0][0]
        f = sum(s * self.nodes[a][1] for a, s in terms)
        self.nodes.append(("add", f, terms)); return len(self.nodes) - 1

    def mac(self, terms):
        """terms: [(node, coefficient)] with 0 < |c| < 1 -> node"""
        assert 1 <= len(terms) <= 2
        for _, c in terms: assert 1e-9 < abs(c) < 1 - 1e-9, c
        f = sum(c * self.nodes[a][1] for a, c in terms)
        self.nodes.append(("mac", f, terms)); return len(self.nodes) - 1


def cmul(g, re, im, phi):
    """(re + i im) e^{-i phi}, 0 < phi < pi/2: Re = re cos + im sin, Im = im cos - re sin"""
    c, s = math.cos(phi), math.sin(phi)
    return g.mac([(re, c), (im, s)]), g.mac([(im, c), (re, -s)])


def dft(g, u):
    """complex DFT (W = e^{-2 pi i / H}) of the list u of (re, im) nodes, radix 2, decimation in time"""
    H = len(u)
    if H == 1:
        return u
    E, O = dft(g, u[0::2]), dft(g, u[1::2])
    out = [None] * H
    for p in range(H // 2):
        orr, oi = O[p]
        q = p * 8 // H if (p * 8) % H == 0 else None      # p / H in eighths of a turn
        if p == 0:
            tr, ti = orr, oi
        elif 4 * p == H:                                      # W = -i: (x + iy)(-i) = y - ix
            tr, ti = oi, ("neg", orr)
        elif 8 * p == H:                                      # W = (1 - i)/sqrt2: ((x + y) + i (y - x)) / sqrt2
            a, b = g.add([(orr, 1), (oi, 1)]), g.add([(oi, 1), (orr, -1)])
            tr, ti = g.mac([(a, 1 / math.sqrt(2))]), g.mac([(b, 1 / math.sqrt(2))])
        elif 8 * p == 3 * H:                                  # W = (-1 - i)/sqrt2: ((y - x) - i (x + y)) / sqrt2
            a, b = g.add([(oi, 1), (orr, -1)]), g.add([(orr, 1), (oi, 1)])
            tr, ti = g.mac([(a, 1 / math.sqrt(2))]), ("neg", g.mac([(b, 1 / math.sqrt(2))]))
        else:
            raise AssertionError("twiddle not used for H <= 8")
        er, ei = E[p]
        out[p] = (_sum(g, er, tr, 1), _sum(g, ei, ti, 1))
        out[p + H // 2] = (_sum(g, er, tr, -1), _sum(g, ei, ti, -1))
    return out


def _sum(g, a, b, sign):
    """a + sign * b where b may be ("neg", node)"""
    if isinstance(b, tuple):
        return g.add([(a, 1), (b[1], -sign)])
    return g.add([(a, 1), (b, sign)])


def dct4(g, b):
    """DCT-IV of M points (Y[r] = sum_k b_k cos(pi (2r+1)(2k+1) / (4M))) through an M/2-point complex DFT (derivation section 3 of the IMDCT note, N := M)"""
    M = len(b)
    if M == 2:                                                 # one rotation by pi/8: Y0 = b0 c + b1 s, Y1 = b0 s - b1 c
        c, s = math.cos(math.pi / 8), math.sin(math.pi / 8)
        return [g.mac([(b[0], c), (b[1], s)]), g.mac([(b[0], s), (b[1], -c)])]
    H = M // 2
    u = [cmul(g, b[2 * m], b[M - 1 - 2 * m], math.pi * (m + 0.125) / M) for m in range(H)]
    U = dft(g, u)
    Y = [None] * M
    for p in range(H):
        ur, ui = U[p]
        if isinstance(ui, tuple) or isinstance(ur, tuple):
            raise AssertionError("negated DFT output reaches the post-twiddle")
        zr, zi = cmul(g, ur, ui, math.pi * (p + 0.125) / M)
        Y[2 * p] = zr
        Y[M - 1 - 2 * p] = ("neg", zi)
    return Y


def dct2(g, x, top=False):
    """DCT-II of len(x) points (X[m] = sum_k x_k cos(pi m (2k+1) / (2 len))): X[2r] = DCT-II(a)[r], X[2r+1] = DCT-IV(b)[r] with a_k = x_k + x_{n-1-k},
    b_k = x_k - x_{n-1-k}. top: x are input indices, loaded from memory (twice: once for b, once for a). The odd half is built first (see Graph)."""
    n = len(x)
    if n == 2:
        d = g.add([(x[0], 1), (x[1], -1)])
        return [g.add([(x[0], 1), (x[1], 1)]), g.mac([(d, 1 / math.sqrt(2))])]
    h = n // 2
    ld = (lambda k: g.load(x[k])) if top else (lambda k: x[k])
    bb = [g.add([(ld(k), 1), (ld(n - 1 - k), -1)]) for k in range(h)]
    O = dct4(g, bb)
    a = [g.add([(ld(k), 1), (ld(n - 1 - k), 1)]) for k in range(h)]
    E = dct2(g, a)
    out = [None] * n
    for r in range(h):
        out[2 * r], out[2 * r + 1] = E[r], O[r]
    return out


def _node(v): return v[1] if isinstance(v, tuple) else v
def _sgn(v): return -1 if isinstance(v, tuple) else 1


def build():
    g = Graph()
    X = dct2(g, list(range(N)), top=True)
    ref = np.cos(np.pi * np.arange(N)[:, None] * (2 * np.arange(N)[None, :] + 1) / (2 * N))
    for m in range(N):
        f = -g.nodes[X[m][1]][1] if isinstance(X[m], tuple) else g.nodes[X[m]][1]
        assert np.max(np.abs(f - ref[m])) < 1e-12, ("DCT-II mismatch", m)
    check_no_wrap(g)
    return g, X


def q32u(c):
    r = int(math.floor(abs(c) * 2 ** 32 + 0.5))
    assert 0 < r < 2 ** 32, c
    return r


def bounds(g, mode="fast"):
    """per node: (L1 norm, worst-case absolute arithmetic error in LSB of the node) -- the error of a pair of truncated products with the bias constant is in
    (-1, 1], of a rounded product at most 1/2; sums add the errors; a product scales its input's error by |c|"""
    l1, err = [], []
    for k, f, p in g.nodes:
        l1.append(float(np.sum(np.abs(f))))
        if k == "in": err.append(0.0)
        elif k == "add": err.append(sum(err[a] for a, _ in p))
        else: err.append(sum(abs(c) * err[a] for a, c in p) + (1.0 if (len(p) == 2 and mode == "fast") else 0.5 * len(p)))
    return l1, err


def l1_ab(f):
    """L1 norm of an x-form over the first-stage variables a_k = x_k + x_{31-k}, b_k = x_k - x_{31-k} (x_k = (a_k + b_k)/2, x_{31-k} = (a_k - b_k)/2)"""
    k = np.arange(N // 2)
    return float(np.sum(np.abs((f[k] + f[N - 1 - k]) / 2)) + np.sum(np.abs((f[k] - f[N - 1 - k]) / 2)))


def first_stage(g):
    return {i for i, (k, _, p) in enumerate(g.nodes) if k == "add" and all(g.nodes[a][0] == "in" for a, _ in p)}


def check_no_wrap(g):
    """the no-wrap proof (derivation note section 4). The core checks the 32 first-stage values a_k, b_k against [-2^27, 2^27) before it computes anything
    from them (the first-stage sums themselves are unsigned, so an input outside the range cannot overflow); every later node is then bounded by its L1 norm
    over (a, b) times 2^27, plus its arithmetic error. A node without arithmetic error (sums of +-1 terms only) of L1 norm 16 reaches at most 2^31 - 8 or
    exactly -2^31 (it needs every a or b at -2^27, the only value allowed to reach 2^27); every other node keeps its worst error inside the remaining margin."""
    fs = first_stage(g)
    for mode in ("fast", "exact"):
        _, err = bounds(g, mode)
        for i, (k, f, p) in enumerate(g.nodes):
            if k == "in" or i in fs: continue
            n, e = l1_ab(f), err[i]
            if e == 0.0: assert n <= 16 + 1e-12, (i, n)
            else: assert n * 2 ** 27 + e < 2 ** 31 - 1, (i, n, e)


def stats(g, X):
    l1 = [float(np.sum(np.abs(f))) for _, f, _ in g.nodes]
    kinds = {}
    for (k, f, p), n in zip(g.nodes, l1):
        if k == "in": continue
        key = k if k == "add" else "mac%d" % len(p)
        c = kinds.setdefault(key, [0, 0.0]); c[0] += 1; c[1] = max(c[1], n)
    out_l1 = max(l1[_node(v)] for v in X)
    _, ef = bounds(g, "fast"); _, ee = bounds(g, "exact")
    return dict(out_err_bound_fast=max(ef[_node(v)] for v in X), out_err_bound_exact=max(ee[_node(v)] for v in X), kinds=kinds, max_l1=max(l1), max_l1_mac=max(n for (k, _, _), n in zip(g.nodes, l1) if k == "mac"), max_l1_out=out_l1,
                products=sum(len(p) for k, _, p in g.nodes if k == "mac"))


def emit(g, X):
    """C source of the core. Coefficients come through the pointer k (so the compiler loads them, one lw each, instead of building 32-bit immediates)."""
    coef, cidx = [], {}
    lines = []
    used = set()
    for k, f, p in g.nodes:
        if k == "add":
            for a, _ in p: used.add(a)
        elif k == "mac":
            for a, _ in p: used.add(a)
    for v in X: used.add(_node(v))

    recent, prev_recent = {}, {}                                # coefficient index -> local variable, shared by the two nodes of a rotation

    def cref(c):
        u = q32u(c)
        if u not in cidx: cidx[u] = len(coef); coef.append(u)
        j = cidx[u]
        if os.environ.get("NOCSE"): return "k[%d]" % j
        if j in prev_recent: recent[j] = prev_recent[j]; return prev_recent[j]
        if j not in recent:
            recent[j] = "c%d_%d" % (j, len(lines)); lines.append("    const uint32_t %s = k[%d];" % (recent[j], j))
        return recent[j]

    store = {}                                                  # node -> [(m, sign)]: each output is stored as soon as it exists (not kept live)
    for m in range(N):
        store.setdefault(_node(X[m]), []).append((m, _sgn(X[m])))
    fs = sorted(first_stage(g))
    groups = [fs[:N // 2], fs[N // 2:]]                         # the 16 b_k (built first), then the 16 a_k
    assert len(fs) == N and all(len(gr) == N // 2 for gr in groups)
    lines.append("    uint32_t o = 0, oi = 0;")
    for i, (k, f, p) in enumerate(g.nodes):
        if k != "mac":
            prev_recent, recent = recent, {}
        if k == "in":
            if i in used: lines.append("    const int32_t v%d = x[%d];" % (i, p))
        elif i in fs:
            # first-stage sums of two inputs: unsigned (an input outside the range cannot overflow), then checked against [-2^27, 2^27) before any use.
            # A wrapped sum can look in range (only when both inputs are within 2^28 of the extremes), so with the b_k the input x_k is also checked against
            # [-2^30, 2^30): then b_k cannot have wrapped, |x_{31-k}| < 2^30 + 2^27, and a wrapped a_k lands outside the range (derivation note section 4).
            (a, sa), (b, sb) = p
            assert sa == 1
            lines.append("    const int32_t v%d = (int32_t)((uint32_t)v%d %s (uint32_t)v%d);" % (i, a, "+" if sb > 0 else "-", b))
            lines.append("    o |= (uint32_t)v%d + (1u << 27);" % i)
            if i in groups[0]:
                lines.append("    oi |= (uint32_t)v%d + (1u << 30);" % a)
            if i == groups[0][-1]:
                lines.append("    if ((o | (oi >> 3)) >= (1u << 28)) return 1;   /* an input of 8 full scale or more, or a b_k outside [-2^27, 2^27): the caller scales */")
            if i == groups[1][-1]:
                lines.append("    if (o >= (1u << 28)) return 1;                 /* an a_k outside [-2^27, 2^27): the caller scales the slot */")
        elif k == "add":
            e = " ".join(("+ " if s > 0 else "- ") + "v%d" % a for a, s in p)
            lines.append("    const int32_t v%d = %s;" % (i, e[2:] if e.startswith("+ ") else "-" + e[2:]))
        else:
            prev_recent, recent = recent, {}
            terms = [(a, c) for a, c in p]
            npos = sum(1 for _, c in terms if c > 0); nneg = len(terms) - npos
            if len(terms) == 2:
                parts = ["%sTR(v%d, %s)" % ("+ " if c > 0 else "- ", a, cref(c)) for a, c in terms]
                kc = (npos - nneg) // 2
                e = " ".join(parts)
                e = e[2:] if e.startswith("+ ") else "-" + e[2:]
                lines.append("    const int32_t v%d = %s + K2(%d);" % (i, e, kc))
            else:
                a, c = terms[0]
                lines.append("    const int32_t v%d = %sRN(v%d, %s);" % (i, "" if c > 0 else "-", a, cref(c)))
        for m, sg in store.get(i, []):
            src = "(rnd - v%d)" % i if sg < 0 else "(v%d + rnd)" % i
            lines.append("    w[%d] = %s >> sh;   /* X[%d] */" % (p_of_m(m), src, m))
    return coef, lines


HEADER = """// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* GENERATED by tools/mp3v2/gen_dct32.py: do not edit (python3 tools/mp3v2/gen_dct32.py writes it; --check verifies it in the test).
 * Mera WP-17: the straight-line 32-point DCT-II of one slot, X[m] = sum_k x[k] cos(m (2k+1) pi / 64), as a graph of %(nodes)d nodes (%(adds)d sums of +-1 terms, %(macs)d
 * products-and-sums, %(prods)d products), derived in the DCT32 notes. Own code (Tau Alpha, Apache-2.0).
 * Input x[32]: Q27 integers of the slot's subband samples divided by 2^s, |x| <= 2^26 (the caller's block scale). Every node's largest magnitude is its L1 norm
 * times 2^26: the largest L1 norm of any node is %(maxl1).3f (the outputs: %(maxout).3f, the products: %(maxmac).3f), so no node exceeds 2^31 - 1 for any admissible input
 * (the derivation note's no-wrap proof; the arithmetic errors, a few units, are covered by the margin stated there).
 * Output: w[P] = (X[m(P)] + rnd) >> sh in the unit's push order P (P0 = X[0], P1..16 = X[16..31], P17..31 = X[15..1]).
 * TR(a, k): floor(a k / 2^32) (mulhsu); RN(a, k): rounded half up; K2(n): the bias constant of a pair of truncated products (default build), 0 in the exact build. */
#ifndef FW2_DECODE_MP3V2_DCT32_CORE_H
#define FW2_DECODE_MP3V2_DCT32_CORE_H
#include <stdint.h>

static const uint32_t mp3v2_dct32_k[%(ncoef)d] = {
%(coefs)s
};

static int __attribute__((noinline)) mp3v2_dct32_core(const int32_t *x, int32_t *w, int sh, int32_t rnd, const uint32_t *k)
{
%(body)s
    return 0;
}

#endif /* FW2_DECODE_MP3V2_DCT32_CORE_H */
"""


def render():
    g, X = build()
    st = stats(g, X)
    coef, lines = emit(g, X)
    cs = ",\n".join("    " + ", ".join("0x%08Xu" % c for c in coef[i:i + 6]) for i in range(0, len(coef), 6))
    return HEADER % dict(nodes=sum(1 for n in g.nodes if n[0] != "in"), adds=st["kinds"]["add"][0], macs=st["kinds"]["mac1"][0] + st["kinds"]["mac2"][0], prods=st["products"],
                         maxl1=st["max_l1"], maxout=st["max_l1_out"], maxmac=st["max_l1_mac"], ncoef=len(coef), coefs=cs, body="\n".join(lines))


def main(argv):
    if "--stats" in argv:
        g, X = build(); print(stats(g, X)); return 0
    txt = render()
    if "--check" in argv:
        if not OUT.exists() or OUT.read_text() != txt:
            print("dct32_core.h differs from the generator's output"); return 1
        print("dct32_core.h matches the generator"); return 0
    OUT.write_text(txt)
    print("wrote", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
