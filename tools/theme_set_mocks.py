#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The proposed 0.9 theme set (goal 9.8): the data, the colour rules (contrast, accent spacing, meter safety) and the mock sheets.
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
# name, editions, dark(bg,text,accents[,chrome,onchrome,zones]), light(...)
T = [
 ("TAU", "Black / White", ("#000000","#FFFFFF","mono:#FFFFFF red:#FF4D4D orange:#FF8A1F yellow:#FFD600 lime:#B5F03C green:#2FBF71 teal:#22D3C5 blue:#4DA3FF indigo:#8F8BFF grape:#C07CFF pink:#FF8FC0"),
                           ("#FAFAFA","#000000","mono:#000000 red:#C4001A orange:#B44A00 yellow:#806600 lime:#3A5000 green:#008530 teal:#00707A blue:#0057C2 indigo:#3A2BB0 grape:#7A1FA2 pink:#B5176B")),
 ("GREY", "Smoke / Natural aluminium (low contrast)", ("#24262A","#C4C6C9","stone:#C4C6C9 sage:#8FC09A slate:#8FAEE0 sand:#D6A878"),
                           ("#C9CACC","#2E3033","graphite:#2E3033 sage:#1F5C34 slate:#23458A sand:#73401C")),
 ("RED", "Trans Red, Classic Red", ("#1A0405","#FFECEC","red:#FF4A4A coral:#FF8A70 rose:#FFC2C2 amber:#FFB52E"), ("#FFE1DD","#2A0404","red:#B50912 brick:#8A3A14 wine:#6E0F4A ink:#2A0404")),
 ("ORANGE", "Trans Orange, Spice Orange", ("#1B0C02","#FFF0E2","spice:#FF8A2A peach:#FFC08A flame:#FF5A1F"), ("#FFD9B0","#2B1200","rust:#8F3300 cocoa:#4A2106 ink:#2B1200")),
 ("YELLOW", "Classic Yellow, Dandelion", ("#161200","#FFF8D6","sun:#FFD600 cream:#FFF0A0 amber:#FFA51F"), ("#FFDD33","#171200","ink:#171200 cobalt:#0A3FA8 crimson:#A00020")),
 ("KIWI", "GBC Kiwi", ("#0D1402","#F1FFD6","kiwi:#A8E635 pulp:#E4FF8A seed:#FFB84D"), ("#D3EE7A","#141F00","seed:#141F00 skin:#5A3D12 leaf:#1F5A12")),
 ("GREEN", "Trans Green, Classic Green", ("#03130A","#E4FBEA","green:#3FD07A mint:#C4F5D8 lime:#B8E62E"), ("#CDEBD3","#06210F","pine:#0B5C2B forest:#1F3D12 ink:#06210F")),
 ("TEAL", "GBC Teal", ("#021416","#DDFBFA","teal:#1FD6CF aqua:#8CF2EE coral:#FF8F7A"), ("#BFEAE8","#032426","deep:#00615F ocean:#0B4F7A ink:#032426")),
 ("BLUE", "Trans Blue, Classic Blue", ("#030C1C","#E8F2FF","sky:#4DB8FF cobalt:#6F9BFF ice:#C4E6FF sunset:#FFB066"), ("#D5E6FA","#04183A","cobalt:#0A4DB8 navy:#04183A petrol:#05607A brick:#9A3412")),
 ("INDIGO", "Classic Indigo, Indigo aluminium", ("#0C0A24","#ECEBFF","indigo:#8F8BFF periwinkle:#BFC4FF magenta:#FF77D0 gold:#FFD166"), ("#DBD9F5","#141048","indigo:#362C9C ink:#141048 magenta:#8E1272 bronze:#6B4A00")),
 ("GRAPE", "Trans Purple, GBC Grape", ("#14051E","#F6E8FF","grape:#C77DFF lilac:#E3BFFF fuchsia:#FF66E0 lime:#C6F24E"), ("#EBD6F7","#24073A","grape:#6A1B9A aubergine:#2E0A45 berry:#9A1058 leaf:#3C5A00")),
 ("PINK", "Classic Pink", ("#1F0812","#FFE9F2","pink:#FF8FC0 blush:#FFC1DB hot:#FF4F9A mint:#8CF0C8"), ("#FFC9DE","#35041B","raspberry:#A30F55 plum:#5E1450 ink:#35041B pine:#0C5A40")),
 ("BERRY", "GBC Berry", ("#1C0311","#FFE4F0","berry:#F0408A punch:#FF7A9C cream:#FFD9A8"), ("#F3C3D6","#2E0018","berry:#8C0F48 currant:#4E0A3A ink:#2E0018")),
 ("GLOW", "Glow in the Dark", ("#020A04","#D9FFD2","glow:#8CFF66 lemon:#F2FF66 aqua:#63E8FF"), ("#D5E8B8","#132308","lcd:#132308 olive:#4A5200 pine:#0A4A48")),
 ("DMG", "the original four-shade look, crisp", ("#081820","#E0F8D0","lcd:#B4E35A magenta:#F27CB4 blue:#8FB4FF","#346856","#E0F8D0",("#88C070","#E0F8D0","#FF7AAE")),
                           ("#E0F8D0","#081820","lcd:#285C3C magenta:#951A58 blue:#22348A","#88C070","#081820",("#346856","#8A5A00","#951A58"))),
 ("CLASSIC GB", "the 1989 screen as it looked: olive, low contrast", ("#203820","#A8B05A","olive:#A8B05A pale:#C4CC78","#34502A","#C4CC78",("#8A9A48","#A8B05A","#D0D888")),
                           ("#A0A850","#1C3418","ink:#1C3418 moss:#3C5824","#8C9840","#1C3418",("#1C3418","#34501F","#4C6428"))),
 ("CLEAR", "Trans Clear", ("#1B2024","#F3F8F8","frost:#E4F4F4 ice:#9BDCF0 circuit:#7ED957 copper:#F0A050"), ("#E9EDEA","#1C2426","smoke:#3C4648 petrol:#05607A pcb:#1D6B2A copper:#8A4A10")),
 ("SILVER", "Classic Silver, Black and Noir aluminium", ("#14171C","#EEF2F7","chrome:#DDE6F0 cyan:#62E8FF magenta:#FF7AE0 violet:#A98BFF","#C3CBD6","#0C1016",("#62E8FF","#C89BFF","#FF5FC8")),
                           ("#CBD1D9","#0D1117","noir:#0D1117 petrol:#005566 magenta:#900A6C violet:#4B149E","#10141A","#EEF2F7",("#005F73","#5A1FB0","#A0106E"))),
 ("GOLD", "GBC Gold, 24K Gold", ("#0D0900","#FFF0BD","24k:#FFC93C rose:#F5A98C champagne:#F3E3B0","#D9A82E","#140E00",("#C9A24A","#FFC93C","#FF4F63")),
                           ("#E9C460","#1C1300","engraved:#1C1300 ruby:#7A0A1E emerald:#07402C","#171000","#FFD76A",("#3D2C00","#7A3E00","#8E0018"))),
 ("SUPREME", "Supreme glossy red", ("#B0001A","#FFFFFF","white:#FFFFFF lemon:#FFE873","#FFFFFF","#B0001A",("#FFFFFF","#FFE14A","#7FF5FF")),
                           ("#FFFFFF","#111111","red:#C2001D black:#111111","#C2001D","#FFFFFF",("#111111","#8A5A00","#C2001D"))),
]
LOW = {"CLASSIC GB": dict(acc=3.0, dim=3.0, zone=2.4, sep=.06, zsep=.05, clip=.08)}
def floor(t): return {**dict(acc=4.5, dim=4.5, zone=3.0, sep=.075, zsep=.08, clip=.15), **LOW.get(t[0], {})}
def build(t, mode):
    spec = t[2 if mode == "dark" else 3]; L = floor(t)
    bg, tx = q(rgb(spec[0])), q(rgb(spec[1]))
    th = {"bg": bg, "text": fit(tx, bg, 4.5), "surface": q(mix(bg, tx, .13)), "track": q(mix(bg, tx, .2))}
    th["chrome"] = q(rgb(spec[3])) if len(spec) > 3 else q(mix(bg, tx, .09))
    th["onchrome"] = fit(q(rgb(spec[4])) if len(spec) > 3 else tx, th["chrome"], 4.5)
    dt = next(i/100 for i in range(55, 101) if cr(q(mix(bg, tx, i/100)), bg) >= L["dim"])
    th["dim"] = q(mix(bg, tx, dt))
    zones = spec[5] if len(spec) > 5 else ("#2FBF71", "#FFB000", "#FF3B30")
    th["zones"] = [fit(q(rgb(z)), bg, L["zone"]) for z in zones]
    acc = []
    for n, h in P(spec[2]):
        c = fit(q(rgb(h)), bg, L["acc"])
        near = [m for m, o, _ in acc if de(c, o) < L["sep"]]
        if near: NOTES.append(f"{t[0]} {mode}: {n} too close to {near[0]}, dropped"); continue
        # clip/alert colour: the one farthest from this accent among those that show on the background
        cands = [th["zones"][2], fit((255, 214, 0), bg, 3), fit((0, 220, 255), bg, 3), th["text"]]
        clip = cands[0] if de(cands[0], c) >= L["clip"] else max(cands, key=lambda x: de(x, c))
        acc.append((n, c, clip))
    if t[0] == "CLASSIC GB":                 # monochrome: the clip cell is the other end of the screen's shades, never red or cyan
        acc = [(n, c, max([th["text"], *th["zones"], q(mix(bg, c, .35))], key=lambda x: de(x, c))) for n, c, _ in acc]
    th["acc"] = acc
    for n, c, clip in acc:
        if de(c, clip) < L["clip"]: NOTES.append(f"{t[0]} {mode}: {n} has no distinct clip colour")
    z = th["zones"]
    if min(de(z[0], z[1]), de(z[1], z[2]), de(z[0], z[2])) < L["zsep"]: NOTES.append(f"{t[0]} {mode}: meter zones too alike")
    for n in ("text", "dim"):
        if cr(th[n], bg) < (4.5 if n == "text" else L["dim"]): NOTES.append(f"{t[0]} {mode}: {n} contrast")
    return th
