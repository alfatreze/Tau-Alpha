#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The card theme format's rules (tools/tau_assets.py packs themes/*.json and themes/user_examples into tau-assets.bin's THEM section) and the text-weight report.
The BUILT-IN themes are themes/set/builtin.json and tools/theme_set.py.

    python3 tools/gen_themes.py            # print the contrast and text-weight report for themes/*.json
    python3 tools/gen_themes.py --check    # exit 1 if a theme is incomplete or a contrast rule fails
"""
import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_text_gamma as gtg  # noqa: E402

# Role keys in theme files, in the C enum's names (theme.h). Accent, bg/top and accent-2 are not in the files:
# accent is the user's palette pick, bg/top is derived from it at the theme's bg_luma.
ROLES = [("bg_bottom", "TR_BG_BOTTOM"), ("surface", "TR_SURFACE"), ("surface_track", "TR_SURFACE_TRACK"),
         ("text_primary", "TR_TEXT_PRIMARY"), ("text_secondary", "TR_TEXT_SECONDARY"), ("on_accent", "TR_ON_ACCENT"),
         ("ok", "TR_OK"), ("warn", "TR_WARN"), ("danger", "TR_DANGER"), ("base", "TR_BASE"), ("chrome", "TR_CHROME"),
         ("pill", "TR_PILL"), ("error", "TR_ERROR"), ("faint", "TR_FAINT"), ("splash_bg", "TR_SPLASH_BG"),
         ("splash_bar", "TR_SPLASH_BAR"), ("fs_red", "TR_FS_RED"), ("fs_track", "TR_FS_TRACK")]
# The built-in default colours (the old player's TH_DEF_* values, kept here since its theme.h was retired): theme 0 dark must stay equal to them.
DEFAULTS = {"bg_bottom": 0x0000, "surface": 0x2945, "surface_track": 0x18E3, "text_primary": 0xFFFF, "text_secondary": 0x94B2,
            "on_accent": 0x0000, "ok": 0x0600, "warn": 0xFE60, "danger": 0xF9C0, "base": 0x0862, "chrome": 0x10E5, "pill": 0x0320,
            "error": 0xF800, "faint": 0x6B4D, "splash_bg": 0x0841, "splash_bar": 0x27EC, "fs_red": 0xF249, "fs_track": 0x1905}
LIGHT_ACC_MAX_L = 110      # Light polarity: an accent brighter than this (Rec.709 luma of the 8-bit code values) is scaled down to it
POLS = ("dark", "light")
# contrast rules (WCAG ratio): (fg role, bg roles, minimum). "ramp" = the gradient top and the mid ramp for sample accents.
RULES = [("text_primary", ["surface", "base", "ramp"], 4.5), ("text_secondary", ["surface", "base"], 3.0),
         ("text_secondary", ["ramp"], 2.6)]


# the 19 Analogue colours the player offered as accents before 0.9. A card theme (THEM) is still checked and its text weights still scored against them: the check stays as strict as it was.
PALETTE = [("BLACK", 0x18C3), ("WHITE", 0xF7BE), ("GLOW", 0x2A83), ("TRANS_CLEAR", 0xE73B), ("TRANS_SMOKE", 0x8C51), ("TRANS_RED", 0xD1E6), ("TRANS_ORANGE", 0xE429),
           ("TRANS_GREEN", 0x5D0D), ("TRANS_BLUE", 0x4BD4), ("TRANS_PURPLE", 0x9BF6), ("CLASSIC_YELLOW", 0xFEA0), ("CLASSIC_ORANGE", 0xE429), ("CLASSIC_RED", 0xD1E6),
           ("CLASSIC_PINK", 0xE4B6), ("CLASSIC_BLUE", 0x4BD4), ("CLASSIC_GREEN", 0x5D0D), ("CLASSIC_INDIGO", 0x6AD2), ("CLASSIC_SILVER", 0xBDF7), ("ALUMINUM", 0x8C71)]


def palette():
    return list(PALETTE)


def snap(v):
    if isinstance(v, str) and v.lower().startswith("0x"):
        return int(v, 16)
    s = v.lstrip("#")
    r, g, b = (int(s[i:i + 2], 16) for i in (0, 2, 4))
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def rgb8(c):
    return ((c >> 11) * 255 // 31, ((c >> 5) & 0x3F) * 255 // 63, (c & 0x1F) * 255 // 31)


def lum(c):
    r, g, b = rgb8(c)
    f = lambda x: x / 255 / 12.92 if x / 255 <= 0.04045 else (((x / 255) + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def acc_eff(a, pol):
    """Mirror of th_accent_of() in fw/player.c."""
    if pol != "light":
        return a
    r, g, b = rgb8(a)
    l = (2126 * r + 7152 * g + 722 * b) // 10000
    if l > LIGHT_ACC_MAX_L:
        r, g, b = r * LIGHT_ACC_MAX_L // l, g * LIGHT_ACC_MAX_L // l, b * LIGHT_ACC_MAX_L // l
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def grad_top(accent, luma, pol="dark"):
    """Mirror of ui_grad_set()."""
    r, g, b = rgb8(accent)
    l = (2126 * r + 7152 * g + 722 * b) // 10000 or 1
    r, g, b = ((r * luma + l // 2) // l, (g * luma + l // 2) // l, (b * luma + l // 2) // l)
    r, g, b = ((r + luma + 1) // 2, (g + luma + 1) // 2, (b + luma + 1) // 2)
    r, g, b = min(255, r), min(255, g), min(255, b)
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def ramp(top, bot, n=40):
    return [gtg.mix565(top, bot, i, n) for i in range(n + 1)]


def load():
    themes = []
    for p in sorted((ROOT / "themes").glob("*.json")):
        d = json.loads(p.read_text())
        for pol in POLS:
            if pol not in d:
                raise SystemExit(f"{p.name}: missing polarity {pol}")
            miss = [k for k, _ in ROLES if k not in d[pol]] + (["bg_luma"] if "bg_luma" not in d[pol] else [])
            if miss:
                raise SystemExit(f"{p.name} {pol}: missing {miss}")
        themes.append(d)
    themes.sort(key=lambda t: t["index"])
    if [t["index"] for t in themes] != list(range(len(themes))):
        raise SystemExit("theme indexes must be 0..n-1")
    if len(themes[0]["name"]) > 15:
        raise SystemExit("theme name too long")
    return themes


def gamma_report(themes):
    rtl = [int(m) for m in re.findall(r"4'd\d+\s*:\s*cov_weight\s*=\s*5'd(\d+);", gtg.FB.read_text())]
    rtl_light = [int(m) for m in re.findall(r"4'd\d+\s*:\s*cov_weight_light\s*=\s*5'd(\d+);", gtg.FB.read_text())]
    ident = list(range(15)) + [16]
    accents = [c for _, c in palette()]
    rows = []
    for t in themes:
        for pol in POLS:
            d = t[pol]
            fg = [snap(d["text_primary"]), snap(d["text_secondary"]), snap(d["faint"])] + [acc_eff(a, pol) for a in accents]
            bgs = []
            for a in accents:
                bgs += ramp(grad_top(acc_eff(a, pol), d["bg_luma"]), snap(d["bg_bottom"]))[::5]
            bgs += [snap(d["surface"]), snap(d["base"]), snap(d["chrome"])]
            score = []
            for table in ((rtl_light if pol == 'light' else rtl), ident):
                e = n = 0
                for cov in range(1, 15):
                    a = cov / 15.0
                    for f in fg:
                        for b in bgs:
                            for (fv, fm), (bv, _), lw in zip(gtg.channels(f), gtg.channels(b), gtg.LUMA):
                                want = gtg.ideal(fv, fm, bv, fm, a)
                                got = gtg.hw(fv, bv, table[cov], fm)
                                e += lw * ((got - want) / fm) ** 2
                                n += lw
                score.append((e / n) ** 0.5)
            rows.append((t["name"], pol, score[0], score[1]))
    return rows


SAMPLE_ACCENTS = [c for _, c in palette()]      # every accent the device offers


def check_theme(t, verbose=False):
    """Contrast rules for one theme dict (both polarities); returns a list of problems. Shared with tools/tau_assets.py."""
    bad = []
    for pol in POLS:
        d = t[pol]
        for fgk, bgks, need in RULES:
            worst = 99.0
            for bk in bgks:
                if bk == "ramp":
                    for ac in SAMPLE_ACCENTS:
                        top = grad_top(acc_eff(ac, pol), d["bg_luma"])
                        for c in (top, gtg.mix565(top, snap(d["bg_bottom"]), 20, 40)):
                            worst = min(worst, contrast(snap(d[fgk]), c))
                else:
                    worst = min(worst, contrast(snap(d[fgk]), snap(d[bk])))
            flag = "ok " if worst >= need else "LOW"
            if verbose:
                print(f"  {t['name']:6s} {pol:5s} {fgk:15s} vs {'/'.join(bgks):18s} {worst:5.2f} (need {need}) {flag}")
            if worst < need:
                bad.append(f"{t['name']} {pol}: {fgk} vs {bgks} = {worst:.2f} < {need}")
        for ac in SAMPLE_ACCENTS:      # accent as text/fill against the surface
            e = acc_eff(ac, pol)
            worst = contrast(e, snap(d["surface"]))
            if pol == "light" and worst < 3.0:
                bad.append(f"{t['name']} light: accent 0x{ac:04X} -> 0x{e:04X} vs surface = {worst:.2f} < 3.0")
    return bad


def light_fit(themes):
    """Best 16-entry weight table for the Light polarity (what an RTL polarity bit would select), fitted like gen_text_gamma.py."""
    accents = [c for _, c in palette()]
    fg, bgs = [], []
    for t in themes:
        d = t["light"]
        fg += [snap(d["text_primary"]), snap(d["text_secondary"]), snap(d["faint"])] + [acc_eff(a, "light") for a in accents]
        for a in accents:
            bgs += ramp(grad_top(acc_eff(a, "light"), d["bg_luma"]), snap(d["bg_bottom"]))[::5]
        bgs += [snap(d["surface"]), snap(d["base"]), snap(d["chrome"])]
    saved = (gtg.FG, gtg.backgrounds)
    gtg.FG, gtg.backgrounds = fg, (lambda: bgs)
    try:
        table, report = gtg.fit()
    finally:
        gtg.FG, gtg.backgrounds = saved
    return table, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    themes = load()
    bad = []
    for k, v in DEFAULTS.items():
        if snap(themes[0]["dark"][k]) != v:
            bad.append(f"theme 0 dark {k} = 0x{snap(themes[0]['dark'][k]):04X}, firmware default 0x{v:04X}")
    print("contrast (WCAG ratio, worst over sample accents)")
    for t in themes:
        bad += check_theme(t, verbose=True)
    print("\ntext weights: RMS error of the RTL table for that polarity vs a plain linear blend (lower is better)")
    for name, pol, rtl, ident in gamma_report(themes):
        note = "" if rtl <= ident else "   <-- RTL table serves this worse than linear: needs its own weights"
        print(f"  {name:6s} {pol:5s} rtl {rtl:.4f}  linear {ident:.4f}{note}")
    lt, lrep = light_fit(themes)
    print("\nLight polarity: best fitted weights (what an RTL polarity bit would select): " + ", ".join(map(str, lt)))
    print("  fitted RMS " + ", ".join("%.4f" % r[3] for r in lrep if r[0] not in (0, 15)))
    if bad:
        print("\nFAIL:\n  " + "\n  ".join(bad), file=sys.stderr)
        sys.exit(1 if a.check else 0)
    print("\ntheme files OK")


if __name__ == "__main__":
    main()
