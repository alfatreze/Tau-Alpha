#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/package_dev_build.py picks the firmware build (WIDE) from the bitstream it packages: the 1,024-word draw engine and the 512-word one refuse each other's firmware at boot."""
import json, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R / "tools"))
import package_dev_build as p
fails = 0
def check(n, c, i=""):
    global fails; fails += not c; print(("ok   " if c else "FAIL ") + n + ("" if c else "  %s" % (i,)))
one, two = ({"video": {"scaler_modes": [{}] * n}} for n in (1, 2))
check("a bitstream with TAU_WIDE_DRAW takes the wide firmware", p.wide_firmware(["TAU_VID24", "TAU_WIDE_DRAW"], one) == 1)
check("a bitstream without it takes the 400-wide firmware", p.wide_firmware(["TAU_WIDE_RASTER"], two) == 0)
check("no manifest: dist/'s own video.json tells", (p.wide_firmware(None, one), p.wide_firmware(None, two)) == (0, 1))
with tempfile.TemporaryDirectory() as td:
    rbf = Path(td) / "ap_core.rbf"; rbf.write_bytes(b"x")
    check("no manifest beside the bitstream: None, not an empty list", p.fit_macros(rbf) is None and p.fit_macros(None) is None)
    Path(str(rbf) + ".json").write_text(json.dumps({"macros": ["TAU_WIDE_DRAW"]}))
    r = subprocess.run([sys.executable, "tools/package_dev_build.py", "--number", "1", "--rbf", str(rbf), "--rbf-sha256", "0", "--build-flags", "DIAG=0,WIDE=0"], cwd=R, capture_output=True, text=True)
    check("a WIDE that does not go with the bitstream is refused before anything is built", r.returncode != 0 and "needs WIDE=1" in r.stderr, r.stderr[-300:])
print("PASSED" if not fails else "FAILED"); sys.exit(bool(fails))