def panel(t, mode, th):
    W, Hh = 400, 212
    im = Image.new("RGB", (W, Hh), th["bg"]); d = ImageDraw.Draw(im)
    a, clip = th["acc"][0][1], th["acc"][0][2]; bg = th["bg"]
    d.text((10, 6), "Give Life Back to Music", font=F, fill=th["text"]); d.text((10, 22), "Daft Punk", font=F, fill=th["dim"])
    d.rectangle((342, 8, 389, 25), fill=th["surface"]); d.text((353, 9), "MP3", font=F, fill=th["text"])
    for i, h in enumerate((18,30,44,26,52,38,60,34,48,22,40,56,30,46,20,36)):
        x = 10+i*11; d.rectangle((x, 108-h, x+8, 108), fill=a); d.rectangle((x, 104-h, x+8, 105-h), fill=th["text"])
    for row in range(5):                        # sound map / waterfall: the four steps and a clipped cell
        for col in range(14):
            v = (col*5 + row*3) % 7; step = 0 if v < 2 else 1 if v < 4 else 2 if v < 6 else 3
            c = q(mix(bg, a, (1/7, 3/7, 5/7, 1)[step]))
            if (col, row) in ((6, 1), (11, 3)): c = clip
            d.rectangle((196+col*14, 44+row*13, 196+col*14+11, 44+row*13+10), fill=c)
    for k in range(38):                         # VU zones
        z = th["zones"][0 if k < 24 else 1 if k < 32 else 2]
        d.rectangle((10+k*10, 116, 10+k*10+7, 123), fill=z if k < 35 else th["track"])
    d.text((110, 129), "the line before", font=F, fill=th["dim"]); d.text((110, 143), "the line being sung", font=F, fill=a); d.text((110, 157), "the line after", font=F, fill=th["dim"])
    for i, (n, c, _) in enumerate(th["acc"]):
        x = 10 + i*24; d.rectangle((x, 174, x+16, 184), fill=c, outline=th["dim"])
    d.rectangle((0, 190, W-1, Hh-1), fill=th["chrome"]); d.text((10, 194), "\u25cf\u00b7\u00b7 PLAYLIST   \u00b7\u00b7\u25cf MENU", font=F, fill=th["onchrome"])
    d.text((300, 194), mode.upper(), font=F, fill=th["onchrome"])
    return im
NOTES = []; out = {}
def sheet(items, path):
    s = Image.new("RGB", (8+408*2, 8+len(items)*240), (110,110,110)); d = ImageDraw.Draw(s)
    for r, t in enumerate(items):
        ths = [build(t, m) for m in ("dark", "light")]; out[t[0]] = [len(x["acc"]) for x in ths]
        d.text((10, 10+r*240), f"{t[0]}  -  {t[1]}   (accents: {len(ths[0]['acc'])} dark, {len(ths[1]['acc'])} light)", font=H, fill=(255,255,255))
        for c, m in enumerate(("dark", "light")): s.paste(panel(t, m, ths[c]), (8+c*408, 30+r*240))
    s.save(path)
for t in T:
    assert len(P(t[2][2])) == len(P(t[3][2])), (t[0], len(P(t[2][2])), len(P(t[3][2])))
base = sys.argv[1]
for i, chunk in enumerate((T[:6], T[6:12], T[12:])): sheet(chunk, f"{base}_{i+1}.png")
print(len(T), "themes", out); print("\n".join(NOTES) or "all checks pass")
