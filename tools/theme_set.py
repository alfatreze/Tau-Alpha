#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The built-in themes: themes/set/builtin.json -> fw2/cores/theme_seeds.h, and the rules every theme must keep.
The derived colours come from the firmware's own code (fw2/cores/theme_gen_core.h, compiled here), so what is checked and drawn is what the player draws.

    python3 tools/theme_set.py            # regenerate fw2/cores/theme_seeds.h
    python3 tools/theme_set.py --check    # exit 1 if it is stale or a rule is broken
"""
import json, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "themes" / "set" / "builtin.json"
OUT = ROOT / "fw2" / "cores" / "theme_seeds.h"
FLAGS = {"mono": 1, "foot_text": 2, "art": 8, "art4": 16}
FIELDS = "bg surface track text dim faint accent on_accent chrome on_chrome on_chrome_dim chrome_active ok warn danger clip error pill base".split()
MODES = ("dark", "light")
ACC_MAX, NAME = 11, 12
SAME_AS_TEXT_OK = {("TAU", "mono"), ("YELLOW", "ink")}


def snap(s):
    r, g, b = (int(s[i:i + 2], 16) for i in (1, 3, 5))
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def rgb(c):
    return ((c >> 11) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31)


def lum(c):
    f = lambda v: v / 255 / 12.92 if v / 255 <= .04045 else ((v / 255 + .055) / 1.055) ** 2.4
    r, g, b = rgb(c)
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def cr(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def dist(a, b):
    p, q = rgb(a), rgb(b)
    return 2 * (p[0] - q[0]) ** 2 + 4 * (p[1] - q[1]) ** 2 + 3 * (p[2] - q[2]) ** 2


def load(path=SRC):
    themes = json.loads(Path(path).read_text())
    for t in themes:
        assert len(t["name"]) < NAME, t["name"]
        n = len(t["dark"]["accents"])
        assert 1 <= n <= ACC_MAX and len(t["light"]["accents"]) == n, f"{t['name']}: the two modes pair their accents one to one (1..{ACC_MAX})"
    return themes


def record(t):
    n = len(t["dark"]["accents"])
    b = t["name"].encode().ljust(NAME, b"\0") + bytes([sum(FLAGS[f] for f in t["flags"]), n, t["floors"]["acc"], t["floors"]["dim"], t["floors"]["zone"], 0])
    for mode in MODES:
        m = t[mode]
        acc = [snap(h) for _, h in m["accents"]] + [0] * (ACC_MAX - n)
        b += struct.pack("<%dH" % (7 + ACC_MAX), snap(m["bg"]), snap(m["text"]), snap(m["chrome"]), snap(m["onchrome"]), *[snap(z) for z in m["zones"]], *acc)
    return b


def derive(themes):
    """[theme][mode][accent] -> {field: rgb565}, from the firmware's code."""
    with tempfile.TemporaryDirectory() as td:
        exe = Path(td) / "tg"
        subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_themegen_harness.c")], check=True)
        out = subprocess.run([str(exe)], input=b"".join(map(record, themes)), capture_output=True, check=True).stdout.decode()
    d = [[[], []] for _ in themes]
    for line in out.splitlines():
        k, m, _, *v = map(int, line.split())
        d[k][m].append(dict(zip(FIELDS, v)))
    return d


