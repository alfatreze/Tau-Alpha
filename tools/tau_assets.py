#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tau-assets.bin: the one optional data file a Tau core reads for user-supplied assets (docs/specs/reference/THEME_FILE_FORMAT.md, decision D-M01).
Today it carries the THEM section (extra themes); METR (meter config) and ICON/FONT sections are planned. Read by fw/assets.inc
through data slot 8. Any problem with the file means the built-in themes only; the firmware never trusts it beyond CRCs and clamps.

    python3 tools/tau_assets.py pack THEME.json [THEME.json ...] -o tau-assets.bin      # validate + write
    python3 tools/tau_assets.py dump tau-assets.bin                                     # verify + print (JSON)
    python3 tools/tau_assets.py install tau-assets.bin --core alfatreze.TAU_0_5_0_A_31 [--card /Volumes/Pock]

Theme JSON is the same shape as themes/*.json (name, dark{...}, light{...}); extra themes are appended after the built-in ones.
"""
import os
import argparse, json, re, shutil, struct, sys, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_themes as gt  # noqa: E402

FILE_MAX_THEMES = 4          # fw2/ui/theme.h TH_FILE_MAX
FILE_MAX_BYTES = 0x10000     # fw2/cores/assets_core.h AS_MAX_FILE (B-628: was 1024); up to 4096 bytes is read into the tag buffer as before, larger files go through the PSRAM staging area
NAME_LEN = 16
ASSETS_MAGIC, THEM_MAGIC = b"TAUA", b"TTHM"
VERSION = 1


def role_indices():
    """Enum index of every role key, read from fw2/ui/theme.h so the file layout can never drift from the firmware."""
    txt = (ROOT / "fw2" / "ui" / "theme.h").read_text()
    body = txt[txt.index("enum {"):txt.index("TR_COUNT")]
    names = re.findall(r"\bTR_[A-Z0-9_]+\b", re.sub(r"/\*.*?\*/", "", body, flags=re.S))
    idx = {n: i for i, n in enumerate(names)}
    count = idx["TR_ON_CHROME"]        # a file carries the roles up to here; the player derives the newer ones
    return {k: idx[c] for k, c in gt.ROLES}, count


def crc(b):
    return zlib.crc32(b) & 0xFFFFFFFF


def pack_themes(themes):
    if not 1 <= len(themes) <= FILE_MAX_THEMES:
        raise ValueError(f"1..{FILE_MAX_THEMES} themes per file")
    ridx, rcount = role_indices()
    body = b""
    names = set()
    for t in themes:
        name = t["name"]
        if not re.fullmatch(r"[A-Z0-9 _-]{1,15}", name):
            raise ValueError(f"theme name {name!r}: 1..15 characters of A-Z 0-9 space _ - (the firmware font is uppercase)")
        if name in names or any(name == b["name"] for b in _builtin()):
            raise ValueError(f"theme name {name!r} is already used")
        names.add(name)
        for pol in gt.POLS:
            missing = [k for k, _ in gt.ROLES if k not in t.get(pol, {})] + (["bg_luma"] if "bg_luma" not in t.get(pol, {}) else [])
            if missing:
                raise ValueError(f"{name} {pol}: missing {missing}")
            if not 20 <= int(t[pol]["bg_luma"]) <= 235:
                raise ValueError(f"{name} {pol}: bg_luma must be 20..235")
        bad = gt.check_theme(t) + check_09(t)
        if bad:
            raise ValueError("contrast rules failed:\n  " + "\n  ".join(bad))
        ent = name.encode().ljust(NAME_LEN, b"\0") + bytes([t["dark"]["bg_luma"], t["light"]["bg_luma"], 0, 0])
        for pol in gt.POLS:
            roles = [0] * rcount
            for k, _ in gt.ROLES:
                roles[ridx[k]] = gt.snap(t[pol][k])
            ent += struct.pack("<%dH" % rcount, *roles)
        body += ent
    head = THEM_MAGIC + struct.pack("<HBB", VERSION, rcount, len(themes))
    return head + struct.pack("<I", crc(body)) + body


def _builtin():
    """the built-in themes whose names a card theme must not take: those of the players up to 0.8 (themes/*.json) and of 0.9 (themes/set/builtin.json)"""
    return gt.load() + json.loads((ROOT / "themes/set/builtin.json").read_text())


