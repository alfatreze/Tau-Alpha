#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Every language file (tau-lang-XX.bin, tools/gen_strings.py) into one folder, with the font licence beside them: what a release puts next to the library
(Assets/<platform>/common/) and what a dev install stages there (tools/install_dev_core.py --stage). Japanese and Chinese need their fonts, which are not stored
in the repository: --font-ja and --font-zh, or the files under --fonts (default work/fonts)."""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_strings as gs  # noqa: E402
import tau_glyphpack as gp  # noqa: E402

FONT_FILES = {"ja": "NotoSansCJKjp-Regular.otf", "zh": "noto-sc/NotoSansCJKsc-Regular.otf"}
LICENCE = ("tau-lang-OFL.txt", ROOT / "third_party/font/OFL-NotoSansCJK.txt")


def build_all(dest, fonts):
    """fonts: {"ja": path, "zh": path} -> the names written; raises when a table is incomplete or a font is missing."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    limits, names = gs.read_limits(), []
    for table in sorted((ROOT / "strings").glob("*.tsv")):
        rows = gs.read_table(table)
        bad = gs.check(rows, limits)
        if bad:
            raise ValueError("%s: %s" % (table.name, bad[0]))
        wide = any(ord(c) > 0xFF for _, t in rows for c in t)
        font = fonts.get(table.stem)
        if wide and not (font and Path(font).is_file()):
            raise ValueError("%s needs its font (%s): see tools/build_lang.py" % (table.name, FONT_FILES.get(table.stem, "?")))
        name = "tau-lang-%s.bin" % table.stem
        (dest / name).write_bytes(gs.build(rows, lambda chars: gp.render_cells(str(font), chars)))
        names.append(name)
    shutil.copy2(LICENCE[1], dest / LICENCE[0])
    return names + [LICENCE[0]]


def default_fonts(folder=ROOT / "work/fonts"):
    return {c: Path(folder) / f for c, f in FONT_FILES.items()}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", help="folder to write into")
    ap.add_argument("--fonts", default=str(ROOT / "work/fonts"))
    ap.add_argument("--font-ja")
    ap.add_argument("--font-zh")
    a = ap.parse_args(argv)
    fonts = default_fonts(a.fonts)
    fonts.update({k: v for k, v in (("ja", a.font_ja), ("zh", a.font_zh)) if v})
    try:
        names = build_all(a.out, fonts)
    except ValueError as e:
        print(e)
        return 1
    print("%d files in %s" % (len(names), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
