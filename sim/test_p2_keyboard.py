#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The two name keyboards (fw2/cores/keyboard_core.h): QWERTY grid and T9 keypad, by key sequences. Mutants must be caught."""
import subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:300]) if (extra and not ok) else ""))
    if not ok: fails += 1


def build(d, bug):
    exe = d / f"h{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-o", str(exe), str(ROOT / "sim/p2_keyboard_harness.c")], bug),
                       env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe


def run(exe, cmds):
    o = subprocess.run([str(exe)], input="\n".join(cmds) + "\n", capture_output=True, text=True)
    out = []
    for ln in o.stdout.splitlines():
        a, text = ln.split(" [", 1)
        ret, layout, sel, pend, shift = map(int, a.split())
        out.append({"ret": ret, "layout": layout, "sel": sel, "pend": pend, "shift": shift, "text": text[:-1]})
    return out or [{"ret": -1, "layout": -1, "sel": -1, "pend": -1, "shift": -1, "text": o.stderr[-200:]}]


def seq(keys, t=0, step=100):
    return [f"key {k} {t + i * step}" for i, k in enumerate(keys)]


def results(exe):
    r = {}
    o = run(exe, ["open 0"] + seq(["down", "press", "right", "press", "space", "press", "down", "press"]))
    r["grid: one press one character, a capital starts each word"] = o[-1]["text"] == "Qw Ws"
    o = run(exe, ["open 0"] + seq(["left", "up"]))
    r["grid: the cursor wraps at the edges"] = o[1]["sel"] == 9 and o[2]["sel"] == 39
    o = run(exe, ["open 1"] + seq(["right", "press", "press", "press"]))
    r["T9: presses on one key cycle its characters, the last one pending"] = [x["text"] for x in o[2:]] == ["A", "B", "C"] and o[-1]["pend"] == 1
    o = run(exe, ["open 1"] + seq(["right", "press", "press", "press", "press", "press"]))
    r["T9: the digit comes after the letters, then round again"] = [x["text"] for x in o[-2:]] == ["2", "A"]
    o = run(exe, ["open 1", "key right 0", "key press 100", "tick 900", "tick 1000", "key press 1100", "key press 1150"])
    r["T9: after the pause the character is applied and the next press starts a new one"] = o[3] ["pend"] == 1 and o[4]["pend"] == 0 and o[4]["ret"] == 1 and [o[5]["text"], o[6]["text"]] == ["Aa", "Ab"]
    o = run(exe, ["open 1"] + seq(["right", "press", "right", "press"]))
    r["T9: moving applies the pending character"] = o[3]["pend"] == 0 and o[-1]["text"] == "Ad"
    o = run(exe, ["open 1", "key down 0", "key press 10", "key press 20", "key press 2000"])
    r["T9: a late press without a tick does not change the applied character"] = o[-1]["text"] == "Hg"
    o = run(exe, ["open 1 Ab"] + seq(["up", "right", "press", "right", "press", "left", "left", "press", "right", "right", "press"]))
    r["T9: the bottom row types a space, deletes, and changes case"] = o[3]["text"] == "Ab " and o[5]["text"] == "Ab" and o[8]["shift"] == 1 and o[-1]["text"] == "A"
    o = run(exe, ["open 0"] + seq(["case", "case", "case"]))
    r["case cycles back to automatic"] = [x["shift"] for x in o[1:]] == [1, 2, 0]
    o = run(exe, ["open 0"] + seq(["down", "press", "press", "case", "press", "case", "press"]))
    r["case changes what is typed"] = o[-1]["text"] == "QqQq"
    o = run(exe, ["open 0 x"] + seq(["del", "del", "done", "space", "done"]))
    r["delete, then delete on nothing cancels; an empty name is not accepted"] = [x["ret"] for x in o[1:]] == [1, 3, 0, 1, 0]
    o = run(exe, ["open 0 Mix"] + seq(["space", "done"]))
    r["done drops trailing spaces"] = o[-1]["ret"] == 2 and o[-1]["text"] == "Mix"
    o = run(exe, ["open 0 " + "x" * 40, "key press 0", "key space 1", "key layout 2", "key press 3"])
    r["31 characters at most, both layouts"] = all(len(x["text"]) == 31 for x in o) and o[1]["ret"] == 0 and o[4]["ret"] == 0 and o[4]["pend"] == 0
    o = run(exe, ["open 0 Road", "key layout 0", "key layout 1"])
    r["switching layout keeps the text"] = o[1]["layout"] == 1 and o[2]["layout"] == 0 and o[2]["text"] == "Road"
    return r


with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    for name, ok in results(build(d, 0)).items(): check(name, ok)
    for bug, name in ((1, "moving does not apply the character"), (2, "the pause never applies"), (3, "a key's last character is never reached")):
        check(f"mutant {bug} ({name}) is caught", not all(results(build(d, bug)).values()))
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
