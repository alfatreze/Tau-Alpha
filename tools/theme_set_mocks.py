#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The proposed 0.9 theme set (goal 9.8): the data, the colour rules and the mock sheets. Exits 1 when a theme breaks a rule.
Not checked: colour blindness, the Pocket's own font weighting, album art behind text.
Usage: python3 tools/theme_set_mocks.py docs/specs/features/settings-ui/img/theme_set_<date>   (needs Pillow; macOS Menlo stands in for the Pocket font)"""
import sys, json
from PIL import Image, ImageDraw, ImageFont
F = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 13); H = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 16)
def rgb(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def q(c): return (c[0]>>3<<3|c[0]>>5, c[1]>>2<<2|c[1]>>6, c[2]>>3<<3|c[2]>>5)
def lin(v): v/=255; return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
def lum(c): return .2126*lin(c[0])+.7152*lin(c[1])+.0722*lin(c[2])
def cr(a,b): a,b=sorted((lum(a),lum(b)),reverse=True); return (a+.05)/(b+.05)
def lab(c):
    r,g,b=map(lin,c)
    l=(.4122*r+.5363*g+.0514*b)**(1/3); m=(.2119*r+.6807*g+.1074*b)**(1/3); s=(.0883*r+.2817*g+.6300*b)**(1/3)
    return (.2105*l+.7936*m-.0041*s, 1.978*l-2.4286*m+.4506*s, .0259*l+.7828*m-.8087*s)
def de(a,b): return sum((x-y)**2 for x,y in zip(lab(a),lab(b)))**.5
def mix(a,b,t): return tuple(round(a[i]+(b[i]-a[i])*t) for i in range(3))
def fit(c,bg,need):
    end=(255,255,255) if cr((255,255,255),bg)>cr((0,0,0),bg) else (0,0,0)
    for i in range(101):
        x=q(mix(c,end,i/100))
        if cr(x,bg)>=need: return x
    return q(end)
P = lambda s: [a.split(":") for a in s.split()]
# name, editions, dark(bg, text, accents[, chrome, onchrome, VU zones]), light(...). Accents pair by position across the two modes; the first one is the default.
T = [
 ("TAU", "Black / White", ("#000000","#FFFFFF","blue:#4DA3FF red:#FF4D4D orange:#FF8A1F yellow:#FFD600 lime:#B5F03C green:#2FBF71 teal:#22D3C5 indigo:#8F8BFF grape:#C07CFF pink:#FF8FC0 mono:#FFFFFF"),
                           ("#FAFAFA","#000000","blue:#0057C2 red:#C4001A orange:#B44A00 yellow:#806600 lime:#3A5000 green:#008530 teal:#00707A indigo:#3A2BB0 grape:#7A1FA2 pink:#B5176B mono:#000000")),
 ("GREY", "Smoke / Natural aluminium: greys only, low contrast", ("#2B2B2B","#A8A8A8","pearl:#DCDCDC ash:#8A8A8A white:#F8F8F8","#353535","#B8B8B8",("#848484","#ACACAC","#E0E0E0")),
                           ("#C6C6C6","#484848","ink:#141414 graphite:#2E2E2E stone:#5A5A5A","#B9B9B9","#303030",("#5C5C5C","#3C3C3C","#141414"))),
 ("RED", "Trans Red, Classic Red", ("#1A0405","#FFECEC","red:#FF4A4A amber:#FFB52E teal:#3FD8D0 rose:#FF9ABA"), ("#FFE1DD","#2A0404","red:#B50912 amber:#804800 teal:#00606A rose:#A0105C")),
 ("ORANGE", "Trans Orange, Spice Orange", ("#1B0C02","#FFF0E2","spice:#FF8A2A sky:#5FC8FF rose:#FF6F9F"), ("#FFD9B0","#2B1200","rust:#8F3300 cobalt:#1A46A8 plum:#7A1458")),
 ("YELLOW", "Classic Yellow, Dandelion", ("#161200","#FFF8D6","sun:#FFD600 cobalt:#6FA0FF crimson:#FF5A70"), ("#FFDD33","#171200","ink:#100C00 cobalt:#0A3FA8 crimson:#A00020")),
 ("KIWI", "GBC Kiwi", ("#0D1402","#F1FFD6","kiwi:#A8E635 skin:#E0A060 leaf:#3FD080"), ("#D3EE7A","#141F00","kiwi:#3F6A00 skin:#7A3E00 leaf:#005C70")),
 ("GREEN", "Trans Green, Classic Green", ("#03130A","#E4FBEA","green:#3FD07A teal:#2FD0D0 lime:#C8E62E"), ("#CDEBD3","#06210F","green:#0B6C30 teal:#006A70 olive:#5C5200")),
 ("TEAL", "GBC Teal", ("#021416","#DDFBFA","teal:#1FD6CF ocean:#5AA8FF coral:#FF8F7A"), ("#BFEAE8","#032426","teal:#00615F ocean:#0B4F9A coral:#A8321E")),
 ("BLUE", "Trans Blue, Classic Blue", ("#030C1C","#E8F2FF","sky:#4DB8FF aqua:#40E0D0 violet:#B58CFF sunset:#FFB066"), ("#D5E6FA","#04183A","cobalt:#0A4DB8 aqua:#046A60 violet:#6A2FB0 sunset:#9A3412")),
 ("INDIGO", "Classic Indigo, Indigo aluminium", ("#0C0A24","#ECEBFF","indigo:#8F8BFF magenta:#FF77D0 gold:#FFD166 mint:#5CE0B0"), ("#DBD9F5","#141048","indigo:#362C9C magenta:#8E1272 gold:#6B4A00 mint:#0B5C48")),
 ("GRAPE", "Trans Purple, GBC Grape", ("#14051E","#F6E8FF","grape:#C77DFF fuchsia:#FF66E0 lime:#C6F24E sky:#6FC8FF"), ("#EBD6F7","#24073A","grape:#6A1B9A fuchsia:#9A1058 lime:#3C5A00 sky:#1440A0")),
 ("PINK", "Classic Pink", ("#1F0812","#FFE9F2","pink:#FF8FC0 lilac:#B9A0FF mint:#8CF0C8 lemon:#FFE070"), ("#FFC9DE","#35041B","raspberry:#A30F55 violet:#4B1FA0 pine:#0C5A40 bronze:#704800")),
 ("BERRY", "GBC Berry", ("#2A0016","#FFE4F0","berry:#FF4C92 amber:#FFB84D leaf:#7ED957"), ("#DDB0D0","#2E0018","berry:#86083F amber:#6E3A00 leaf:#1F5212","#D09CC0","#2E0018",("#2E8A50","#6A4400","#480006"))),
 ("GLOW", "Glow in the Dark", ("#011210","#D4FFEA","glow:#6CFFC0 lemon:#F2FF66 aqua:#63D8FF"), ("#86F5C4","#03241A","pine:#00503A olive:#5A4600 petrol:#054478")),
 ("DMG", "the original four-shade look, crisp", ("#081820","#E0F8D0","lcd:#B4E35A magenta:#F27CB4 blue:#8FB4FF","#346856","#E0F8D0",("#3F9A62","#C8F0A0","#FF6FA6")),
                           ("#E0F8D0","#081820","lcd:#285C3C magenta:#951A58 blue:#22348A","#88C070","#081820",("#4C8468","#8A5A00","#70103C"))),
 ("CLASSIC GB", "the 1989 screen as it looked: olive, low contrast", ("#203820","#A8B05A","olive:#A8B05A pale:#C4CC78","#34502A","#C4CC78",("#74863C","#A8B05A","#D0D888")),
                           ("#A0A850","#1C3418","ink:#1C3418 moss:#3C5824","#8C9840","#1C3418",("#50682C","#34501F","#14280F"))),
 ("CLEAR", "Trans Clear: frosted shell over a green circuit board", ("#0C4024","#F2FFF6","copper:#FFAE60 gold:#FFE066 silk:#8FE8FF solder:#B8F5A0","#072A18","#F2FFF6",("#5FC888","#FFE066","#FF9080")),
                           ("#F4FCFF","#10242C","pcb:#0E6B36 copper:#98480C gold:#6E5200 ic:#1C3A8C","#0C4024","#E8FFF0",("#2E9A58","#8A5A00","#8C0010"))),
 ("SILVER", "Classic Silver, Black and Noir aluminium", ("#14171C","#EEF2F7","cyan:#62E8FF magenta:#FF7AE0 violet:#A98BFF lime:#B8FF6A","#C3CBD6","#0C1016",("#2AA6C8","#C89BFF","#FF5FC8")),
                           ("#CBD1D9","#0D1117","petrol:#005566 magenta:#900A6C violet:#4B149E lime:#2F5A00","#10141A","#EEF2F7",("#007A90","#5A1FB0","#480030"))),
 ("GOLD", "GBC Gold, 24K Gold", ("#2A1400","#FFF0BD","24k:#FFC93C ruby:#FF6A7A emerald:#4FE0A0 sapphire:#7FA8FF","#D9A82E","#140E00",("#9C7A2A","#FFC93C","#FF4F63")),
                           ("#E9C460","#1C1300","24k:#573A00 ruby:#7A0A1E emerald:#07402C sapphire:#0C2470","#171000","#FFD76A",("#6B5000","#6A2A00","#4A0010"))),
 ("SUPREME", "Supreme glossy red", ("#B0001A","#FFFFFF","lemon:#FFE873 ice:#66D4FF","#FFFFFF","#B0001A",("#F08C9C","#FFF0A0","#1A0004")),
                           ("#FFFFFF","#111111","red:#C2001D gold:#7A5A00","#C2001D","#FFFFFF",("#8A8A8A","#8A5A00","#A00018"))),
]
MONO_OK = {("TAU", "mono"), ("YELLOW", "ink"), ("CLASSIC GB", None)}
MONOCHROME = {"GREY", "CLASSIC GB"}           # one hue only: the clip cell is another shade, never red or cyan      # accents that may equal the text colour
LOW = {"GREY": dict(acc=3.6, dim=2.6, sep=.05, txt=.05, zstep=1.2, clip=.08, surf=2.8), "SUPREME": dict(dim=3.8),
       "CLASSIC GB": dict(acc=3.0, dim=2.6, zone=2.4, sep=.06, zstep=1.2, clip=.08, surf=2.6)}
def floor(t): return {**dict(acc=4.5, dim=4.5, zone=3.0, sep=.075, zstep=1.25, clip=.15, txt=.12, surf=3.0), **LOW.get(t[0], {})}
def build(t, mode):
    spec = t[2 if mode == "dark" else 3]; L = floor(t)
    bad = lambda m: NOTES.append(f"{t[0]} {mode}: {m}")
    bg, tx = q(rgb(spec[0])), q(rgb(spec[1]))
    th = {"bg": bg, "text": fit(tx, bg, 4.5), "surface": q(mix(bg, tx, .10)), "track": q(mix(bg, tx, .2))}
    th["chrome"] = q(rgb(spec[3])) if len(spec) > 3 else q(mix(bg, tx, .08))
    th["onchrome"] = fit(q(rgb(spec[4])) if len(spec) > 3 else tx, th["chrome"], 4.5)
    th["onchromedim"] = fit(q(mix(th["chrome"], th["onchrome"], .5)), th["chrome"], 3.0)
    dt = next(i/100 for i in range(35, 101) if cr(q(mix(bg, tx, i/100)), bg) >= L["dim"])
    th["dim"] = q(mix(bg, tx, dt))
    zones = spec[5] if len(spec) > 5 else (("#2FBF71", "#FFD030", "#FF3B30") if mode == "dark" else ("#2E9A58", "#8A5A00", "#8C0010"))
    th["zones"] = [fit(q(rgb(z)), bg, L["zone"]) for z in zones]
    acc = []
    for n, h in P(spec[2]):
        c = fit(q(rgb(h)), bg, L["acc"])
        for m in acc:
            if de(c, m["c"]) < L["sep"]: bad(f"accents {m['n']} and {n} too close ({de(c, m['c']):.3f})")
        if (t[0], n) not in MONO_OK and (t[0], None) not in MONO_OK and de(c, th["text"]) < L["txt"]: bad(f"accent {n} is practically the text colour ({de(c, th['text']):.3f})")
        if cr(c, th["surface"]) < L["surf"]: bad(f"accent {n} on the surface colour {cr(c, th['surface']):.1f}:1")
        on = max([(0,0,0), (255,255,255), bg, th["text"]], key=lambda x: cr(q(x), c))
        cands = [th["zones"][2], fit((255, 214, 0), bg, 3), fit((0, 220, 255), bg, 3), th["text"], *th["zones"]]
        clip = cands[0] if de(cands[0], c) >= L["clip"] else max(cands, key=lambda x: de(x, c))
        if t[0] in MONOCHROME: clip = max([th["text"], *th["zones"], q(mix(bg, c, .35))], key=lambda x: de(x, c))
        if de(c, clip) < L["clip"]: bad(f"accent {n} has no distinct clip colour")
        a = {"n": n, "c": c, "on": q(on), "clip": clip, "chrome": fit(c, th["chrome"], 3.0)}
        # where the accent on the footer would turn to mud or pass for "off", the active icon takes the footer's full text colour
        if t[0] == "SUPREME" or de(a["chrome"], th["onchromedim"]) < .12: a["chrome"] = th["onchrome"]
        if de(a["chrome"], th["onchromedim"]) < .10: bad(f"accent {n}: an active footer icon looks like an inactive one ({de(a['chrome'], th['onchromedim']):.3f})")
        if cr(a["on"], c) < L["acc"]: bad(f"no readable text on accent {n}")
        acc.append(a)
    th["acc"] = acc
    z = th["zones"]
    for i, j in ((0, 1), (1, 2)):
        if cr(z[i], z[j]) < L["zstep"]: bad(f"VU zones {i} and {j} share a lightness ({cr(z[i], z[j]):.2f})")
    if cr(th["text"], bg) < 4.5: bad("text contrast")
    if cr(th["text"], th["dim"]) < 1.6: bad(f"sung line (text) against dim lines only {cr(th['text'], th['dim']):.2f}:1")
    if t[0] == "GREY" and cr(th["text"], bg) > 6.6: bad(f"not low contrast ({cr(th['text'], bg):.1f}:1)")
    return th
def inferno(v):
    st = ((0,0,4),(40,11,84),(101,21,110),(159,42,99),(212,72,66),(245,125,21),(250,193,39),(252,255,164))
    p = v*(len(st)-1); i = min(int(p), len(st)-2); return q(mix(st[i], st[i+1], p-i))
def panel(t, mode, th):
    W, Hh = 400, 236
    im = Image.new("RGB", (W, Hh), th["bg"]); d = ImageDraw.Draw(im)
    x = th["acc"][0]; a, clip, bg = x["c"], x["clip"], th["bg"]
    d.text((10, 6), "Give Life Back to Music", font=F, fill=th["text"]); d.text((10, 22), "Daft Punk", font=F, fill=a); d.text((10, 38), "Random Access Memories", font=F, fill=th["dim"])
    d.rectangle((342, 8, 389, 25), fill=th["surface"]); d.text((353, 9), "MP3", font=F, fill=th["text"])
    d.rectangle((234, 30, 389, 45), fill=a); d.text((242, 31), "SELECTED ROW", font=F, fill=x["on"])
    for i, h in enumerate((14,24,36,20,42,30,48,28,38,18,32,46,24,36,16,28)):
        px = 10+i*11; d.rectangle((px, 108-h, px+8, 108), fill=a); d.rectangle((px, 104-h, px+8, 105-h), fill=th["text"])
    for row in range(4):
        for col in range(14):
            v = (col*5 + row*3) % 7; step = 0 if v < 2 else 1 if v < 4 else 2 if v < 6 else 3
            c = q(mix(bg, a, (1/7, 3/7, 5/7, 1)[step]))
            if (col, row) in ((6, 1), (11, 3)): c = clip
            d.rectangle((196+col*14, 58+row*13, 196+col*14+11, 58+row*13+10), fill=c)
    for k in range(38):
        z = th["zones"][0 if k < 24 else 1 if k < 32 else 2]
        d.rectangle((10+k*10, 114, 10+k*10+7, 121), fill=z if k < 35 else th["track"])
    dark = lum(bg) < .03                                    # a fixed colour map needs its own dark window anywhere else
    d.rectangle((10, 126, 389, 137), fill=bg if dark else (0,0,0))
    for k in range(94): d.rectangle((13+k*4, 128, 13+k*4+2, 135), fill=inferno(k/93))
    d.text((110, 142), "the line before", font=F, fill=th["dim"]); d.text((110, 156), "the line being sung", font=F, fill=th["text"]); d.text((110, 170), "the line after", font=F, fill=th["dim"])
    d.polygon([(96, 159), (103, 163), (96, 167)], fill=a)
    for i, m in enumerate(th["acc"]):
        px = 10 + i*24; d.rectangle((px, 188, px+16, 196), fill=m["c"], outline=th["dim"])
    d.rectangle((0, 202, W-1, Hh-1), fill=th["chrome"])
    d.rectangle((10, 207, 389, 209), fill=th["onchromedim"]); d.rectangle((10, 207, 150, 209), fill=x["chrome"])
    d.text((10, 216), "\u25cf\u00b7\u00b7 PLAYLIST", font=F, fill=th["onchrome"]); d.text((118, 216), "\u00b7\u00b7\u25cf MENU", font=F, fill=th["onchrome"])
    d.text((222, 216), "RPT", font=F, fill=x["chrome"]); d.text((258, 216), "SHF", font=F, fill=th["onchromedim"]); d.text((294, 216), "VOL \u2582\u2584\u2586", font=F, fill=th["onchrome"])
    d.text((358, 216), mode.upper()[:4], font=F, fill=th["onchromedim"])
    return im
NOTES = []
def sheet(items, path, built):
    s = Image.new("RGB", (8+408*2, 8+len(items)*264), (110,110,110)); d = ImageDraw.Draw(s)
    for r, t in enumerate(items):
        d.text((10, 10+r*264), f"{t[0]}  -  {t[1]}   ({len(built[t[0]][0]['acc'])} accents)", font=H, fill=(255,255,255))
        for c, m in enumerate(("dark", "light")): s.paste(panel(t, m, built[t[0]][c]), (8+c*408, 30+r*264))
    s.save(path)
for t in T: assert len(P(t[2][2])) == len(P(t[3][2])), t[0]
built = {t[0]: [build(t, m) for m in ("dark", "light")] for t in T}
for i, t in enumerate(T):                                   # two themes must not look alike in either mode
    for u in T[i+1:]:
        for c, m in enumerate(("dark", "light")):
            x, y = built[t[0]][c], built[u[0]][c]
            if de(x["bg"], y["bg"]) < .055 and de(x["acc"][0]["c"], y["acc"][0]["c"]) < .08: NOTES.append(f"{t[0]} and {u[0]} {m}: themes too alike")
if len(sys.argv) > 1:
    for i, chunk in enumerate((T[:7], T[7:14], T[14:])): sheet(chunk, f"{sys.argv[1]}_{i+1}.png", built)
print(len(T), "themes,", sum(len(v[0]["acc"]) for v in built.values()), "accent pairs")
print("\n".join(NOTES) or "all checks pass")
sys.exit(1 if NOTES else 0)
