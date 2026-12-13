#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for tools/check_licence_headers.py (B-1305): red cases first, then green, on a throw-away git tree."""
import json, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_licence_headers as ch

fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

REG = {"holder": "alfatreze", "year": 2026, "spdx": "Apache-2.0",
       "exempt": [{"glob": "third_party/**", "origin": "third-party"}], "hold": [{"glob": "rtl/**", "reason": "fitted"}]}

def tree(files):
    d = Path(tempfile.mkdtemp())
    (d / "docs" / "legal").mkdir(parents=True)
    (d / "docs" / "legal" / "licence_registry.json").write_text(json.dumps(REG))
    for n, t in files.items():
        p = d / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t)
    subprocess.run("git init -q && git add -A", shell=True, cwd=d, check=True)
    return d

H = "// SPDX-License-Identifier: Apache-2.0\n// Copyright 2026 alfatreze\n"
P = "# SPDX-License-Identifier: Apache-2.0\n# Copyright 2026 alfatreze\n"
files = {"a.c": "int x;\n", "b.py": "#!/usr/bin/env python3\n\"\"\"doc\"\"\"\n", "c.sv": "module m; endmodule\n", "d.S": "nop\n",
         "third_party/e.c": "// Copyright 2020 Someone\nint y;\n", "rtl/f.v": "module f; endmodule\n", "g.json": "{}\n", "Makefile": "all:\n", "h.c": "// Copyright 2019 Other\nint z;\n"}
d = tree(files)
check("red: a tree with unheadered owner files fails", ch.main([], d) == 1)
check("red: exempt, held, json and foreign-notice files are not counted",
      sorted(f for f in ch.tracked(d) if ch.classify(f, ch.load(d), d)[0] == "missing") == ["Makefile", "a.c", "b.py", "c.sv", "d.S"])
check("--apply adds headers", ch.main(["--apply"], d) == 0)
check("green: the checker passes after --apply", ch.main([], d) == 0)
check("apply is idempotent", (ch.main(["--apply"], d), all((d / f).read_text().count("SPDX") == 1 for f in ("a.c", "b.py", "c.sv")))[1])
check("C header text", (d / "a.c").read_text().startswith(H))
check("python header goes after the shebang and before the docstring", (d / "b.py").read_text().split("\n")[:4] == ["#!/usr/bin/env python3", *P.split("\n")[:2], '"""doc"""'])
check("assembly uses block comments", (d / "d.S").read_text().startswith("/* SPDX-License-Identifier: Apache-2.0 */\n/* Copyright 2026 alfatreze */"))
check("Makefile uses #", (d / "Makefile").read_text().startswith(P))
check("a vendored file is untouched", (d / "third_party/e.c").read_text() == files["third_party/e.c"] and (d / "h.c").read_text() == files["h.c"])
(d / "z.c").write_text("int q;\n"); subprocess.run("git add z.c", shell=True, cwd=d, check=True)
check("red: a later new file without a header fails again", ch.main([], d) == 1)
reg = dict(REG, holder="someone else"); (d / "docs/legal/licence_registry.json").write_text(json.dumps(reg))
check("red: a different holder string is not accepted", ch.classify("a.c", ch.load(d), d)[0] != "ok")
real = ch.load()
check("the real registry holds back nothing under fw/ or fw2/ (a header there needs no fit: only src/fpga/** may wait for one)",
      not [h["glob"] for h in real.get("hold", []) if h["glob"].startswith(("fw/", "fw2/"))])
d2 = tree({})
(d2 / "docs/legal/licence_registry.json").write_text(json.dumps(real))
for n_ in ("fw/x.c", "fw2/ui/meter_y.c", "fw2/cores/z_core.h"):
    (d2 / n_).parent.mkdir(parents=True, exist_ok=True); (d2 / n_).write_text("int v;\n")
subprocess.run("git add -A", shell=True, cwd=d2, check=True)
check("red: with the real registry, fw/ and fw2/ sources without the header fail",
      ch.main([], d2) == 1 and all(ch.classify(n_, real, d2)[0] == "missing" for n_ in ("fw/x.c", "fw2/ui/meter_y.c", "fw2/cores/z_core.h")))
print("test_licence_headers: %s" % ("all passed" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
