#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/tau_compat.py reads the source of a fit's commit (the bitstream's CORE_VERSION comes from tau_soc.v AT that commit). Every fit made before the fresh-root
repository (D-L05) names a commit that only the old repository has, so git_show() falls back to the archive repositories (TAU_ARCHIVE_REPOS, default: the sibling
folder tau-alpha-old) when, and only when, this tree has no such commit. Checks, on two throwaway repositories: a commit only the archive has is read; a commit this tree
has is read from this tree and a missing path in it is NOT searched in the archive (the mp3_soc.v rename fallback relies on that error); an unknown commit names every
repository searched; the default sibling folder works with the variable unset (also from a git worktree nested in the main checkout); and a whole fit (an RBF, its manifest, an archive-only commit) gives its CORE_VERSION."""
import hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tau_compat as tc

fails = 0
def check(msg, cond):
    global fails
    print(("ok   " if cond else "FAIL ") + msg)
    fails += not cond

SOC = """`ifdef TAU_FONT_RAM
    localparam [31:0] CORE_VERSION = 32'h4D50331B;
`else
    localparam [31:0] CORE_VERSION = 32'h4D50331A;
`endif
"""
def git(repo, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    r = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()
def make_repo(path, files):
    path.mkdir(parents=True)
    git(path, "init", "-q")
    for rel, text in files.items():
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).write_text(text)
    git(path, "add", "-A"); git(path, "commit", "-q", "-m", "c")
    return git(path, "rev-parse", "--short=8", "HEAD")

with tempfile.TemporaryDirectory() as td:
    base = Path(td) / "Tau Alpha"
    new = base / "tau-alpha"; old = base / "tau-alpha-old"
    c_new = make_repo(new, {"src/fpga/core/tau_soc.v": "// new\n"})
    c_old = make_repo(old, {"src/fpga/core/tau_soc.v": SOC, "tools/append.txt": "x\n"})
    os.environ["TAU_ARCHIVE_REPOS"] = str(old)
    check("a commit only the archive has is read from the archive", tc.git_show(c_old, "src/fpga/core/tau_soc.v", new) == SOC)
    check("a commit this tree has is read from this tree", tc.git_show(c_new, "src/fpga/core/tau_soc.v", new) == "// new\n")
    try: tc.git_show(c_new, "tools/append.txt", new); err = ""
    except tc.CompatError as e: err = str(e)
    check("a missing path in a commit this tree has is an error, not searched in the archive", "git show failed" in err)
    try: tc.git_show("deadbeef", "src/fpga/core/tau_soc.v", new); err = ""
    except tc.CompatError as e: err = str(e)
    check("an unknown commit names every repository searched and the way out", str(new) in err and str(old) in err and "TAU_ARCHIVE_REPOS" in err)
    os.environ["TAU_ARCHIVE_REPOS"] = str(base / "nowhere")
    try: tc.git_show(c_old, "src/fpga/core/tau_soc.v", new); err = ""
    except tc.CompatError as e: err = str(e)
    check("an archive path that does not exist is skipped, the error is clear", "no such commit" in err)
    del os.environ["TAU_ARCHIVE_REPOS"]
    check("with the variable unset the sibling folder tau-alpha-old is searched", tc.git_show(c_old, "src/fpga/core/tau_soc.v", new) == SOC)
    wt = new / ".claude" / "worktrees" / "wt"                # a git worktree nested in the main checkout: the archive is next to the MAIN checkout, not next to the worktree
    git(new, "worktree", "add", "-q", "-b", "wtb", str(wt))
    check("from a nested worktree the default finds tau-alpha-old next to the main checkout", tc.git_show(c_old, "src/fpga/core/tau_soc.v", wt) == SOC)
    check("a commit this worktree has is still read from the worktree", tc.git_show(c_new, "src/fpga/core/tau_soc.v", wt) == "// new\n")
    # a whole fit: RBF + manifest naming the archive-only commit; the rename fallback (tau_soc.v missing, mp3_soc.v present) is the older commit's case
    c_ren = make_repo(base / "tau-alpha-old2", {"src/fpga/core/mp3_soc.v": SOC})
    rbf = Path(td) / "ap_core.rbf"; rbf.write_bytes(b"rbf bytes")
    man = {"rbf_sha256": hashlib.sha256(rbf.read_bytes()).hexdigest(), "commit": c_old, "rtl_dirty": False, "macros": ["TAU_FONT_RAM"]}
    Path(str(rbf) + ".json").write_text(json.dumps(man))
    check("a fit whose commit only the old repository has gives its CORE_VERSION (rev 27 with the font memory macro)", tc.bitstream_core_version(rbf, root=new) == "4D50331B")
    man["commit"] = c_ren; man["macros"] = []; Path(str(rbf) + ".json").write_text(json.dumps(man))
    os.environ["TAU_ARCHIVE_REPOS"] = os.pathsep.join([str(old), str(base / "tau-alpha-old2")])
    check("a fit from before the SoC file rename (mp3_soc.v) is read from the second archive repository", tc.bitstream_core_version(rbf, root=new) == "4D50331A")
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
