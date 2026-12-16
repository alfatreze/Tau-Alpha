#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/check_deps.py on synthetic fw2 trees: a clean tree passes; each kind of break (a forbidden include, a cycle, an include of app, a leaf included, an unknown directory, a header outside fw2/)
fails; and the real fw2/ tree passes."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
def tree(files):
    d = Path(tempfile.mkdtemp())
    for rel, body in files.items():
        p = d / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body)
    return d
def rc(d): return subprocess.run([sys.executable, str(ROOT / "tools/check_deps.py"), str(d)], capture_output=True, text=True).returncode
base = {"cores/c.h": "", "platform/p.h": '#include "../cores/c.h"\n', "counters/k.h": '#include "../cores/c.h"\n', "aout/a.h": '#include "../platform/p.h"\n#include "../counters/k.h"\n',
        "stream/s.h": '#include "../platform/p.h"\n', "decode/d.h": '#include "../stream/s.h"\n', "transport/t.h": '#include "../decode/d.h"\n#include "../aout/a.h"\n',
        "ui/u.h": '#include "../transport/t.h"\n', "app/m.c": '#include "../ui/u.h"\n#include "../transport/t.h"\n', "diagnostics/x.c": '#include "../aout/a.h"\n'}
check("a clean tree passes", rc(tree(base)) == 0)
b = dict(base); b["aout/a.h"] += '#include "../ui/u.h"\n';              check("aout including ui fails", rc(tree(b)) == 1)
b = dict(base); b["decode/d.h"] += '#include "../app/m.c"\n';           check("anything including app fails", rc(tree(b)) == 1)
b = dict(base); b["platform/p.h"] += '#include "../aout/a.h"\n';        check("platform including aout fails (and it is a cycle)", rc(tree(b)) == 1)
b = dict(base); b["aout/a.h"] += '#include "../diagnostics/x.c"\n';     check("including the diagnostics leaf fails", rc(tree(b)) == 1)
b = dict(base); b["mystery/z.h"] = "";                                   check("an unknown module directory fails", rc(tree(b)) == 1)
b = dict(base); b["stream/s.h"] += '#include "../decode/d.h"\n';        check("a two-module cycle fails", rc(tree(b)) == 1)
b = dict(base); b["ui/meter_x.c"] = '#include "meter.h"\n#include "../gfx/g.h"\n#include "../cores/c.h"\n#include "../platform/mmio.h"\n'; b["ui/meter.h"] = ""; b["gfx/g.h"] = ""; b["platform/mmio.h"] = ""
check("a meter using only gfx, cores, mmio and meter.h passes", rc(tree(b)) == 0)
for bad in ("../transport/t.h", "../aout/a.h", "../platform/p.h", "../ui/u.h", "../stream/s.h"):
    b2 = dict(b); b2["ui/meter_x.c"] += '#include "%s"\n' % bad;  check("a meter including %s fails" % bad, rc(tree(b2)) == 1)
# the single recorded exception: the MP3 frame driver includes the Mera API header, and nothing else may cross that way
ex = dict(base); ex["cores/mp3_frames_core.h"] = '#include "../decode/mp3v2/mp3v2_api.h"\n'; ex["decode/mp3v2/mp3v2_api.h"] = '#include "../../cores/c.h"\n'
check("the frame driver including the Mera API header passes (recorded exception)", rc(tree(ex)) == 0)
b2 = dict(ex); b2["cores/other.h"] = '#include "../decode/mp3v2/mp3v2_api.h"\n';   check("another cores file including that header fails", rc(tree(b2)) == 1)
b2 = dict(ex); b2["decode/mp3v2/front_a.h"] = ""; b2["cores/mp3_frames_core.h"] += '#include "../decode/mp3v2/front_a.h"\n'; check("the frame driver including another decode file fails", rc(tree(b2)) == 1)
b2 = dict(ex); b2["cores/mp3_frames_core.h"] = '#include "../decode/d.h"\n';           check("the frame driver including a non-Mera decode header fails", rc(tree(b2)) == 1)
# one firmware tree (B-1312): a header outside fw2/ (the old fw/ leftovers) is refused, for a module and for a meter
o = tree({"fw/old_core.h": ""}); fw2 = o / "fw2"
for rel, body in base.items(): (fw2 / rel).parent.mkdir(parents=True, exist_ok=True); (fw2 / rel).write_text(body)
check("the outside-header tree passes before the include is added", rc(fw2) == 0)
(fw2 / "transport/t.h").write_text(base["transport/t.h"] + '#include "../../fw/old_core.h"\n'); check("a module including ../../fw/ fails", rc(fw2) == 1)
(fw2 / "transport/t.h").write_text(base["transport/t.h"]); (fw2 / "ui/meter_y.c").write_text('#include "../../fw/old_core.h"\n'); check("a meter including ../../fw/ fails", rc(fw2) == 1)
# every include is in the model (B-1314): unresolved, unreadable or non-freestanding includes and in-file externs fail; the build's -I (cores) resolves
b = dict(base); b["aout/a.h"] += '#include "nowhere.h"\n';                 check("a quoted include that does not resolve fails (no silent skip)", rc(tree(b)) == 1)
b = dict(base); b["aout/a.h"] += '#include "c.h"\n';                       check("a bare name found through the build's -I fw2/cores passes", rc(tree(b)) == 0)
b = dict(base); b["aout/x.h"] = ""; b["stream/s.h"] += '#include "x.h"\n'; check("a bare name is not guessed in another module's directory", rc(tree(b)) == 1)
b = dict(base); b["aout/a.h"] += '#include <stdio.h>\n';                   check("a hosted C header fails", rc(tree(b)) == 1)
b = dict(base); b["aout/a.h"] += '#include <stdint.h>\n';                  check("<stdint.h> passes", rc(tree(b)) == 0)
b = dict(base); b["aout/a.h"] += '#define H "../ui/u.h"\n#include H\n';   check("a macro include the checker cannot read fails", rc(tree(b)) == 1)
b = dict(base); b["aout/k.c"] = 'extern int ui_thing;\n';                  check("an extern inside a .c file fails (a hidden dependency)", rc(tree(b)) == 1)
b = dict(base); b["aout/k.c"] = 'static int f(void) { extern int ui_thing; return ui_thing; }\n'; check("an extern inside a function body fails too", rc(tree(b)) == 1)
b = dict(base); b["generated/g.h"] = '#include "../ui/u.h"\n';             check("a generated file including ui fails", rc(tree(b)) == 1)
check("the real fw2/ tree passes", subprocess.run([sys.executable, str(ROOT / "tools/check_deps.py")], capture_output=True).returncode == 0)
print("PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
