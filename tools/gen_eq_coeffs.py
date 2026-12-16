#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Biquad EQ coefficient design, quantiser and report (Apache-2.0, Tau Alpha). Rewritten clean-room from the callers' contract (tools/lab/halcyon_model.py,
tools/gen_halcyon_tab.py, sim/test_halcyon_*.py, tools/lab/eq_*.py) and the committed outputs (fw2/cores/halcyon_tab.h, tools/halcyon_presets_q22.json).

    python3 tools/gen_eq_coeffs.py          # report of the five-band preset set + ASCII response curves (EQ_COEF_BITS=24 for Q2.22)

CONTRACT (module API)
  FS = 48000.  CW = EQ_COEF_BITS (18 or 24, default 18, read at import); QF = CW - 2 fractional bits (Q2.16 / Q2.22); QSCALE = 2**QF;
  QMIN, QMAX = -2**(CW-1), 2**(CW-1) - 1.
  FREQS: 73 log-spaced points 20 Hz .. 20 kHz, 20 * 1000**(k/72).
  Coefficient tuples are (b0, b1, b2, a1, a2) with a0 normalised to 1:  H(z) = (b0 + b1 z^-1 + b2 z^-2) / (1 + a1 z^-1 + a2 z^-2).
  design(kind, f0, q, gain_db)   RBJ cookbook, floats. kind: "peak", "lowshelf", "highshelf" (shelves take the slope S in place of Q; a negative
                                 radicand raises ValueError).
  clamp_slope(S)                 max(0.1, min(1.0, S)).
  analog_response(kind, f0, q, gain_db, f)   complex response of the analog RBJ prototype at f Hz (shelves use the clamped slope).
  design_matched(...)            Levenberg-Marquardt fit of the five digital coefficients to the analog prototype's dB response on a dense log grid.
  design_stage(kind, f0, q, gain_db, matched=False)   0 dB: exactly design() (bit-exact bypass); else design() or design_matched(); shelves clamp S.
  quantise(v, label, errs)       round(v * QSCALE); out of range is clamped and a message appended to errs.
  quantise_checked(biquad, label, errs)   tuple of five ints; also appends a message if the quantised poles are not inside the unit circle.
  stable(stages)                 every stage (ints or floats on the QSCALE scale) has both poles strictly inside the unit circle.
  response_db(stages, f)         summed dB magnitude of the cascade at f Hz (stages on the QSCALE scale).
  loudness_preamp_db(stages)     -10 log10 of the mean |H|^2 over FREQS[1:] (the 72 points above 20 Hz), i.e. the gain that gives the level back.