def card_accent(d):
    """the accent TAU 0.9 gives a card theme, to within a step or two of 1/64 (the player counts in whole numbers; fw2/ui/theme.c apply, tg_fit in fw2/cores/theme_gen_core.h): splash_bar, moved towards white or black until it has a contrast of 4.5 on bg_bottom"""
    c, bg = gt.snap(d["splash_bar"]), gt.snap(d["bg_bottom"])
    end = 0xFFFF if gt.contrast(0xFFFF, bg) > gt.contrast(0, bg) else 0
    ch = lambda v: (v >> 11, (v >> 5) & 63, v & 31)
    for i in range(65):
        r, g, b = ((x * (64 - i) + y * i + 32) // 64 for x, y in zip(ch(c), ch(end)))
        if gt.contrast(r << 11 | g << 5 | b, bg) >= 4.5: return r << 11 | g << 5 | b
    return end


def check_09(t):
    """what TAU 0.9 shows of a card theme (THEME_FILE_FORMAT.md): the flat background, the footer on surface, one accent. The rules for older players are gen_themes.check_theme."""
    bad = []
    for pol in gt.POLS:
        d = t[pol]
        acc = card_accent(d)
        for what, fg, bg, need in (("text_primary on bg_bottom", d["text_primary"], d["bg_bottom"], 4.5), ("text_secondary on bg_bottom", d["text_secondary"], d["bg_bottom"], 2.6)):
            r = gt.contrast(gt.snap(fg), gt.snap(bg))
            if r < need: bad.append(f"{t['name']} {pol}: {what} = {r:.2f} < {need}")
        for what, other, need in (("on_accent on the accent", d["on_accent"], 4.5), ("the accent on surface", d["surface"], 3.0)):
            r = gt.contrast(gt.snap(other), acc)
            if r < need: bad.append(f"{t['name']} {pol}: {what} (from splash_bar, 0x{acc:04X}) = {r:.2f} < {need}")
    return bad


def pack_container(sections):
    """sections: [(tag bytes, data bytes)]"""
    n = len(sections)
    off = 12 + 16 * n
    table, blobs = b"", b""
    for tag, data in sections:
        table += tag + struct.pack("<III", off + len(blobs), len(data), crc(data))
        blobs += data
    return ASSETS_MAGIC + struct.pack("<HHI", VERSION, n, crc(table)) + table + blobs


def parse(blob):
    """Independent reference reader (the firmware's fw2/cores/assets_core.h must agree with it). Returns dict or raises ValueError."""
    if len(blob) < 12 or blob[:4] != ASSETS_MAGIC:
        raise ValueError("bad container magic")
    ver, n, tcrc = struct.unpack("<HHI", blob[4:12])
    if ver != VERSION:
        raise ValueError(f"unsupported container version {ver}")
    if n > 8 or len(blob) < 12 + 16 * n:
        raise ValueError("bad section table")
    table = blob[12:12 + 16 * n]
    if crc(table) != tcrc:
        raise ValueError("section table CRC mismatch")
    out = {"sections": {}}
    for i in range(n):
        tag, off, ln, c = struct.unpack("<4sIII", table[i * 16:i * 16 + 16])
        if off + ln > len(blob):
            raise ValueError(f"section {tag!r} runs past the end")
        data = blob[off:off + ln]
        if crc(data) != c:
            raise ValueError(f"section {tag!r} CRC mismatch")
        out["sections"][tag.decode("latin1")] = data
    if "THEM" in out["sections"]:
        out["themes"] = parse_themes(out["sections"]["THEM"])
    if "METR" in out["sections"]:
        out["meters"] = parse_meters(out["sections"]["METR"])
    if "PRST" in out["sections"]:                      # B-626: Halcyon presets (tools/halcyon_assets.py, docs/specs/reference/HALCYON_DATA_FORMAT.md)
        import halcyon_assets
        out["presets"] = halcyon_assets.parse_presets(out["sections"]["PRST"])
    if "MPKB" in out["sections"]:                      # meter packs (docs/specs/features/meters/METER_PACKS_PLAYER2.md): the bundle of tools/player2/pack_bundle.py
        out["packs"] = parse_packs(out["sections"]["MPKB"])
    return out


def parse_packs(d):
    """MPKB: 'TPKB' | version u16 (1) | count u16 | the packs back to back, each a 48-byte 'TMPK' header and its image (fw2/cores/meter_pack_core.h). Returns [{meter, abi, size, entry}]."""
    if len(d) < 8 or d[:4] != b"TPKB":
        raise ValueError("bad MPKB magic")
    ver, count = struct.unpack("<HH", d[4:8])
    if ver != 1:
        raise ValueError(f"unsupported MPKB version {ver}")
    out, off = [], 8
    for _ in range(count):
        if off + 48 > len(d) or d[off:off + 4] != b"TMPK":
            raise ValueError("MPKB: a pack header is missing or malformed")
        abi, meter, size, org, entry, c = struct.unpack("<HHIIII", d[off + 4:off + 24])
        if size == 0 or off + 48 + size > len(d):
            raise ValueError("MPKB: a pack runs past the end")
        if crc(d[off + 48:off + 48 + size]) != c:
            raise ValueError("MPKB: a pack's CRC does not match its image")
        out.append({"meter": meter, "abi": abi, "size": size, "entry": entry})
        off += 48 + size
    if off != len(d):
        raise ValueError("MPKB: bytes after the last pack")
    return out


def parse_themes(d):
    if len(d) < 12 or d[:4] != THEM_MAGIC:
        raise ValueError("bad THEM magic")
    ver, rc, tc = struct.unpack("<HBB", d[4:8])
    if ver != VERSION or not 1 <= tc:
        raise ValueError("bad THEM header")
    if crc(d[12:]) != struct.unpack("<I", d[8:12])[0]:
        raise ValueError("THEM CRC mismatch")
    per = NAME_LEN + 4 + 4 * rc
    if len(d) != 12 + per * tc:
        raise ValueError("THEM size mismatch")
    themes = []
    for i in range(tc):
        e = d[12 + i * per:12 + (i + 1) * per]
        name = e[:NAME_LEN].split(b"\0")[0].decode("latin1")
        luma = [e[16], e[17]]
        dark = list(struct.unpack("<%dH" % rc, e[20:20 + 2 * rc]))
        light = list(struct.unpack("<%dH" % rc, e[20 + 2 * rc:20 + 4 * rc]))
        themes.append({"name": name, "bg_luma": luma, "role_count": rc, "dark": dark, "light": light})
    return themes


# ---- METR: per-meter preset sets (docs/specs/reference/THEME_FILE_FORMAT.md) -----------------------------------------------------------------------
MAX_PRESETS = 8
SCHEMA_PATH = ROOT / "tools" / "meters_schema.json"


def registry():
    return {m["key"]: m for m in json.loads(SCHEMA_PATH.read_text())["meters"]}


def _pw(p):
    return 2 if p["type"] == "u16" else 1


def pack_meters(spec):
    """spec: {"meters": [{"key", "presets": [{"name", "values": {param: v}}], "default_preset"}]}. Values are validated against the registry (complete,
    in range, enum index valid); the writer refuses what the firmware would clamp, so a shipped file never relies on clamping."""
    reg = registry()
    body = struct.pack("<H", len(spec["meters"]))
    for e in spec["meters"]:
        m = reg.get(e["key"])
        if not m or not m["params"]:
            raise ValueError(f"meter {e['key']!r} is not in the registry or has no parameters")
        ps, pres = m["params"], e["presets"]
        if not 1 <= len(pres) <= MAX_PRESETS:
            raise ValueError(f"{e['key']}: 1..{MAX_PRESETS} presets")
        if not 0 <= e.get("default_preset", 0) < len(pres):
            raise ValueError(f"{e['key']}: default_preset out of range")
        names = [pr["name"] for pr in pres]
        if len(set(names)) != len(names) or any(not re.fullmatch(r"[A-Z0-9 _-]{1,15}", n) for n in names):
            raise ValueError(f"{e['key']}: preset names must be unique, 1..15 of A-Z 0-9 space _ -")
        ent = struct.pack("<BBBBBB", m["id"], m.get("schema", 1), 0, m.get("list_position", 0) or 0, len(pres), len(ps))
        for pr in pres:
            if set(pr["values"]) != {p["key"] for p in ps}:
                raise ValueError(f"{e['key']}/{pr['name']}: must give exactly {[p['key'] for p in ps]}")
            ent += pr["name"].encode().ljust(NAME_LEN, b"\0")
            for p in ps:
                v = pr["values"][p["key"]]
                lo, hi = (0, 1) if p["type"] == "bool" else (0, len(p["values"]) - 1) if p["type"] == "enum" else (p["min"], p["max"])
                if not lo <= v <= hi:
                    raise ValueError(f"{e['key']}/{pr['name']}: {p['key']}={v} outside {lo}..{hi}")
                ent += v.to_bytes(_pw(p), "little")
        ent += bytes([e.get("default_preset", 0)])
        body += struct.pack("<H", len(ent)) + ent
    head = b"TMTR" + struct.pack("<HBB", VERSION, 0, 0)
    return head + struct.pack("<I", crc(body)) + body


def parse_meters(d):
    if len(d) < 14 or d[:4] != b"TMTR":
        raise ValueError("bad METR magic")
    ver = struct.unpack("<H", d[4:6])[0]
    if ver != VERSION:
        raise ValueError("bad METR version")
    if crc(d[12:]) != struct.unpack("<I", d[8:12])[0]:
        raise ValueError("METR CRC mismatch")
    (count,), pos, out = struct.unpack("<H", d[12:14]), 14, []
    reg = {m["id"]: m for m in registry().values()}
    for _ in range(count):
        (ln,) = struct.unpack("<H", d[pos:pos + 2])
        e = d[pos + 2:pos + 2 + ln]
        pos += 2 + ln
        mid, schema, flags, order, npre, nparams = e[:6]
        m = reg.get(mid)
        item = {"id": mid, "schema": schema, "flags": flags, "order": order, "nparams": nparams}
        if m is None or nparams != len(m["params"]) or schema > m.get("schema", 1):
            item["skipped"] = True
            out.append(item)
            continue
        q, pres = 6, []
        for _p in range(npre):
            name = e[q:q + NAME_LEN].split(b"\0")[0].decode(); q += NAME_LEN
            vals = {}
            for p in m["params"]:
                w = _pw(p); vals[p["key"]] = int.from_bytes(e[q:q + w], "little"); q += w
            pres.append({"name": name, "values": vals})
        item.update({"key": m["key"], "presets": pres, "default_preset": e[q]})
        out.append(item)
    return out


def cmd_pack(a):
    themes = [json.loads(Path(p).read_text()) for p in a.themes]
    secs = [(b"THEM", pack_themes(themes))] if themes else []
    if a.meters:
        secs.append((b"METR", pack_meters(json.loads(Path(a.meters).read_text()))))
    if a.packs:
        secs.append((b"MPKB", Path(a.packs).read_bytes()))
        parse_packs(secs[-1][1])
    if not secs:
        raise ValueError("nothing to pack: give theme files, --meters and/or --packs")
    blob = pack_container(secs)
    if len(blob) > FILE_MAX_BYTES:
        raise ValueError(f"file is {len(blob)} bytes; the firmware reads at most {FILE_MAX_BYTES} (fw2/cores/assets_core.h AS_MAX_FILE; files over 4096 bytes are staged in PSRAM)")
    Path(a.output).write_bytes(blob)
    print(f"wrote {a.output}: {len(blob)} bytes, {len(themes)} theme(s), sections: " + ", ".join(t.decode() for t, _ in secs))


def cmd_dump(a):
    r = parse(Path(a.file).read_bytes())
    print(json.dumps({"meters": r.get("meters"), "packs": r.get("packs"), "sections": {k: len(v) for k, v in r["sections"].items()},
                      "themes": [{**t, "dark": ["0x%04X" % x for x in t["dark"]], "light": ["0x%04X" % x for x in t["light"]]}
                                 for t in r.get("themes", [])]}, indent=1))


def cmd_install(a):
    parse(Path(a.file).read_bytes())          # refuse to install a broken file
    slug = a.core.split(".", 1)[1].lower()
    dst = Path(a.card) / "Assets" / slug / "common" / "tau-assets.bin"
    if not dst.parent.is_dir():
        sys.exit(f"{dst.parent} does not exist: install the core first")
    shutil.copyfile(a.file, dst)
    if dst.read_bytes() != Path(a.file).read_bytes():
        sys.exit("verify failed after copy")
    print(f"installed and verified {dst}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack"); p.add_argument("themes", nargs="*"); p.add_argument("--meters", help="meters.json: preset sets per meter"); p.add_argument("--packs", help="tau-packs.bin from tools/player2/pack_bundle.py: loadable meters");  p.add_argument("-o", "--output", required=True); p.set_defaults(fn=cmd_pack)
    d = sub.add_parser("dump"); d.add_argument("file"); d.set_defaults(fn=cmd_dump)
    i = sub.add_parser("install"); i.add_argument("file"); i.add_argument("--core", required=True); i.add_argument("--card", default=os.environ.get("TAU_CARD", "/Volumes/CARDWRITE")); i.set_defaults(fn=cmd_install)
    a = ap.parse_args()
    try:
        a.fn(a)
    except ValueError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
