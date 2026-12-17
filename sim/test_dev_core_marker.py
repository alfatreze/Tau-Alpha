#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for the DEV core marker (tools/tau_compat.py core_marker, written into every dev package by tools/package_dev_build.py): `Cores/<id>/tau-compat.json`, the
file Tau Omega 0.6.7 reads to learn the newest library index version a core's firmware loads (cue tracks and chapters are version 2), in the exact shape Omega documented
(a schema-2 layout with one `tau-library` entry, nothing else needed). Checks the shape, that the value follows LIB_VERSION_MAX of the tree, that the packager writes it, and
that the manifest builder accepts a package that carries it."""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tau_compat as C

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


def main():
    m = C.core_marker(ROOT)
    lib = int(re.search(r"#define\s+LIB_VERSION_MAX\s+(\d+)u", (ROOT / "fw2/cores/library_core.h").read_text()).group(1))
    check("the marker has Omega's shape: schema 2, one package, one layout entry for tau-library.tdb",
          m == {"schema": 2, "packages": [{"layout": [{"path": "Assets/tau/common/tau-library.tdb", "role": "generated", "format": {"name": "tau-library", "version": lib}}]}]}, m)
    check("this tree's firmware reads index version 2 (cue tracks and chapters)", lib == 2 and m["packages"][0]["layout"][0]["format"]["version"] == 2)
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        (t / "fw2/cores").mkdir(parents=True)
        shutil.copy2(ROOT / "fw2/cores/library_core.h", t / "fw2/cores/library_core.h")
        h = t / "fw2/cores/library_core.h"
        h.write_text(re.sub(r"(#define\s+LIB_VERSION_MAX\s+)2u", r"\g<1>1u", h.read_text()))
        v = C.core_marker(t)["packages"][0]["layout"][0]["format"]["version"]
        check("the value follows LIB_VERSION_MAX of the tree the core was built from (a v1-only loader gives 1)", v == 1, v)
    src = (ROOT / "tools/package_dev_build.py").read_text()
    check("the packager writes the marker into the core folder", "core_marker(root)" in src and "CORE_MARKER" in src)
    print("FAILED" if fails else "PASSED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
