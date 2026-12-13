#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""fw/diag_features.json and tools/gen_diag_features.py: the register is complete and consistent, the generated header matches, presets and the build flags
behave, and bad requests stop the build instead of silently doing nothing. Red cases are the ones the generator must refuse."""
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
fails = 0
def check(name, ok, info=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (" " + info if info and not ok else ""))
    if not ok: fails += 1
def gen(*a):
    r = subprocess.run([sys.executable, str(ROOT / "tools/gen_diag_features.py"), *a], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()

d = json.loads((ROOT / "fw/diag_features.json").read_text())
feats = {f["id"]: f for f in d["features"]}
classes = set(d["_classes"])
check("ids are unique", len(feats) == len(d["features"]))
check("every feature has kind, class, influences and safe_to_drop", all(f["kind"] in ("dx", "fx") and f.get("class") in classes and f.get("influences") and f.get("safe_to_drop") for f in feats.values()))
check("every feature is converted (nothing left hanging off TAU_DIAGNOSTIC alone)", all(f["converted"] for f in feats.values()))
check("dependencies name real features", all(x in feats for f in feats.values() for x in f["depends"]))
check("generated header is up to date", gen("--check")[0] == 0)
hdr = (ROOT / "fw/diag_features.h").read_text()
check("every converted feature has its macro defaulting to TAU_DIAGNOSTIC (or 0 when the register says default_off)", all(re.search(r"#define TAU_%s_%s %s\b" % (f["kind"].upper(), i.upper(), "0" if f.get("default_off") else "TAU_DIAGNOSTIC"), hdr) for i, f in feats.items()))
def fw_sources():
    """The firmware sources the register is checked against: the headers and .inc that stay in fw/, and Player 2 (fw2/). The old player (legacy-harpmudd/) is gone
    (archived outside git, D-T32 break-away step 1); sixteen of the register's seventeen features existed only there and were deleted with it, one is left."""
    out = []
    for base in (ROOT / "fw", ROOT / "fw2"):
        if base.is_dir():
            for ext in ("*.inc", "*.c", "*.h"):
                out += sorted(base.rglob(ext))
    return out

# every macro the firmware tests is a registered one (a typo would silently compile the code out)
used = set()
for p in fw_sources():
    used |= set(re.findall(r"\bTAU_(?:DX|FX)_[A-Z0-9_]+\b", p.read_text()))
reg = {"TAU_%s_%s" % (f["kind"].upper(), i.upper()) for i, f in feats.items()}
check("the firmware only tests registered feature macros", used <= reg, str(sorted(used - reg)))
check("every registered macro is used somewhere in the firmware", reg <= used, str(sorted(reg - used)))
for name, pr in d["presets"].items():
    ids = list(feats) if pr["drop"] == "ALL" else pr["drop"]
    check(f"preset {name}: names real features", all(i in feats for i in ids))
    rc, out = gen("--cflags", "", "", name)
    check(f"preset {name}: produces flags", rc == 0 and out.count("-D") >= len(ids))
check("no presets are left (they named the retired old player's features)", not d["presets"])
# refusals
check("an unknown id is refused", gen("--cflags", "nope")[0] != 0)
check("graduating a feature is allowed", gen("--cflags", "", "meter_experimental")[1] == "-DTAU_FX_METER_EXPERIMENTAL=1")
check("dropping a feature gives its macro", gen("--cflags", "meter_experimental")[1] == "-DTAU_FX_METER_EXPERIMENTAL=0")
# agents must register new diagnostic code, not add another bare '#if TAU_DIAGNOSTIC'
bare = []
for p in fw_sources():
    if p.name == "diag_features.h": continue
    for i, line in enumerate(p.read_text().splitlines(), 1):
        if re.match(r"\s*#\s*(if|elif)\b.*\bTAU_DIAGNOSTIC\b", line) or "defined(TAU_DIAGNOSTIC)" in line: bare.append(f"{p.name}:{i}")
check(f"no new bare '#if TAU_DIAGNOSTIC' ({d['_shell_sites']['count']} allowed shell sites, found {len(bare)}): register the code as a feature in fw/diag_features.json instead (docs/specs/features/build-release/DIAG_FEATURES.md)", len(bare) <= d["_shell_sites"]["count"], str(bare))
# the stored measurements cover exactly the registered features (a new feature must be measured: python3 tools/diag_cost.py)
cost = json.loads((ROOT / "tools/diag_cost.json").read_text())["rows"]
missing = [i for i in feats if i not in cost and not any(k.startswith(i + " ") for k in cost)]
check("tools/diag_cost.json has a measurement for every registered feature (run python3 tools/diag_cost.py)", not missing, str(missing))
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
