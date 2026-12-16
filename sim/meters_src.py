# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The meter host's sources (fw2/ui/meters.c and the parts it includes, fw2/ui/meters_internal.h) as ONE editable text, for the host tests that copy the
module into a scratch tree and mutate it: `a in src`, `src.replace(a, b[, count])` (in file order, like str.replace over the parts), `src.drop_lines(marker)` and `src.write(ui_dir)`."""
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PARTS = ("meters_internal.h", "meters.c", "meters_registry.c", "meters_presets.c", "meters_select.c", "meters_packs.c", "meters_builtin.c", "meters_tick.c")


class Sources:
    def __init__(self):
        self.files = {n: (ROOT / "fw2/ui" / n).read_text() for n in PARTS}

    def __contains__(self, a):
        return any(a in t for t in self.files.values())

    def text(self):
        return "".join(self.files.values())

    def replace(self, a, b, count=-1):
        for n, t in self.files.items():
            if count == 0: break
            k = t.count(a) if count < 0 else min(count, t.count(a))
            if k:
                self.files[n] = t.replace(a, b, k); count = count - k if count > 0 else count
        return self

    def drop_lines(self, marker):
        """every line that contains `marker` removed; returns how many"""
        n = 0
        for k, t in self.files.items():
            keep = [l for l in t.splitlines(True) if marker not in l]; n += len(t.splitlines(True)) - len(keep); self.files[k] = "".join(keep)
        return n

    def write(self, ui_dir):
        for n, t in self.files.items(): (Path(ui_dir) / n).write_text(t)


def load():
    return Sources()
