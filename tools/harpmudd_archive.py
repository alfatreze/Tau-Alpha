#!/usr/bin/env python3
"""Local, outside-git archive of the material removed in the break-away from HarpMudd (docs/research/HARPMUDD_FULL_BREAK_PLAN_2026-12-12.md, D-T31).

  python3 tools/harpmudd_archive.py create [--dir DIR] [--days 180]   mirror clone of this repository + a tar.gz of the paths below + SHA256SUMS + EXPIRES
  python3 tools/harpmudd_archive.py verify [--dir DIR]                 re-hash every file against SHA256SUMS
  python3 tools/harpmudd_archive.py status [--dir DIR]                 what is there and how many days are left
  python3 tools/harpmudd_archive.py purge  [--dir DIR] [--yes]         delete the archive; refuses before the EXPIRES date unless --force, and asks unless --yes

The archive is a comparison aid only: no build or test may read it. Default directory ~/Tau-Archive/harpmudd-2026-12-12/ (never inside the repository).
"""
import argparse, datetime, hashlib, shutil, subprocess, sys, tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path.home() / "Tau-Archive" / "harpmudd-2026-12-12"
PATHS = ["legacy-harpmudd", "sim/oracle", "docs/archive", "third_party/libhelix-mp3", "third_party/font/Inter-SemiBold.ttf", "third_party/font/OFL.txt"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def files(d):
    return sorted(p for p in d.rglob("*") if p.is_file() and p.name not in ("SHA256SUMS",))


def cmd_create(a):
    d = Path(a.dir).expanduser()
    if d.exists() and any(d.iterdir()):
        sys.exit(f"{d} already has files; verify or purge it first")
    d.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "clone", "--mirror", "--quiet", str(ROOT), str(d / "repo-mirror.git")], check=True)
    with tarfile.open(d / "tree.tar.gz", "w:gz") as t:
        for rel in PATHS:
            if (ROOT / rel).exists():
                t.add(ROOT / rel, arcname=rel)
            else:
                print(f"note: {rel} not in the working tree (already removed?); it is still in repo-mirror.git", file=sys.stderr)
    today = datetime.date.today()
    (d / "EXPIRES").write_text((today + datetime.timedelta(days=a.days)).isoformat() + "\n")
    (d / "README.txt").write_text(f"HarpMudd break-away archive, created {today.isoformat()} at commit {head}.\nrepo-mirror.git: bare mirror of the repository (git --git-dir repo-mirror.git log / show / blame).\ntree.tar.gz: {', '.join(PATHS)} as they were.\nEXPIRES: purge date. No build or test may read this directory. docs/research/HARPMUDD_FULL_BREAK_PLAN_2026-12-12.md, D-T31.\n")
    (d / "SHA256SUMS").write_text("".join(f"{sha(p)}  {p.relative_to(d)}\n" for p in files(d)))
    print(f"archive created: {d}  (expires {(today + datetime.timedelta(days=a.days)).isoformat()}, commit {head[:8]})")


def cmd_verify(a):
    d = Path(a.dir).expanduser()
    bad = 0
    for line in (d / "SHA256SUMS").read_text().splitlines():
        h, name = line.split("  ", 1)
        if not (d / name).is_file() or sha(d / name) != h:
            print("MISMATCH", name); bad += 1
    print("verify:", "FAILED" if bad else "ok", f"({bad} bad)")
    sys.exit(1 if bad else 0)


def cmd_status(a):
    d = Path(a.dir).expanduser()
    if not d.exists():
        sys.exit(f"no archive at {d}")
    exp = datetime.date.fromisoformat((d / "EXPIRES").read_text().strip())
    size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
    print(f"{d}: {size/1e6:.1f} MB, expires {exp.isoformat()} ({(exp - datetime.date.today()).days} days left)")


def cmd_purge(a):
    d = Path(a.dir).expanduser()
    exp = datetime.date.fromisoformat((d / "EXPIRES").read_text().strip())
    if datetime.date.today() < exp and not a.force:
        sys.exit(f"refusing: not expired until {exp.isoformat()} (use --force only on the owner's instruction)")
    if not a.yes and input(f"delete {d}? type yes: ").strip() != "yes":
        sys.exit("not deleted")
    shutil.rmtree(d); print("purged", d)


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sp = ap.add_subparsers(dest="c", required=True)
for n, f in (("create", cmd_create), ("verify", cmd_verify), ("status", cmd_status), ("purge", cmd_purge)):
    s = sp.add_parser(n); s.add_argument("--dir", default=str(DEFAULT)); s.set_defaults(f=f)
    if n == "create": s.add_argument("--days", type=int, default=180)
    if n == "purge": s.add_argument("--yes", action="store_true"); s.add_argument("--force", action="store_true")
a = ap.parse_args(); a.f(a)