"""
import math, os, sys

FS = 48000.0
CW = int(os.environ.get("EQ_COEF_BITS", "18"))
assert CW in (18, 24), "EQ_COEF_BITS must be 18 or 24"
QF = CW - 2
QSCALE = 1 << QF
QMIN, QMAX = -(1 << (CW - 1)), (1 << (CW - 1)) - 1
FREQS = [20.0 * (1000.0 ** (k / 72.0)) for k in range(73)]

# five-band preset set the report prints: (name, gains in dB for the bands below)
BANDS = [("lowshelf", 80.0, 0.7), ("peak", 250.0, 1.0), ("peak", 1000.0, 1.0), ("peak", 4000.0, 1.0), ("highshelf", 12000.0, 0.7)]
PRESETS = [("FLAT", [0, 0, 0, 0, 0]), ("BASS", [0, 0, 0, 0, 0])]


def clamp_slope(s):
    return max(0.1, min(1.0, s))


def design(kind, f0, q, gain_db):
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / FS
    cw, sw = math.cos(w0), math.sin(w0)
    if kind == "peak":
        al = sw / (2.0 * q)
        b0, b1, b2 = 1 + al * A, -2 * cw, 1 - al * A
        a0, a1, a2 = 1 + al / A, -2 * cw, 1 - al / A
    elif kind in ("lowshelf", "highshelf"):
        al = sw / 2.0 * math.sqrt((A + 1.0 / A) * (1.0 / q - 1.0) + 2.0)
        t = 2.0 * math.sqrt(A) * al
        if kind == "lowshelf":
            b0 = A * ((A + 1) - (A - 1) * cw + t)
            b1 = 2 * A * ((A - 1) - (A + 1) * cw)
            b2 = A * ((A + 1) - (A - 1) * cw - t)
            a0 = (A + 1) + (A - 1) * cw + t
            a1 = -2 * ((A - 1) + (A + 1) * cw)
            a2 = (A + 1) + (A - 1) * cw - t
        else:
            b0 = A * ((A + 1) + (A - 1) * cw + t)
            b1 = -2 * A * ((A - 1) + (A + 1) * cw)
            b2 = A * ((A + 1) + (A - 1) * cw - t)
            a0 = (A + 1) - (A - 1) * cw + t
            a1 = 2 * ((A - 1) - (A + 1) * cw)
            a2 = (A + 1) - (A - 1) * cw - t
    else:
        raise ValueError("unknown stage kind %r" % kind)
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def analog_response(kind, f0, q, gain_db, f):
    A = 10.0 ** (gain_db / 40.0)
    s = 1j * f / f0
    if kind == "peak":
        return (s * s + s * (A / q) + 1) / (s * s + s / (A * q) + 1)
    S = clamp_slope(q)
    inv_q = math.sqrt((A + 1.0 / A) * (1.0 / S - 1.0) + 2.0)
    r = math.sqrt(A) * inv_q
    if kind == "lowshelf":
        return A * (s * s + r * s + A) / (A * s * s + r * s + 1)
    if kind == "highshelf":
        return A * (A * s * s + r * s + 1) / (s * s + r * s + A)
    raise ValueError("unknown stage kind %r" % kind)


def _dig_db(c, fr):
    import numpy as np
    z = np.exp(-2j * np.pi * fr / FS)
    h = (c[0] + c[1] * z + c[2] * z * z) / (1 + c[3] * z + c[4] * z * z)
    return 20 * np.log10(np.abs(h))


def design_matched(kind, f0, q, gain_db):
    """Least-squares fit (in dB, equal weight per log-spaced frequency, 20 Hz .. 20 kHz) of a stable biquad to the analog prototype."""
    import numpy as np
    start = design(kind, f0, clamp_slope(q) if kind != "peak" else q, gain_db)
    fr = 20.0 * 1000.0 ** (np.arange(241) / 240.0)
    tgt = np.array([20 * math.log10(abs(analog_response(kind, f0, q, gain_db, f))) for f in fr])
    x = np.array(start, dtype=float)

    def res(p):
        return _dig_db(p, fr) - tgt

    def ok(p):
        return abs(p[4]) < 1 and abs(p[3]) < 1 + p[4]

    lam, r = 1e-3, res(x)
    cost = float(r @ r)
    for _ in range(200):
        J = np.empty((len(fr), 5))
        for i in range(5):
            h = 1e-7
            d = x.copy(); d[i] += h
            J[:, i] = (res(d) - r) / h
        g, H = J.T @ r, J.T @ J
        improved = False
        for _ in range(12):
            step = np.linalg.solve(H + lam * np.diag(np.diag(H) + 1e-12), -g)
            y = x + step
            if ok(y):
                ry = res(y)
                cy = float(ry @ ry)
                if cy < cost:
                    done = cost - cy < 1e-18 * max(cost, 1e-30) + 1e-24
                    x, r, cost, lam, improved = y, ry, cy, max(lam / 3, 1e-12), True
                    break
            lam *= 4
        if not improved or done:
            break
    return tuple(float(v) for v in x)


def design_stage(kind, f0, q, gain_db, matched=False):
    if kind != "peak":
        q = clamp_slope(q)
    if gain_db == 0.0:
        return design(kind, f0, q, gain_db)
    return design_matched(kind, f0, q, gain_db) if matched else design(kind, f0, q, gain_db)


def quantise(v, label, errs):
    n = int(round(v * QSCALE))
    if n < QMIN or n > QMAX:
        errs.append("%s: %.6f is outside the Q2.%d range" % (label, v, QF))
        n = max(QMIN, min(QMAX, n))
    return n


def stable(stages):
    for c in stages:
        a1, a2 = c[3] / QSCALE, c[4] / QSCALE
        if not (abs(a2) < 1.0 and abs(a1) < 1.0 + a2):
            return False
    return True


def quantise_checked(b, label, errs):
    c = tuple(quantise(v, "%s[%d]" % (label, i), errs) for i, v in enumerate(b))
    if not stable([c]):
        errs.append("%s: poles not inside the unit circle after quantisation to Q2.%d" % (label, QF))
    return c


def response_db(stages, f):
    z = complex(math.cos(2 * math.pi * f / FS), -math.sin(2 * math.pi * f / FS))
    tot = 0.0
    for c in stages:
        b0, b1, b2, a1, a2 = (v / QSCALE for v in c)
        h = (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
        tot += 20 * math.log10(abs(h))
    return tot


def loudness_preamp_db(stages):
    acc = 0.0
    for f in FREQS[1:]:
        acc += 10 ** (response_db(stages, f) / 10.0)
    return -10 * math.log10(acc / (len(FREQS) - 1))


def _stages(gains):
    return [design_stage(k, f, q, g) for (k, f, q), g in zip(BANDS, gains)]


def _plot(stages, pre, width=61, top=4.0, rows=19):
    grid = [[" "] * width for _ in range(rows)]
    zero = int(round(top))
    for c in range(width):
        grid[zero][c] = "-"
    for c in range(width):
        f = 20.0 * 1000.0 ** (c / (width - 1.0))
        v = response_db(stages, f) + pre
        r = int(round(top - v))
        if 0 <= r < rows:
            grid[r][c] = "*"
    out = []
    for r in range(rows):
        lab = "%+7.1f" % (top - r) if r % 3 == 0 else " " * 7
        out.append("  %s |%s" % (lab, "".join(grid[r])))
    axis = [" "] * width
    for tag, f in (("100", 100.0), ("1k", 1000.0), ("10k", 10000.0)):
        c = int(round(math.log10(f / 20.0) / 3.0 * (width - 1)))
        for i, ch in enumerate(tag):
            axis[c + i - len(tag) // 2] = ch
    out.append("         +" + "-" * width)
    out.append("         " + "".join(axis) + "  (20 Hz .. 20 kHz, log)")
    return out


def main():
    print("Preset EQ coefficients -- Q2.%d (%d-bit signed), Fs = %d Hz" % (QF, CW, FS))
    print("Bands: " + ", ".join("%s %dHz Q%.2f" % (k, f, q) for k, f, q in BANDS))
    print()
    data, errs, tight = [], [], (None, None)
    for name, gains in PRESETS:
        st = [list(quantise_checked(c, "%s/%d" % (name, i), errs)) for i, c in enumerate(_stages(gains))]
        q = [tuple(c) for c in st]
        peak = max(response_db(q, f) for f in FREQS)
        pre = loudness_preamp_db(q)
        pre = pre if pre <= 0 else 0.0
        worst = peak + pre
        data.append((name, q, pre, peak))
        print("  %-10s preamp %6.2f dB (peak-match would be %+6.2f) -> worst-case tone %+.2f dB %s" % (name, pre, -peak, worst, "-> saturates" if worst > 0.005 else ""))
        if name != "FLAT":
            for (k, f, _), c in zip(BANDS, q):
                m = min(QMAX - max(c), min(c) - QMIN)
                if tight[0] is None or m < tight[0]:
                    tight = (m, "%s %dHz" % (name, f))
    print()
    print("Tightest Q2.%d margin: %d counts (%s) -- 0 would mean the format is too narrow." % (QF, tight[0], tight[1]))
    print()
    print("=== magnitude response of the QUANTISED cascade, preamp applied ===")
    print()
    for name, q, pre, peak in data:
        if name == "FLAT":
            print("  FLAT        true bypass in the RTL -- not evaluated here, and not a unity biquad (which would still round).")
            print()
            continue
        print("  %s   preamp %.2f dB" % (name, pre))
        print("\n".join(_plot(q, pre)))
        print()
    print()
    if errs:
        print("\n".join(errs))
        sys.exit(1)
    print("all coefficient checks pass")


if __name__ == "__main__":
    main()
