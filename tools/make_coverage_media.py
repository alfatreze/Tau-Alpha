#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Generate the TAU Coverage album: one short music-like track for every format edge the player supports and the card's real library lacks.

The release suite's coverage walk (tools/dbg/release_suite.py gate R12, docs/specs/features/build-release/COVERAGE_TEST.md) plays a playlist that mixes real
tracks with this album. Each track is about 70 s of a deterministic chord progression with vibrato and a little band-limited noise (a pure tone compresses to
nothing and would not load the decoder), in one format: FLAC 16/24-bit at 44.1/48/32 kHz, mono and stereo; MP3 CBR 128/320, VBR, ABR, joint and plain stereo,
48/44.1/32/22.05 kHz, mono. A manifest (coverage_media.json) records what every file is, so the walk can check that the format on the Pocket is the one
that was meant.

  python3 tools/make_coverage_media.py OUT_DIR [--seconds 70]     writes OUT_DIR/Assets/tau/common/TAU Coverage/*.flac|*.mp3 and OUT_DIR/coverage_media.json

Needs ffmpeg (FLAC encoder) and lame. No card access, no network. Copy the album to the card with tools/sync_media.py (dry run first).
"""
import argparse, json, subprocess, sys, tempfile, wave
from pathlib import Path

import numpy as np

ALBUM = "TAU Coverage"
ARTIST = "TAU Test"

# (file stem, codec, rate, channels, bits (FLAC) or 0, lame args (MP3) or None, what it stresses)
SPECS = [
    ("01 FLAC 16bit 48k stereo", "flac", 48000, 2, 16, None, "FLAC at the top supported rate"),
    ("02 FLAC 24bit 44k stereo", "flac", 44100, 2, 24, None, "FLAC 24-bit, played at 16 bits"),
    ("03 FLAC 24bit 48k stereo", "flac", 48000, 2, 24, None, "FLAC 24-bit at the top rate (heaviest FLAC)"),
    ("04 FLAC 16bit 44k mono", "flac", 44100, 1, 16, None, "FLAC mono"),
    ("05 FLAC 24bit 32k mono", "flac", 32000, 1, 24, None, "FLAC 24-bit mono at a low rate"),
    ("06 MP3 48k cbr128 stereo", "mp3", 48000, 2, 0, ["-b", "128", "-m", "s"], "MPEG-1 at 48 kHz"),
    ("07 MP3 44k cbr320 joint", "mp3", 44100, 2, 0, ["-b", "320", "-m", "j"], "highest bitrate, joint stereo"),
    ("08 MP3 44k vbr V0 xing", "mp3", 44100, 2, 0, ["-V", "0"], "VBR with a Xing table (seek estimate, not exact)"),
    ("09 MP3 44k abr160", "mp3", 44100, 2, 0, ["--abr", "160"], "ABR"),
    ("10 MP3 44k cbr192 plain stereo", "mp3", 44100, 2, 0, ["-b", "192", "-m", "s"], "CBR, plain (not joint) stereo"),
    ("11 MP3 32k cbr96 stereo", "mp3", 32000, 2, 0, ["-b", "96", "-m", "s"], "MPEG-1 at 32 kHz"),
    ("12 MP3 22k cbr64 mono", "mp3", 22050, 1, 0, ["-b", "64", "-m", "m"], "MPEG-2 (LSF) mono"),
    ("13 MP3 44k cbr128 mono", "mp3", 44100, 1, 0, ["-b", "128", "-m", "m"], "MPEG-1 mono"),
    ("14 MP3 24k cbr64 stereo", "mp3", 24000, 2, 0, ["-b", "64", "-m", "s"], "MPEG-2 (LSF) at 24 kHz"),
    ("15 MP3 16k cbr32 mono", "mp3", 16000, 1, 0, ["-b", "32", "-m", "m"], "MPEG-2 (LSF) at 16 kHz"),
    ("16 MP3 11k cbr32 mono", "mp3", 11025, 1, 0, ["-b", "32", "-m", "m"], "MPEG-2.5 at 11.025 kHz"),
    ("17 MP3 8k cbr16 mono", "mp3", 8000, 1, 0, ["-b", "16", "-m", "m"], "MPEG-2.5 at 8 kHz, the lowest rate"),
]

CHORDS = [(220.0, 277.18, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (196.0, 246.94, 392.0)]   # Am, G, F, G(add)


def signal(rate, channels, seconds, seed):
    """float32 array [n, channels] in -1..1: a slow chord progression with harmonics and vibrato, plus filtered noise at -40 dB, a different phase per channel"""
    rng = np.random.RandomState(seed)
    n = int(rate * seconds)
    t = np.arange(n) / rate
    out = np.zeros((n, channels), dtype=np.float64)
    seg = seconds / len(CHORDS)
    for ch in range(channels):
        x = np.zeros(n)
        for i, chord in enumerate(CHORDS * 4):
            a, b = int(i * seg / 4 * rate), min(int((i + 1) * seg / 4 * rate), n)
            if a >= n:
                break
            tt = t[a:b]
            env = np.minimum(1.0, np.minimum((tt - tt[0]) * 20, (tt[-1] - tt) * 8 + 0.01))
            for k, f in enumerate(chord):
                vib = 1 + 0.003 * np.sin(2 * np.pi * (5.0 + k) * tt + ch)
                for h, amp in ((1, 1.0), (2, 0.4), (3, 0.2), (5, 0.08)):
                    x[a:b] += env * amp / 3.0 * np.sin(2 * np.pi * f * h * vib * tt + 0.7 * ch + h)
        noise = rng.randn(n)
        noise = np.convolve(noise, np.ones(6) / 6, mode="same")
        out[:, ch] = 0.22 * x + 0.01 * noise
    return np.clip(out, -1.0, 1.0).astype(np.float32)


def run(cmd, data=None):
    r = subprocess.run(cmd, input=data, capture_output=True)
    if r.returncode:
        raise SystemExit(f"{cmd[0]} failed: {r.stderr[-400:]!r}")


def write_flac(dst, x, rate, bits, tags):
    fmt = "s16" if bits == 16 else "s32"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(rate), "-ac", str(x.shape[1]), "-i", "-", "-c:a", "flac",
           "-compression_level", "5", "-sample_fmt", fmt, "-map_metadata", "-1"]
    if bits == 24:
        cmd += ["-bits_per_raw_sample", "24"]
    for k, v in tags.items():
        cmd += ["-metadata", f"{k}={v}"]
    run(cmd + [str(dst)], x.astype("<f4").tobytes())


def write_mp3(dst, x, rate, lame_args, tags, tmp):
    w = Path(tmp) / "x.wav"
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(w), "wb") as f:
        f.setnchannels(x.shape[1]); f.setsampwidth(2); f.setframerate(rate)
        f.writeframes(pcm.tobytes())
    meta = ["--tt", tags["title"], "--ta", tags["artist"], "--tl", tags["album"], "--tn", tags["track"]]
    run(["lame", "--quiet"] + lame_args + meta + [str(w), str(dst)])
    w.unlink()


def build(out, seconds):
    for tool in ("ffmpeg", "lame"):
        if subprocess.run(["which", tool], capture_output=True).returncode:
            raise SystemExit(f"{tool} is needed and was not found on PATH")
    d = Path(out) / "Assets/tau/common" / ALBUM
    d.mkdir(parents=True, exist_ok=True)
    manifest = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (stem, codec, rate, ch, bits, lame_args, why) in enumerate(SPECS):
            x = signal(rate, ch, seconds, seed=100 + i)
            title = stem[3:]
            tags = {"title": title, "artist": ARTIST, "album": ALBUM, "track": str(i + 1)}
            dst = d / (stem + (".flac" if codec == "flac" else ".mp3"))
            if codec == "flac":
                write_flac(dst, x, rate, bits, {"TITLE": title, "ARTIST": ARTIST, "ALBUM": ALBUM, "TRACKNUMBER": str(i + 1)})
            else:
                write_mp3(dst, x, rate, lame_args, tags, tmp)
            manifest.append({"path": f"{ALBUM}/{dst.name}", "codec": 2 if codec == "flac" else 1, "rate": rate, "ch": ch, "bits": bits,
                             "length_s": seconds, "kind": "plain", "note": why})
            print(f"  {dst.name}: {dst.stat().st_size:,} B")
    (Path(out) / "coverage_media.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out")
    ap.add_argument("--seconds", type=int, default=70)
    a = ap.parse_args(argv)
    m = build(a.out, a.seconds)
    print(f"{len(m)} tracks in {Path(a.out) / 'Assets/tau/common' / ALBUM}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
