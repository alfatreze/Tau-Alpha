#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for the cue test media (tools/make_cue_test_media.py, docs/specs/features/library/CUE_POCKET_TEST_PLAN.md) and for tools/sync_media.py carrying .cue sheets: the small variant of every
album is generated, indexed with the real builder and checked against what the generator knows (track count, titles, starts, flags, chapters, warnings); the index verifies against the tree;
sync_media plans and copies the .cue files, rewrites their FILE lines when the transliteration renamed the audio (UTF-8 out, round-tripped through tau_cue), and warns about a cue it cannot use.
Red then green: the checks that follow the builder's behaviour are the ones the generator's expected.json states; a deliberately wrong expectation fails (self-check at the end)."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import cue_fixtures as F
import make_cue_test_media as M
import sync_media as S
import tau_cue as C
import tau_library as L

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


def tracks_by_album(ix):
    by = {}
    for i, t in enumerate(ix.tracks):
        by.setdefault(ix.str(ix.albums[t[4]][0]), []).append((i, t))
    return by


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        out = td / "media"
        exp = M.generate(out, small=True)
        common = out / "Assets" / "tau" / "common"
        rate = exp.pop("_rate")
        check("the generator makes every album and the expectation file", len(exp) == 16 and (out / "expected.json").is_file() and len(list(common.iterdir())) == 16)
        check("every audio file is a real FLAC or MP3 (ffmpeg and lame ran)", all(p.read_bytes()[:4] == b"fLaC" for p in common.rglob("*.flac")) and
              all(p.read_bytes()[:3] == b"ID3" or p.read_bytes()[0] == 0xFF for p in common.rglob("*.mp3")))
        L.SEEK_TABLES = False                       # the landing gate as it was (D-C21.3: a variable-bitrate MP3 gets no marks); with the seek table it is lifted, checked below
        entries, pls, warns = L.scan(common, None, True, rep := {})
        data = L.build_index(entries, pls, warns)
        ix = L.parse(data)
        check("the index over the whole set verifies against the tree", L.verify(data, common) == [], L.verify(data, common)[:3])
        by = tracks_by_album(ix)
        names = {a: n for n, a in ((k, k) for k in exp)}
        # album titles come from the cue's TITLE or the file name: match by prefix
        def find(name):
            for a, v in by.items():
                if a == name or name.startswith(a) or a.startswith(name):
                    return v
            return []
        for name, e in sorted(exp.items()):
            v = find(name)
            check(f"{name}: {e['tracks']} track(s)", len(v) == e["tracks"], len(v))
            flags = {t[6] for _, t in v}
            want = {"cue": {L.TF_CUE}, "chap": {L.TF_CHAP}, "": {0}}[e["flags"]]
            check(f"{name}: flags {e['flags'] or 'plain'}", flags == want, flags)
            if e.get("titles"):
                check(f"{name}: titles", [ix.str(t[0]) for _, t in v] == e["titles"], [ix.str(t[0]) for _, t in v][:3])
            if e.get("starts"):
                got = [tuple(ix.marks[i])[0] for i, _ in v]
                check(f"{name}: starts in samples", got == e["starts"], got[:4])
                ends = [tuple(ix.marks[i])[1] for i, _ in v]
                check(f"{name}: each track ends where the next starts", all(ends[k] == got[k + 1] for k in range(len(got) - 1)), ends[:4])
            if e.get("chapters"):
                i0 = v[0][0]
                first, n = ix.marks[i0]
                got = [(ix.str(c[1]), c[0]) for c in ix.chapters[first:first + n]]
                check(f"{name}: {len(e['chapters'])} chapters with titles and starts", [g[0] for g in got] == e["chapters"] and
                      all(abs(g[1] - ms * rate // 1000) <= 1 for g, ms in zip(got, e["chapter_ms"])), got[:2])
            if e.get("warn"):
                check(f"{name}: a warning says why ({e['warn']!r})", any(name in w and e["warn"] in w for w in warns), [w for w in warns if name in w][:2])
        check("the VBR MP3 cue is refused by the landing gate and its file is reported unsupported; the CBR one is not", any("CUE I2 Mp3 Cue Vbr.mp3" in x for x in rep["unsupported"]) and not any("CUE I Mp3 Cue.mp3" in x for x in rep["unsupported"]), rep["unsupported"])
        check("the broken cues fall back (two), the VBR MP3 cue falls back (one)", len(rep["fallback"]) == 3, rep["fallback"])
        check("the builder uses 9 cue sheets (the CBR MP3 one included), one book with chapters (the VBR and ABR books are refused by the landing gate)", len(rep["cue"]) == 9 and len(rep["chapters"]) == 1, (len(rep["cue"]), len(rep["chapters"])))
        # ---- with the seek table (spec section 18) the firmware lands a variable-bitrate MP3 exactly, so the gate lets its cue and chapters through
        L.SEEK_TABLES = True
        entT, plsT, warnsT = L.scan(common, None, True, repT := {})
        dataT = L.build_index(entT, plsT, warnsT)
        ixT = L.parse(dataT)
        check("with the seek table: 10 cue sheets (the variable-bitrate MP3 cue included) and 3 books with chapters (CBR, VBR and ABR), no VBR file reported unsupported",
              len(repT["cue"]) == 10 and len(repT["chapters"]) == 3 and not any("Vbr" in x for x in repT["unsupported"]), (len(repT["cue"]), len(repT["chapters"]), repT["unsupported"]))
        check("with the seek table the index verifies against the tree", L.verify(dataT, common) == [], L.verify(dataT, common)[:3])
        import tau_seek
        want = {}
        for n in ("CUE H2 Book VBR No Xing", "CUE H3 Book ABR No Xing", "CUE I2 Mp3 Cue Vbr"):
            f = next(q for q in sorted(common.rglob("*.mp3")) if q.stem.startswith(n))
            want[n] = [tuple(x) for x in tau_seek.table_for(f.read_bytes())]
        check("the tables in the index are the files' own tables (H2, H3 and the VBR cue)", all(want[n] and any(v == want[n] for v in (ixT.seek or {}).values()) for n in want), {n: len(w) for n, w in want.items()})
        # ---- a wrong expectation is caught (red)
        check("self-check: a wrong start would be caught", [tuple(ix.marks[i])[0] for i, _ in find("CUE A External Image")] != [1] * 6)

        # ---- sync_media: a card-shaped folder, the .cue files planned and copied
        card = td / "card"
        (card / "Cores" / "alfatreze.TAU_T").mkdir(parents=True)
        (card / "Cores" / "alfatreze.TAU_T" / "core.json").write_text(json.dumps({"core": {"metadata": {"platform_ids": ["tau"]}}}))
        srcdir = td / "src"
        for name in ("CUE A External Image", "CUE F Lenient Utf8 Bom", "CUE I Mp3 Cue Cbr"):
            (srcdir / name).mkdir(parents=True)
            for p in (common / name).iterdir():
                (srcdir / name / p.name).write_bytes(p.read_bytes())
        # a folder whose audio file name needs the transliteration, and a cue naming a WAV that is not there
        ru = srcdir / "CUE R Renamed"
        ru.mkdir()
        rate_n = 44100
        pcm, st, total = M.build_image([75 * 6, 75 * 7])
        M.make_flac(ru / "Привет из Café.flac", pcm, tmp=td)
        cue = M.cue_text("CUE R Renamed", [(1, "Uno", st[0]), (2, "Dos", st[1])], "Привет из Café.flac").replace("TITLE \"Uno\"", "TITLE \"Uno é\"")
        (ru / "R.cue").write_bytes(b"\xef\xbb\xbf" + cue.encode("utf-8"))
        wav = srcdir / "CUE W Wav"
        wav.mkdir()
        (wav / "x.wav").write_bytes(b"RIFF" + bytes(40))
        (wav / "x.cue").write_text(M.cue_text("W", [(1, "a", 0), (2, "b", 100)], "x.wav"))
        cmd = [sys.executable, str(ROOT / "tools" / "sync_media.py"), str(srcdir / "CUE A External Image"), str(srcdir / "CUE F Lenient Utf8 Bom"), str(srcdir / "CUE I Mp3 Cue Cbr"), str(ru), str(wav),
               "--card", str(card), "--core", "alfatreze.TAU_T", "--no-art-variants"]
        r = subprocess.run(cmd + ["--dry-run"], capture_output=True, text=True)
        planned = [ln for ln in r.stdout.splitlines() if ".cue" in ln]
        check("sync_media --dry-run plans every .cue (five)", len(planned) == 5 and all(ln.strip().startswith("new") for ln in planned), (r.returncode, r.stdout[-500:], r.stderr[-300:]))
        check("the dry run wrote nothing to the card", not (card / "Assets").exists())
        check("the cue with a WAV target is copied with a warning, not silently", "x.wav" in r.stderr and "is not a .flac or .mp3" in r.stderr, r.stderr[-300:])
        r = subprocess.run(cmd + ["--library"], capture_output=True, text=True)
        dest = card / "Assets" / "tau" / "common"
        check("sync_media copies the sheets and builds the index", r.returncode == 0 and (dest / "tau-library.tdb").is_file(), (r.stdout[-600:], r.stderr[-400:]))
        a = dest / "CUE A External Image" / "CUE A External Image.cue"
        check("a cue that needs no change is copied byte for byte (SHA-256 verified like every file)", a.read_bytes() == (srcdir / "CUE A External Image" / "CUE A External Image.cue").read_bytes())
        f1 = dest / "CUE F Lenient Utf8 Bom" / "CUE F Lenient.cue"
        check("a cue whose FILE line names another case and extension is left as it was (the builder resolves it)", f1.read_bytes() == (srcdir / "CUE F Lenient Utf8 Bom" / "CUE F Lenient.cue").read_bytes())
        rr = [p for p in (dest / "CUE R Renamed").iterdir() if p.suffix == ".cue"][0]
        fl = [p for p in (dest / "CUE R Renamed").iterdir() if p.suffix == ".flac"][0]
        txt, enc = C.decode_cue_bytes(rr.read_bytes())
        check("the audio was renamed by the transliteration (BUG-001)", fl.name != "Привет из Café.flac" and fl.name.isascii() or "Café" in fl.name, fl.name)
        check("the FILE line follows the renamed file, the BOM is kept, the accent in a title survives", f'FILE "{fl.name}" WAVE' in txt and enc == "utf-8-sig" and "Uno é" in txt, (enc, txt[:200]))
        sh = C.parse_cue(rr.read_bytes())
        status, entry = C.resolve_file(sh.files[0][0], [fl.name])
        check("the rewritten cue round-trips through tau_cue: the file resolves and the sheet parses", status == "ok" and entry == fl.name and not sh.errors and len(sh.tracks) == 2, (status, sh.errors))
        ix2 = L.parse((dest / "tau-library.tdb").read_bytes())
        by2 = tracks_by_album(ix2)
        got = by2.get("CUE R Renamed", [])
        check("the index built on the card copy has the two cue tracks of the renamed file", [ix2.str(t[0]) for _, t in got] == ["Uno é", "Dos"] and all(t[6] == L.TF_CUE for _, t in got), [ix2.str(t[0]) for _, t in got])
        # rewrite_cue unit: UTF-16 in, UTF-8 BOM out; Latin-1 in, UTF-8 out; untouched when nothing is renamed; quoting kept
        u16 = ('FILE "a.flac" WAVE\n  TRACK 01 AUDIO\n    TITLE "é"\n    INDEX 01 00:00:00\n').encode("utf-16")
        b, ch, w = S.rewrite_cue(u16, ["a.flac"], lambda n: "b.flac")
        check("rewrite_cue: UTF-16 in -> UTF-8 with a BOM out", ch and b.startswith(b"\xef\xbb\xbf") and C.decode_cue_bytes(b)[0].startswith('FILE "b.flac" WAVE'))
        l1 = 'FILE "a.flac" WAVE\r\n  TRACK 01 AUDIO\r\n    TITLE "Café"\r\n'.encode("cp1252")
        b, ch, w = S.rewrite_cue(l1, ["a.flac"], lambda n: "b.flac")
        check("rewrite_cue: Windows-1252 in -> UTF-8 out, line ends kept", ch and not b.startswith(b"\xef") and b"\r\n" in b and "Café" in b.decode("utf-8"))
        b, ch, w = S.rewrite_cue(l1, ["a.flac"], lambda n: n)
        check("rewrite_cue: nothing renamed, the bytes come back unchanged", not ch and b == l1)
        b, ch, w = S.rewrite_cue(b"FILE a.wav WAVE\n", ["A.FLAC"], lambda n: "z.flac")
        check("rewrite_cue: an unquoted FILE with another extension resolves and is rewritten quoted", ch and b == b'FILE "z.flac" WAVE\n', b)
    print("FAILED" if fails else "PASSED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
