#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Run the `make test-host` recipe in parallel.

Reads the recipe lines of the `test-host` target from the Makefile and runs them on a worker pool.
A line that runs a firmware build (`build.sh`) writes shared output directories and later lines read them, so it is a barrier:
the lines between two barriers run in parallel, a build line runs alone, in recipe order. Output of a passing line is dropped; a failing line prints its output and the
run exits 1. `make test-host` stays the serial reference.

  python3 tools/run_host_tests.py [-j 8] [--only SUBSTRING]
"""
import argparse, os, re, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import toolchain
ENV = toolchain.host_env()                      # a working SDKROOT for the native compiles (the default SDK can be unusable for the linker), B-985
try: ENV.setdefault("RISCV_TOOLCHAIN_BIN", str(toolchain.riscv_bin()))     # a git worktree uses the main checkout's RISC-V toolchain
except toolchain.ToolchainError: pass
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def recipe(target="test-host"):
    lines, on = [], False
    with open(os.path.join(ROOT, "Makefile")) as f:
        for ln in f:
            if ln.startswith(target + ":"):
                on = True
                continue
            if on:
                if not ln.strip():
                    continue                    # make ignores blank lines inside a recipe (test-host has one); only a non-recipe line ends it
                if not ln.startswith("\t"):
                    break
                lines.append(ln[1:].rstrip("\n").lstrip("@"))
    return [l.replace("$(PYTHON)", sys.executable) for l in lines if l.strip()]


def run(cmd):
    t = time.time()
    p = subprocess.run(cmd, shell=True, cwd=ROOT, env=ENV, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return cmd, p.returncode, time.time() - t, p.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--only", help="run only recipe lines containing this text")
    a = ap.parse_args()
    cmds = [c for c in recipe() if not a.only or a.only in c]
    batches, cur = [], []
    for c in cmds:
        if "build.sh" in c:
            batches += [cur, [c]]; cur = []
        else:
            cur.append(c)
    batches.append(cur)
    t0, results = time.time(), []
    with ThreadPoolExecutor(a.j) as ex:
        for b in batches:
            results += list(ex.map(run, b))
    bad = [r for r in results if r[1]]
    for cmd, rc, _, out in bad:
        print(f"\n=== FAIL (rc {rc}): {cmd}\n{out[-4000:]}")
    slow = sorted(results, key=lambda r: -r[2])[:5]
    print("\nslowest:", *[f"{r[2]:.0f}s {r[0][:70]}" for r in slow], sep="\n  ")
    print(f"\n{len(results)} lines, {len(bad)} failed, {time.time() - t0:.0f}s wall (-j {a.j})")
    sys.exit(1 if bad else 0)


main()