def check(themes, d):
    bad = []
    for t, modes in zip(themes, d):
        mono, low = "mono" in t["flags"], t["floors"]["acc"] < 45
        for mi, mode in enumerate(MODES):
            names = [n for n, _ in t[mode]["accents"]]
            say = lambda s: bad.append(f"{t['name']} {mode}: {s}")
            o = modes[mi][0]
            if cr(o["text"], o["bg"]) < 4.45: say("text contrast")
            if cr(o["text"], o["dim"]) < 1.45: say(f"the sung line barely differs from the dim lines ({cr(o['text'], o['dim']):.2f})")
            if t["name"] == "GREY" and cr(o["text"], o["bg"]) > 6.8: say("not low contrast")
            if not mono and (cr(o["ok"], o["warn"]) < 1.2 or cr(o["warn"], o["danger"]) < 1.2): say("two meter zones share a lightness")
            for ai, x in enumerate(modes[mi]):
                n = names[ai]
                for bj in range(ai):
                    if dist(x["accent"], modes[mi][bj]["accent"]) < (1500 if low else 2500): say(f"accents {names[bj]} and {n} look alike")
                if not mono and (t["name"], n) not in SAME_AS_TEXT_OK and dist(x["accent"], x["text"]) < 6000: say(f"accent {n} is practically the text colour")
                if cr(x["on_accent"], x["accent"]) < (2.9 if low else 4.4): say(f"no readable text on accent {n}")
                if cr(x["accent"], x["surface"]) < (2.5 if low else 3.0): say(f"accent {n} on the surface colour {cr(x['accent'], x['surface']):.1f}:1")
                if dist(x["chrome_active"], x["on_chrome_dim"]) < 4000: say(f"accent {n}: a lit footer icon looks unlit")
                if dist(x["clip"], x["accent"]) < (2500 if mono else 6000): say(f"accent {n}: the clip cell does not show")
    for i, t in enumerate(themes):
        for j in range(i + 1, len(themes)):
            for mi, mode in enumerate(MODES):
                a, b = d[i][mi][0], d[j][mi][0]
                if dist(a["bg"], b["bg"]) < 900 and dist(a["accent"], b["accent"]) < 2500: bad.append(f"{t['name']} and {themes[j]['name']} {mode}: themes look alike")
    return bad


def emit(themes):
    out = ["// SPDX-License-Identifier: Apache-2.0", "// Copyright 2026 alfatreze", "/* GENERATED by tools/theme_set.py from themes/set/builtin.json. Do not edit. */",
           "#ifndef P2_THEME_SEEDS_H", "#define P2_THEME_SEEDS_H", '#include "theme_gen_core.h"', "", f"#define TH_BUILTIN_N {len(themes)}u", "",
           "static const tg_theme_t th_builtin[TH_BUILTIN_N] = {"]
    for t in themes:
        n = len(t["dark"]["accents"])
        out.append('  { "%s", %du, %du, %du, %du, %du, 0u, {' % (t["name"], sum(FLAGS[f] for f in t["flags"]), n, t["floors"]["acc"], t["floors"]["dim"], t["floors"]["zone"]))
        for mode in MODES:
            m = t[mode]
            head = ", ".join("0x%04Xu" % snap(m[k]) for k in ("bg", "text", "chrome", "onchrome"))
            out.append("    { %s, { %s },\n      { %s } }," % (head, ", ".join("0x%04Xu" % snap(z) for z in m["zones"]), ", ".join("0x%04Xu" % snap(h) for _, h in m["accents"])))
        out.append("  } },")
    out += ["};", "/* the accents' names, in order, separated by NULs and ended by an empty one */", "static const char *const th_builtin_acc[TH_BUILTIN_N] = {"]
    for t in themes:
        out.append('  "%s",' % "".join(n.upper() + "\\0" for n, _ in t["dark"]["accents"]))
    out += ["};", "", "#endif", ""]
    return "\n".join(out)


def main():
    themes = load()
    d = derive(themes)
    bad = check(themes, d)
    text = emit(themes)
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text: bad.append("fw2/cores/theme_seeds.h is stale (run tools/theme_set.py)")
    else:
        OUT.write_text(text)
    for b in bad: print(b)
    print(f"{len(themes)} themes, {sum(len(m[0]) for m in d)} accent pairs: {'FAIL' if bad else 'OK'}")
    sys.exit(1 if bad and "--check" in sys.argv else 0)


if __name__ == "__main__":
    main()
