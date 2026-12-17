#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Generates the media for the Pocket test of cue sheets and chapters (docs/specs/features/library/CUE_POCKET_TEST_PLAN.md) into OUT/Assets/tau/common/<album>/..., laid out so it can be
copied onto a card unchanged (or staged with tools/sync_media.py). No card access, no network. Needs ffmpeg (FLAC encoder) and lame; every block ffmpeg and lame do not write (the FLAC
CUESHEET block, the CUESHEET= comment, ID3 CHAP/CTOC) comes from tools/cue_fixtures.py.

The audio is synthetic and made to be heard: track N is a steady tone of its own pitch, opened by N short beeps (the 1,000-track album: (N-1) mod 9 + 1 beeps) and ticked once a second from
its own start, so a boundary in the wrong place, a gap, a repeated or a missing second is audible, and album G (the same six tracks as separate files) sounds exactly like album A.

  make_cue_test_media.py [--out work/cue_test_media] [--small]        --small: the same albums, a fifth of the length and 100 tracks in the big one (the host test)
Writes OUT/expected.json: for every album folder the tracks, flags, and warnings the library builder must give (sim/test_cue_test_media.py checks them)."""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cue_fixtures as F

ROOT = Path(__file__).resolve().parent.parent
RATE = 44100
FR = 588                                  # samples per cue frame (1/75 s)
TICK_HZ, BEEP_HZ = 4000.0, 2400.0
PITCHES = [262, 330, 392, 440, 523, 587, 659, 698, 784, 880, 988, 1047, 1175, 1319, 1480]


def msf(frames):
    return f"{frames // 4500:02d}:{frames // 75 % 60:02d}:{frames % 75:02d}"


def track_audio(n, frames, beeps=None, silent_tail=0, pitch=None, level=0.22):
    """track n: `frames` cue frames of stereo int16. A tone of the track's pitch, `beeps` beeps at the start (default n, at most 9), a tick each second; the last `silent_tail` frames are silent."""
    ns = frames * FR
    t = np.arange(ns) / RATE
    f = pitch or PITCHES[(n - 1) % len(PITCHES)] * (1.0 + 0.5 * ((n - 1) // len(PITCHES)))
    x = level * np.sin(2 * np.pi * f * t)
    nb = beeps if beeps is not None else min(n, 9)
    for k in range(nb):
        a = int((0.05 + 0.16 * k) * RATE)
        b = min(a + int(0.07 * RATE), ns)
        if a < ns:
            x[a:b] = 0.5 * np.sin(2 * np.pi * BEEP_HZ * t[a:b]) * np.hanning(b - a)
    for s in range(1, int(ns / RATE) + 1):
        a = int(s * RATE)
        b = min(a + int(0.008 * RATE), ns)
        if a < ns:
            x[a:b] += 0.3 * np.sin(2 * np.pi * TICK_HZ * t[a:b]) * np.hanning(b - a)
    if silent_tail:
        x[ns - silent_tail * FR:] = 0.0
    return x


def to_pcm(mono):
    y = np.clip(mono, -1, 1)
    s = (y * 32767).astype("<i2")
    return np.stack([s, s], axis=1)


def write_wav(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{cmd[0]} failed: {r.stderr[-400:]}")


def make_flac(dst, pcm, tags=None, tmp=None):
    w = Path(tmp) / "x.wav"
    write_wav(w, pcm)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(w), "-c:a", "flac", "-compression_level", "5", "-map_metadata", "-1"]
    for k, v in (tags or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    run(cmd + [str(dst)])
    w.unlink()


def make_mp3(dst, pcm, mode, tmp, tag=b""):
    """mode: 'cbr' (128 kbit/s, lame writes the Info header), 'vbr_noxing' (V4, no Xing/Info frame: -t), 'abr_noxing' (average 64 kbit/s, no Xing/Info frame). `tag`: an ID3v2 tag to put in front (made with the frames lame wrote after it)."""
    w = Path(tmp) / "x.wav"
    write_wav(w, pcm)
    out = Path(tmp) / "x.mp3"
    args = {"cbr": ["-b", "128"], "vbr_noxing": ["-V", "4", "--resample", "44.1", "-t"], "abr_noxing": ["--abr", "64", "--resample", "44.1", "-t"]}[mode]
    args = ["lame", "--quiet"] + args
    run(args + [str(w), str(out)])
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(tag + out.read_bytes())
    w.unlink(); out.unlink()


def cue_text(album, tracks, file_name, performer="CUE Test", extra_head="", index00=(), pregap=(), postgap=(), file_type="WAVE", per_file=None):
    """tracks: [(number, title, start_frame)], one FILE (or per_file: {first track number: file name})"""
    out = [extra_head + f'PERFORMER "{performer}"', f'TITLE "{album}"']
    if not per_file:
        out.append(f'FILE "{file_name}" {file_type}')
    for n, title, st in tracks:
        if per_file and n in per_file:
            out.append(f'FILE "{per_file[n]}" {file_type}')
        out.append(f"  TRACK {n:02d} AUDIO")
        out.append(f'    TITLE "{title}"')
        out.append(f'    PERFORMER "{performer}"')
        if n in pregap:
            out.append(f"    PREGAP {msf(pregap[n])}")
        if n in index00:
            out.append(f"    INDEX 00 {msf(index00[n])}")
        out.append(f"    INDEX 01 {msf(st)}")
        if n in postgap:
            out.append(f"    POSTGAP {msf(postgap[n])}")
    return "\r\n".join(out) + "\r\n"


def build_image(tracks_frames, silent_tails=None, hidden=0):
    """concatenates tracks (a list of frame counts) -> (pcm, [start frame of each track]). `hidden`: frames of a hidden pre-track-1 pattern placed before track 1's INDEX 01."""
    parts, starts, pos = [], [], 0
    if hidden:
        parts.append(track_audio(0, hidden, beeps=0, pitch=110.0, level=0.3)); pos = hidden
    for i, fr in enumerate(tracks_frames, 1):
        parts.append(track_audio(i, fr, silent_tail=(silent_tails or {}).get(i, 0)))
        starts.append(pos); pos += fr
    return to_pcm(np.concatenate(parts)), starts, pos


def sec(s):
    return int(round(s * 75))


def generate(out, small=False):
    out = Path(out)
    common = out / "Assets" / "tau" / "common"
    if common.exists():
        shutil.rmtree(common)
    common.mkdir(parents=True)
    k = 5 if small else 1                                   # length divisor
    exp = {}
    tmp = tempfile.mkdtemp(prefix="cuemedia_")

    def album(name, **kw):
        exp[name] = kw
        return common / name

    def secs(*xs):
        return [max(sec(x / k), 75) for x in xs]
    titles6 = ["Opening Theme", "River Song", "Interlude", "Long Road", "Café Blue", "Finale"]
    # ---- A: external cue + one FLAC image, a pregap (INDEX 00) and PREGAP/POSTGAP lines
    d = album("CUE A External Image", tracks=6, flags="cue", titles=titles6)
    fr = secs(30, 45, 38, 52, 41, 36)
    pcm, st, total = build_image(fr, silent_tails={2: 150})        # track 2 ends with 2 s of silence: the pregap of track 3 (INDEX 00)
    make_flac(d / "CUE A External Image.flac", pcm, tmp=tmp)
    (d / "CUE A External Image.cue").write_bytes(cue_text("CUE A External Image", list(zip(range(1, 7), titles6, st)), "CUE A External Image.flac",
                                                            index00={3: st[2] - 150}, pregap={4: 150}, postgap={6: 75}).encode("utf-8"))
    exp["CUE A External Image"]["starts"] = [s * FR for s in st]; exp["CUE A External Image"]["total"] = total * FR
    # ---- B: embedded FLAC CUESHEET block, no .cue
    d = album("CUE B Embedded Block", tracks=5, flags="cue", titles=None)
    fr = secs(25, 40, 33, 47, 29)
    pcm, st, total = build_image(fr)
    f = d / "CUE B Embedded Block.flac"
    make_flac(f, pcm, {"ALBUM": "CUE B Embedded Block", "ARTIST": "CUE Test"}, tmp)
    blk = F.flac_cuesheet_block([(s * FR, n, True, [(0, 1)]) for n, s in enumerate(st, 1)], total * FR)
    f.write_bytes(F.flac_rewrite(f.read_bytes(), cuesheet=blk))
    exp["CUE B Embedded Block"]["starts"] = [s * FR for s in st]
    # ---- C: a CUESHEET= Vorbis comment
    titles_c = ["Alpha", "Bravo", "Charlie", "Delta"]
    d = album("CUE C Comment Sheet", tracks=4, flags="cue", titles=titles_c)
    fr = secs(30, 35, 28, 44)
    pcm, st, total = build_image(fr)
    f = d / "CUE C Comment Sheet.flac"
    make_flac(f, pcm, tmp=tmp)
    text = cue_text("CUE C Comment Sheet", list(zip(range(1, 5), titles_c, st)), "")
    text = text.replace('FILE "" WAVE\r\n', "")
    f.write_bytes(F.flac_rewrite(f.read_bytes(), comments=["ALBUM=CUE C Comment Sheet", "CUESHEET=" + text]))
    exp["CUE C Comment Sheet"]["starts"] = [s * FR for s in st]
    # ---- D: a hidden track one (audio before track 1's INDEX 01 belongs to track 1)
    titles_d = ["First", "Second", "Third", "Fourth"]
    d = album("CUE D Hidden Track", tracks=4, flags="cue", titles=titles_d)
    hid = sec(15 / k)
    pcm, st, total = build_image(secs(30, 36, 32, 40), hidden=hid)
    make_flac(d / "CUE D Hidden Track.flac", pcm, tmp=tmp)
    (d / "CUE D Hidden Track.cue").write_bytes(cue_text("CUE D Hidden Track", list(zip(range(1, 5), titles_d, st)), "CUE D Hidden Track.flac", index00={1: 0}).encode("utf-8"))
    exp["CUE D Hidden Track"]["starts"] = [0] + [s * FR for s in st[1:]]
    # ---- E: a multi-FILE cue (two FLAC files, tracks 1-3 and 4-6)
    titles_e = ["East One", "East Two", "East Three", "West Four", "West Five", "West Six"]
    d = album("CUE E Multi File", tracks=6, flags="cue", titles=titles_e)
    p1, s1, t1 = build_image(secs(30, 34, 28))
    parts, s2, pos = [], [], 0
    for i, f_ in enumerate(secs(33, 31, 37), 4):
        parts.append(track_audio(i, f_)); s2.append(pos); pos += f_
    make_flac(d / "CUE E Multi A.flac", p1, tmp=tmp); make_flac(d / "CUE E Multi B.flac", to_pcm(np.concatenate(parts)), tmp=tmp)
    (d / "CUE E Multi File.cue").write_bytes(cue_text("CUE E Multi File", list(zip(range(1, 7), titles_e, s1 + s2)), "", per_file={1: "CUE E Multi A.flac", 4: "CUE E Multi B.flac"}).encode("utf-8"))
    exp["CUE E Multi File"]["starts"] = [s * FR for s in s1 + s2]
    # ---- F: a UTF-8 BOM cue with accents and a FILE name of another case and extension; F2: Windows-1252 text, no BOM
    titles_f = ["Été à Paris", "Naïve", "Señor Niño", "Über"]
    d = album("CUE F Lenient Utf8 Bom", tracks=4, flags="cue", titles=titles_f)
    pcm, st, total = build_image(secs(24, 28, 26, 30))
    make_flac(d / "cue f lenient.flac", pcm, tmp=tmp)
    (d / "CUE F Lenient.cue").write_bytes(b"\xef\xbb\xbf" + cue_text("CUE F Lenient", list(zip(range(1, 5), titles_f, st)), "CUE F LENIENT.WAV").encode("utf-8"))
    exp["CUE F Lenient Utf8 Bom"]["starts"] = [s * FR for s in st]
    d = album("CUE F2 Latin1 No Bom", tracks=4, flags="cue", titles=titles_f)
    make_flac(d / "CUE F2 Latin1.flac", pcm, tmp=tmp)
    (d / "CUE F2 Latin1.cue").write_bytes(cue_text("CUE F2 Latin1", list(zip(range(1, 5), titles_f, st)), "CUE F2 Latin1.flac").encode("cp1252"))
    exp["CUE F2 Latin1 No Bom"]["starts"] = [s * FR for s in st]
    # ---- G: the same six tracks as A, separate FLAC files (the control: no cue)
    d = album("CUE G Split Control", tracks=6, flags="", titles=titles6)
    pcm, st, total = build_image(secs(30, 45, 38, 52, 41, 36), silent_tails={2: 150})
    bounds = st + [total]
    for i in range(6):
        seg = pcm[bounds[i] * FR:bounds[i + 1] * FR]
        make_flac(d / f"{i + 1:02d} {titles6[i]}.flac", seg, {"TITLE": titles6[i], "ARTIST": "CUE Test", "ALBUM": "CUE G Split Control", "TRACKNUMBER": str(i + 1)}, tmp)
    # ---- H: MP3 audiobooks with ID3 CHAP/CTOC (H1: CBR with an Info header: chapters used; H2: VBR with no Xing/Info table and H3: ABR with no table: the landing gate (tools/mp3_landing.py) refuses their chapters, the file stays plain)
    ch_titles = ["Prologue", "Chapter 1: The Departure", "Chapter 2: A Long Road", "Chapter 3: Café at the Border", "Chapter 4: The Storm", "Chapter 5: Night Watch",
                 "Chapter 6: Élan and Ørjan Meet", "Chapter 7: The Archive of Forgotten Things and the Very Long Title That Does Not Fit", "Chapter 8: Letters Home",
                 "Chapter 9: The Crossing", "Chapter 10: Dawn", "Epilogue"]
    ch_secs = [45, 80, 70, 95, 60, 85, 75, 90, 65, 80, 70, 55]
    if small:
        ch_secs = [max(s // 5, 6) for s in ch_secs]
    ch_frames = [s * 75 for s in ch_secs]
    pcm, st, total = build_image(ch_frames)
    ms = [int(s * 1000 / 75) for s in st] + [int(total * 1000 / 75)]
    chaps = [(f"ch{i + 1}", ms[i], ms[i + 1], ch_titles[i]) for i in range(12)]
    tag = F.id3v2_chapters(chaps, [("toc", 3, [c[0] for c in chaps])], ver=4, apic=0, tail=b"")
    for name, mode in (("CUE H1 Book Info Header", "cbr"), ("CUE H2 Book VBR No Xing", "vbr_noxing"), ("CUE H3 Book ABR No Xing", "abr_noxing")):
        if mode != "cbr":                   # a variable bitrate: a seek lands off by tens of seconds (MP3_SEEK_LANDING_MEASUREMENT.md), so the builder keeps the file plain
            d = album(name, tracks=1, flags="", titles=None, warn="landing check")
        else:
            d = album(name, tracks=1, flags="chap", chapters=[t[:63] for t in ch_titles], chapter_ms=ms[:-1], titles=None)
        make_mp3(d / (name + ".mp3"), pcm, mode, tmp, tag)
    # ---- I: an MP3 with an external cue. The firmware cannot play MP3 cue tracks yet (fw2/transport/cue_glue.c), so the builder keeps both files plain (CUE_MP3 = False); I is constant bitrate (the landing gate would pass it), I2 is ABR with no table (it would be refused)
    titles_i = ["One", "Two", "Three", "Four"]
    d = album("CUE I Mp3 Cue Cbr", tracks=1, flags="", titles=None, warn="cannot play MP3 cue tracks")
    pcm, st, total = build_image(secs(30, 34, 28, 32))
    make_mp3(d / "CUE I Mp3 Cue.mp3", pcm, "cbr", tmp)
    (d / "CUE I Mp3 Cue.cue").write_bytes(cue_text("CUE I Mp3 Cue", list(zip(range(1, 5), titles_i, st)), "CUE I Mp3 Cue.mp3", file_type="MP3").encode("utf-8"))
    d = album("CUE I2 Mp3 Cue Vbr Refused", tracks=1, flags="", titles=None, warn="cannot play MP3 cue tracks")
    make_mp3(d / "CUE I2 Mp3 Cue Vbr.mp3", pcm, "abr_noxing", tmp)
    (d / "CUE I2 Mp3 Cue Vbr.cue").write_bytes(cue_text("CUE I2 Mp3 Cue Vbr", list(zip(range(1, 5), titles_i, st)), "CUE I2 Mp3 Cue Vbr.mp3", file_type="MP3").encode("utf-8"))
    # ---- J: broken cues: times that do not increase (J1), a track past the end of the file (J2): both fall back to the plain file with a warning
    for name, mode_ in (("CUE J1 Broken Order", "order"), ("CUE J2 Broken Beyond End", "beyond")):
        d = album(name, tracks=1, flags="", titles=None, warn="times do not increase" if mode_ == "order" else "past the end")
        fr = secs(30, 30, 30)
        pcm, st, total = build_image(fr)
        make_flac(d / (name + ".flac"), pcm, tmp=tmp)
        bad = [st[0], st[2], st[1]] if mode_ == "order" else [st[0], st[1], total + sec(20)]
        (d / (name + ".cue")).write_bytes(cue_text(name, list(zip(range(1, 4), ["One", "Two", "Three"], bad)), name + ".flac").encode("utf-8"))
    # ---- K: 1,000 tracks over one FLAC image of about an hour (the list speed); 100 in the small set
    nk = 100 if small else 1000
    each = 270 if not small else 150                                   # 3.6 s, or 2 s
    d = album("CUE K Thousand Tracks", tracks=nk, flags="cue", titles=[f"Track {i:04d}" for i in range(1, nk + 1)])
    parts, st = [], []
    for i in range(1, nk + 1):
        parts.append(track_audio(i, each, beeps=(i - 1) % 9 + 1)); st.append((i - 1) * each)
    make_flac(d / "CUE K Thousand Tracks.flac", to_pcm(np.concatenate(parts)), tmp=tmp)
    (d / "CUE K Thousand Tracks.cue").write_bytes(cue_text("CUE K Thousand Tracks", [(i, f"Track {i:04d}", st[i - 1]) for i in range(1, nk + 1)], "CUE K Thousand Tracks.flac").encode("utf-8"))
    exp["CUE K Thousand Tracks"]["starts"] = [s * FR for s in st]
    shutil.rmtree(tmp, ignore_errors=True)
    exp["_rate"] = RATE
    (out / "expected.json").write_text(json.dumps(exp, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return exp


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "work" / "cue_test_media"))
    ap.add_argument("--small", action="store_true", help="the same albums at a fifth of the length (the host test)")
    a = ap.parse_args()
    for tool in ("ffmpeg", "lame"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found")
    exp = generate(a.out, a.small)
    size = sum(p.stat().st_size for p in Path(a.out).rglob("*") if p.is_file())
    print(f"{len(exp) - 1} albums, {size / 1e6:.1f} MB in {a.out}/Assets/tau/common")
    return 0


if __name__ == "__main__":
    sys.exit(main())
