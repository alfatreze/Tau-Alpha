#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tau-compat.json: the compatibility manifest Tau Omega reads for each GitHub release (schema 2).

Schema 2 = schema 1 plus packages[].layout (RELEASE_SYSTEM_SPEC section 11): every file the release expects on a card and
what an installer may do with it (owned / shared / generated / user / obsolete). The JSON Schema is
docs/schemas/tau-compat.schema.json; `check-card` checks a card (or an unpacked install) against the manifest.

Spec: docs/specs/features/build-release/RELEASE_SYSTEM_SPEC.md section 10 (Tau Omega's request). One extra release asset next to the zips and
SHA256SUMS.txt; the zips themselves are unchanged. Every field is derived, never typed:

  release, prerelease       --release, refused unless CHANGELOG.md has that heading and core.json carries its X.Y.Z
  date_release, packages[]  the zips: core.json, bitstream.rbf_r, Assets/*/common/tau.rom and tau-cold.bin, ROM markers
  bitstream_core_version    the RBF's fit manifest (<rbf>.json, B-653) evaluated through the CORE_VERSION ifdefs in
                            src/fpga/core/tau_soc.v (not the first literal), or --bitstream-version for an RBF without one;
                            the RBF must be the one in the zips and every ROM must accept the value
  library_index_version     tools/tau_library.py VERSION (the index version Tau Omega and every library without cue tracks or chapters writes), checked against fw2/cores/library_core.h LIB_VERSION_MAX (the newest the firmware reads; version 2 adds cue tracks and chapters, MEDIA_LIBRARY_0.4_SPEC.md section 17)
  assets_sections           every as_find(..., "XXXX") / assets_section("XXXX", ...) Player 2 does (fw2/)
  assets_read_limit_bytes   AS_MAX_FILE in fw2/cores/assets_core.h
  report_tags_max           the last SR_T_* tag in fw2/cores/suite_core.h
  persist_layout            SF_LAYOUT_VERSION in fw2/cores/settings_core.h: the version of the persisted-settings layout this release writes
                            (a file of the legacy layout has none, see tools/persist_layout.py); Omega must read it to decode or edit settings
  packs_abi                 MTR_PACK_ABI_MAJOR in fw2/cores/meter_pack_core.h: the ABI of the meter pack bundle (tau-packs.bin); a tool that
                            only leaves the file alone does not need it
  packs_abi_minor           MTR_PACK_ABI_MINOR in fw2/cores/meter_pack_core.h: the minor of the host table (a meter that needs a higher minor is refused by this firmware, EXTERNAL_METERS_SPEC.md section 6)
  persist_ids_changed       persisted interact.json ids whose name/type/default/range changed or that were removed, against
                            the previous release's zip of the same core (--previous)
  min_omega                 tools/omega_compat.json (a reviewed judgement, not typed at release time)
  notes                     lines "- Omega: ..." in the release's CHANGELOG section

The tree-derived fields (library, assets, tags) describe the firmware built from this tree, so build and verify must run on
the tree the release was built from (make_release.py does both in one run).

  python3 tools/tau_compat.py build  --release v0.6.0-alpha.5 --zip A.zip --zip B.zip --previous OLD_A.zip --previous OLD_B.zip --rbf RAW.rbf -o tau-compat.json
  python3 tools/tau_compat.py verify tau-compat.json --zip A.zip --zip B.zip --previous ... --rbf RAW.rbf
  python3 tools/tau_compat.py check-card tau-compat.json CARD_DIR [--core alfatreze.TAU]
"""
import argparse
import hashlib
import os
import subprocess
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from check_fw_bitstream_pair import rom_accepts, rom_needs  # noqa: E402  (the pairing gate's own marker readers)
import fit_manifest  # noqa: E402  (B-653: FEATURES, macros_of)
import tau_version  # noqa: E402  (the ROM's stamped full version)
from tau_layout import BUILD_BOUND, CORE_SPECIFIC, PREDECESSORS, REPLACES, slot_dir  # noqa: E402  (H4, channels)

SCHEMA = 2
SCHEMA_FILE = ROOT / "docs/schemas/tau-compat.schema.json"
REGISTRY_FILE = ROOT / "tools/persist_registry.json"
MONTHS = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"), 1)}
ROLES = ("owned", "shared", "generated", "user", "obsolete")
REV = bytes(int(f"{x:08b}"[::-1], 2) for x in range(256))


class CompatError(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- bitstream CORE_VERSION

def selecting_macros(soc_text=None):
    """The macros whose `ifdef/`elsif chains enclose a CORE_VERSION localparam (today TAU_CLK66, TAU_RAM_192K)."""
    text = soc_text if soc_text is not None else (ROOT / "src/fpga/core/tau_soc.v").read_text()
    stack, names = [], set()
    for line in text.splitlines():
        m = re.match(r"\s*`(ifdef|ifndef|elsif|else|endif)\b\s*(\w*)", line)
        if m:
            kw, name = m.groups()
            if kw in ("ifdef", "ifndef"):
                stack.append([name])
            elif kw == "elsif":
                stack[-1].append(name)
            elif kw == "endif":
                stack.pop()
            continue
        if re.search(r"localparam\s*\[31:0\]\s*CORE_VERSION\b", line):
            names |= {n for chain in stack for n in chain}
    return sorted(names)


def core_version_for_macros(macros, soc_text=None):
    """Evaluate the `ifdef/`elsif/`else/`endif around `localparam ... CORE_VERSION` for this set of defined macros."""
    text = soc_text if soc_text is not None else (ROOT / "src/fpga/core/tau_soc.v").read_text()
    defined = set(macros)
    stack, found = [], []          # stack of [parent_active, branch_taken, active]
    active = True
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"`(ifdef|ifndef|elsif|else|endif)\b\s*(\w*)", s)
        if m:
            kw, name = m.groups()
            if kw in ("ifdef", "ifndef"):
                cond = (name in defined) == (kw == "ifdef")
                stack.append([active, cond, active and cond])
            elif kw == "elsif":
                top = stack[-1]
                cond = (not top[1]) and name in defined
                top[1] |= cond
                top[2] = top[0] and cond
            elif kw == "else":
                top = stack[-1]
                top[2] = top[0] and not top[1]
                top[1] = True
            else:
                stack.pop()
            active = stack[-1][2] if stack else True
            continue
        v = re.search(r"localparam\s*\[31:0\]\s*CORE_VERSION\s*=\s*32'h([0-9A-Fa-f]{8})", s)
        if v and active:
            found.append(v.group(1).upper())
    if len(found) != 1:
        raise CompatError(f"CORE_VERSION resolves to {found or 'nothing'} for macros {sorted(defined)}")
    return found[0]


def _has_commit(repo, commit):
    return subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=repo, capture_output=True).returncode == 0


def archive_repos(root=ROOT):
    """The repositories that may hold a commit this tree does not: a fit manifest records the commit the fit was built from, and every fit made
    before the fresh-root repository (D-L05) names a commit that exists only in the old one. TAU_ARCHIVE_REPOS (paths separated by the OS path
    separator) replaces the default: a sibling folder `tau-alpha-old` of the tree, or of the main checkout when the tree is a git worktree."""
    env = os.environ.get("TAU_ARCHIVE_REPOS")
    if env:
        cand = [Path(x) for x in env.split(os.pathsep) if x]
    else:                                                    # next to this tree, and next to the main checkout when this tree is a git worktree (.claude/worktrees/NAME)
        cand = [Path(root).resolve().parent / "tau-alpha-old"]
        g = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root, capture_output=True, text=True)
        if g.returncode == 0 and g.stdout.strip():
            cand.append(Path(g.stdout.strip()).parent.parent / "tau-alpha-old")
    out = []
    for c in cand:
        if c.is_dir() and c.resolve() not in [o.resolve() for o in out]:
            out.append(c)
    return out


def git_show(commit, path, root=ROOT):
    """The text of `path` at `commit`. The commit is looked up in this tree first; only when this tree has no such commit are the archive
    repositories searched (never for a missing path in a commit that exists, so the caller's rename fallbacks still work)."""
    repos = [root] if _has_commit(root, commit) else [r for r in archive_repos(root) if _has_commit(r, commit)]
    if not repos:
        searched = ", ".join(str(r) for r in [root] + archive_repos(root))
        raise CompatError(f"cannot read {path} at commit {commit}: no such commit in {searched} (an old fit names a commit of the previous repository: "
                          "set TAU_ARCHIVE_REPOS to a clone that has it, or pass --bitstream-version)")
    r = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=repos[0], capture_output=True, text=True)
    if r.returncode != 0:
        raise CompatError(f"cannot read {path} at commit {commit} (git show failed: {r.stderr.strip()[:120]})")
    return r.stdout


def fit_manifest_of(rbf):
    man = Path(str(rbf) + ".json")
    if not man.is_file():
        return None
    j = json.loads(man.read_text())
    if j.get("rbf_sha256") != sha(Path(rbf).read_bytes()):
        raise CompatError(f"{man.name} describes a different RBF (rbf_sha256 mismatch)")
    return j


def zero_defined(bundle_text, soc_text):
    """CORE_VERSION-selecting macros a fit bundle writes as NAME=0."""
    return [n for n in selecting_macros(soc_text) if re.search(rf'VERILOG_MACRO\s+"?{n}\s*=\s*0\b', bundle_text)]


def bitstream_core_version(rbf=None, override=None, root=ROOT):
    """CORE_VERSION of the bitstream: from its fit manifest (the macros it was built with), evaluated against tau_soc.v AT THE
    COMMIT THE FIT WAS BUILT FROM (review H3), never today's tree. Refuses a fit built from a dirty RTL tree (its tau_soc.v is
    unknown) and a fit bundle that writes a CORE_VERSION-selecting macro as NAME=0 (Verilog `ifdef sees it as defined, our
    tooling as off). --bitstream-version overrides all of this for an RBF without a usable manifest."""
    if override:
        if not re.fullmatch(r"[0-9A-Fa-f]{8}", override):
            raise CompatError(f"--bitstream-version must be 8 hex digits: {override!r}")
        return override.upper()
    if rbf is None:
        raise CompatError("need --rbf (with its fit manifest <rbf>.json) or --bitstream-version")
    j = fit_manifest_of(rbf)
    if j is None:
        raise CompatError(f"{rbf} has no fit manifest {Path(str(rbf) + '.json').name} (fits collected before B-653): pass --bitstream-version explicitly")
    if j.get("rtl_dirty"):
        raise CompatError(f"the fit of {Path(rbf).name} was built from a dirty RTL tree (rtl_dirty): its tau_soc.v is unknown; pass --bitstream-version explicitly")
    commit = j.get("commit")
    if not commit:
        raise CompatError(f"the fit manifest of {Path(rbf).name} has no commit: pass --bitstream-version explicitly")
    try:   # the SoC file was called mp3_soc.v until the Talos 2 T2 rename (D-T02): a fit built from an older commit has the old name
        soc = git_show(commit, "src/fpga/core/tau_soc.v", root)
    except CompatError:
        soc = git_show(commit, "src/fpga/core/mp3_soc.v", root)
    if j.get("append"):
        bundle = git_show(commit, j["append"], root)
        zero = zero_defined(bundle, soc)
        if zero:
            raise CompatError(f"{j['append']} defines {zero} as =0: Verilog `ifdef treats that as defined, the fit manifest as off; remove the line")
    return core_version_for_macros(j["macros"], soc)


def bitstream_features(rbf=None):
    """The firmware-visible features (fit_manifest.FEATURES names) the bitstream was built with, or None without a manifest."""
    j = fit_manifest_of(rbf) if rbf is not None else None
    if j is None:
        return None
    return sorted(f for f, macro in fit_manifest.FEATURES.items() if macro in set(j["macros"]))


def source_state(root=ROOT):
    """The commit the tree-derived fields come from, and whether the tree differs from it (dist/ and release/ excluded: a release
    rebuilds dist/ on purpose)."""
    c = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True)
    d = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)dist", ":(exclude)release"],
                       cwd=root, capture_output=True, text=True)
    if c.returncode != 0 or d.returncode != 0:
        raise CompatError("cannot read the git state of the tree")
    return {"commit": c.stdout.strip(), "dirty": bool(d.stdout.strip())}


# ---------------------------------------------------------------- facts from the firmware tree

def tree_facts(root=ROOT):
    fw = root / "fw2" / "cores"
    lib = re.search(r"#define\s+LIB_VERSION_MAX\s+(\d+)u", (fw / "library_core.h").read_text())
    tl = re.search(r"^VERSION = (\d+)", (root / "tools/tau_library.py").read_text(), re.M)
    if not lib or not tl:
        raise CompatError("cannot find the library index version in fw2/cores/library_core.h or tools/tau_library.py")
    if int(lib.group(1)) < int(tl.group(1)):
        raise CompatError(f"firmware reads index version <= {lib.group(1)} but tools/tau_library.py writes {tl.group(1)}")
    sections = set()
    # Player 2 looks the sections up with as_find() (theme_file.c) or assets_section() (main_player.c); the old player's as_find calls (fw/*.inc, retired by D-T20) gave the same three
    for p in sorted(list((root / "fw2").rglob("*.c")) + list((root / "fw2").rglob("*.h")) + list(fw.glob("*.h"))):
        sections |= set(re.findall(r'(?:as_find|assets_section)\([^;]*?"([A-Z0-9]{4})"', p.read_text(errors="replace")))
    mx = re.search(r"#define\s+AS_MAX_FILE\s+(0x[0-9A-Fa-f]+|\d+)u?", (fw / "assets_core.h").read_text())
    enum = re.search(r"enum\s*\{\s*(SR_T_BUILD\s*=\s*1\s*,[^}]*)\}", (fw / "suite_core.h").read_text())
    if not sections or not mx or not enum:
        raise CompatError("cannot read assets sections (fw2/), AS_MAX_FILE or the SR_T_* enum (fw/)")
    tag, last = 0, 0
    for item in [x.strip() for x in enum.group(1).split(",") if x.strip()]:
        n, _, val = item.partition("=")
        tag = int(val.strip(), 0) if val.strip() else tag + 1
        last = max(last, tag)
    sv = re.search(r"#define\s+SF_LAYOUT_VERSION\s+(\d+)u", (root / "fw2/cores/settings_core.h").read_text())
    pa = re.search(r"#define\s+MTR_PACK_ABI_MAJOR\s+(\d+)u", (root / "fw2/cores/meter_pack_core.h").read_text())
    pm = re.search(r"#define\s+MTR_PACK_ABI_MINOR\s+(\d+)u", (root / "fw2/cores/meter_pack_core.h").read_text())
    if not sv or not pa or not pm:
        raise CompatError("cannot read SF_LAYOUT_VERSION (fw2/cores/settings_core.h) or MTR_PACK_ABI_MAJOR / MTR_PACK_ABI_MINOR (fw2/cores/meter_pack_core.h)")
    return {"library_index_version": int(tl.group(1)), "library_index_reads": int(lib.group(1)), "assets_sections": sorted(sections),
            "assets_read_limit_bytes": int(mx.group(1), 0), "report_tags_max": last,
            "persist_layout": int(sv.group(1)), "packs_abi": int(pa.group(1)), "packs_abi_minor": int(pm.group(1))}


# ---------------------------------------------------------------- facts from the zips

def read_zip(path):
    path = Path(path)
    raw = path.read_bytes()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        cores = [n for n in names if re.fullmatch(r"Cores/[^/]+/core\.json", n)]
        if len(cores) != 1:
            raise CompatError(f"{path.name}: expected one Cores/*/core.json, found {len(cores)}")
        folder = cores[0].split("/")[1]
        meta = json.loads(z.read(cores[0]))["core"]["metadata"]
        if f"{meta['author']}.{meta['shortname']}" != folder:
            raise CompatError(f"{path.name}: core folder {folder} does not match author.shortname")

        def one(pattern, what):
            hits = [n for n in names if re.fullmatch(pattern, n)]
            if len(hits) > 1:                      # a core-specific copy wins; layout() then refuses the stray common/ one by name
                hits = [n for n in hits if f"/{folder}/" in n] or hits
            if len(hits) != 1:
                raise CompatError(f"{path.name}: expected one {what}, found {len(hits)}")
            return z.read(hits[0])
        bit = one(rf"Cores/{re.escape(folder)}/bitstream\.rbf_r", "bitstream.rbf_r")
        where = rf"Assets/[^/]+/(?:{re.escape(folder)}|common)"            # core-specific (H4), or common/ in packages made before
        rom = one(where + r"/tau\.rom", "tau.rom")
        cold = one(where + r"/tau-cold\.bin", "tau-cold.bin")
        inter = json.loads(z.read(f"Cores/{folder}/interact.json"))
        data = json.loads(z.read(f"Cores/{folder}/data.json"))
        files = {n: sha(z.read(n)) for n in names if not n.endswith("/")}
    acc, need = rom_accepts(rom), rom_needs(rom)
    if acc is None:
        raise CompatError(f"{path.name}: tau.rom has no TAUFWPAIR marker (built before B-582): cannot vouch for it")
    return {"zip": path.name, "zip_sha256": sha(raw), "core_id": folder, "version": meta["version"],
            "date_release": meta["date_release"], "bitstream": bit, "rom_sha256": sha(rom), "cold_sha256": sha(cold),
            "rom_accepts": acc, "rom_needs": need or [], "interact": inter, "rom_version": tau_version.read(rom),
            "data": data, "files": files, "platform": (meta.get("platform_ids") or [""])[0],
            "platforms": meta.get("platform_ids") or [""]}


def persisted(interact):
    out = {}
    for v in interact["interact"].get("variables", []):
        if not v.get("persist"):
            continue
        g = v.get("graphical", {})
        out[int(str(v["id"]), 0)] = (v.get("name"), v.get("type"), v.get("defaultval"), g.get("min"), g.get("max"))
    return out


def persist_ids_changed(pkgs, previous, registry=None, previous_release=None):
    """Ids whose interact.json entry changed or vanished against the previous release's zip of the same core, plus every id the
    packages persist whose registry meaning is newer than the previous release (H2: meaning changes interact.json cannot show)."""
    prev = {}
    for p in previous:
        r = read_zip(p)
        prev[r["core_id"]] = persisted(r["interact"])
    changed = set()
    for p in pkgs:
        key = next((k for k in [p["core_id"]] + PREDECESSORS.get(p["core_id"], []) if k in prev), None)
        if key is None:
            raise CompatError(f"no --previous zip for {p['core_id']} (pass the last release's zip, or --no-previous for the first compat file)")
        old, new = prev[key], persisted(p["interact"])
        changed |= {i for i in old if new.get(i) != old[i]}
        if registry is not None and previous_release is not None:
            changed |= {i for i in new if i in registry and tag_key(registry[i]["since"]) > tag_key(previous_release)}
    return sorted(changed)


# ---------------------------------------------------------------- schema 2: the card layout of each package

def settings_file_version(root=ROOT):
    """The version of the meter-settings save file this firmware reads and writes: MF_VERSION in fw2/cores/mset_file_core.h (docs/specs/features/meters/METER_SAVE_FILE_SPEC.md section 4)."""
    m = re.search(r"#define\s+MF_VERSION\s+(\d+)u", (root / "fw2/cores/mset_file_core.h").read_text())
    if not m:
        raise CompatError("cannot read MF_VERSION (fw2/cores/mset_file_core.h)")
    return int(m.group(1))


SETTINGS_FILE_BYTES = 8192


def has_settings_file(layouts):
    """True when any package's layout lists the meter-settings file (the release then states requires_omega.meter_settings_version)"""
    return any(e["path"].endswith("/tau-meter-settings.bin") for lay in layouts for e in lay)


def firmware_formats(root=ROOT):
    """Format names and the versions this firmware reads, from the firmware's own checks."""
    fw = root / "fw2" / "cores"
    taua = re.search(r"bytes_ld16le_v\(b \+ 4\) != (\d+)u\) return AS_E_VERSION", (fw / "assets_core.h").read_text())
    tail = re.search(r'static const char tail\[\] = "([^"]+)"', (root / "fw2/stream/library.c").read_text())
    if not taua or not tail:
        raise CompatError("cannot read the TAUA version check (fw2/cores/assets_core.h) or the cover file name (fw2/stream/library.c)")
    t = tree_facts(root)
    nm = re.search(r"bytes_ld16le_v\(win \+ 4\) > (\d+)u\) return NAMES_E_HDR", (root / "fw2/cores/names_core.h").read_text())
    if not nm:
        raise CompatError("cannot read the name sidecar version check (fw2/cores/names_core.h)")
    return {"tau-names.bin": {"name": "tau-names", "version": int(nm.group(1))}, "tau-names.json": {"name": "tau-names-manifest", "version": 1},
            "tau-library.tdb": {"name": "tau-library", "version": t["library_index_reads"]},     # the newest index the firmware READS (a cue or chapters index is v2); library_index_version is what Omega writes
            "tau-assets.bin": {"name": "TAUA", "version": int(taua.group(1)), "sections": t["assets_sections"],
                               "max_bytes": t["assets_read_limit_bytes"], "preserve_unknown_sections": True},
            "tau-meters.bin": {"name": "TPKB", "version": 2, "max_bytes": 4456448, "preserve_unknown_sections": False},      # the user's meter bin (data slot 10): a v2 bin, never shipped, written by Tau Omega (the firmware reads v2 only)
            "tau-meter-settings.bin": {"name": "TMSF", "version": settings_file_version(root), "bytes": SETTINGS_FILE_BYTES},   # the Pocket writes it at Quit (data slot 11): Omega may read it, must never overwrite it
            "cover": {"name": "TIM1", "version": 1, "tail": tail.group(1)}}


# Files a data slot names that are NOT shipped in the zip, and what they are. A slot filename missing from both the zip and
# this table stops the release: someone added a slot and must say who makes the file.
NOT_SHIPPED = {"tau-library.tdb": "generated", "tau-assets.bin": "user", "tau-meters.bin": "user"}
# Generated files in the media root that have NO data slot (the firmware opens tau-names.bin by path, like the cover and the skip list): the name sidecar of docs/specs/features/library/NAME_SIDECAR_SPEC.md.
GENERATED_NO_SLOT = ("tau-names.bin", "tau-names.json")
# The files of nonvolatile data slots (the Pocket writes them back at Quit, so they are the USER's state, the one thing an update must never overwrite): they live in Saves/<platform>/<core>/ (parameter bit 1)
# or Saves/<platform>/common/. A zip may ship ONE zeroed seed so the first boot has a file to load (the Pocket only writes back a slot it loaded: docs/specs/features/meters/METER_SAVE_FILE_SPEC.md); an installer creates it
# when missing and leaves an existing one alone (role "user", "seed" true). tau-save-probe.bin is the S1 spike's 8 KB probe file; tau-meter-settings.bin is the release file (format v1 of the same spec).
# tau-slot-probe.bin: the 128 KiB slot test of 0.9 (tools/decode_slot_probe.py), a DEV-only file. tau-user.bin: the 0.9 user-state file (favorites; format v1, tools/user_state.py).
SAVE_FILES = ("tau-save-probe.bin", "tau-meter-settings.bin", "tau-slot-probe.bin", "tau-user.bin")
# Slots opened by name at run time (no filename), by extension set.
BY_EXTENSION = {("flac", "mp3"): "media", ("timg",): "cover"}


def layout(pkg, root=ROOT, obsolete=()):
    core, plat, fmts = pkg["core_id"], pkg["platform"], firmware_formats(root)
    slots = pkg["data"]["data"]["data_slots"]
    by_name = {sl["filename"]: sl for sl in slots if sl.get("filename")}
    common = f"Assets/{plat}/common/"
    mine = f"Assets/{plat}/{core}/"
    out = []
    for sl in slots:                                   # H4: a slot whose file ships in the zip is build-bound: it must be core-specific
        if sl.get("filename") in BUILD_BOUND and not int(str(sl.get("parameters", "0")), 16) & CORE_SPECIFIC:
            raise CompatError(f"{pkg['zip']}: data slot {sl['id']} ({sl['filename']}) is build-bound but not core-specific: set parameter bit 1 "
                              "(two cores on one platform would load each other's firmware)")
    saves = f"Saves/{plat}/{core}/"
    for path, h in sorted(pkg["files"].items()):
        if path in ("LICENSE", "NOTICE.md"):            # the Apache-2.0 licence and notices at the zip root (D-L03): documents, never installed to the card
            continue
        if path.startswith("Saves/"):
            fn = path.rsplit("/", 1)[-1]
            sl = by_name.get(fn)
            if not (path.startswith(saves) and fn in SAVE_FILES and sl and sl.get("nonvolatile")):
                raise CompatError(f"{pkg['zip']}: ships {path}: only the seed file of a nonvolatile data slot may ship under Saves/<platform>/<core>/ ({', '.join(SAVE_FILES)})")
            out.append({"path": path, "role": "user", "sha256": h, "slot": sl["id"], "required": False, "seed": True})      # created when missing, never overwritten
            continue
        if path.startswith(common) and path[len(common):] in BUILD_BOUND:
            raise CompatError(f"{pkg['zip']}: ships {path} in the platform-wide common/ folder; build-bound files go in {mine} (tools/tau_layout.py)")
        if path.startswith(mine) and path[len(mine):] in by_name:
            role, slot = "owned", by_name[path[len(mine):]]
        elif path.startswith((f"Cores/{core}/", mine)):
            role, slot = "owned", None
        elif path.startswith(common) and path[len(common):] in GENERATED_NO_SLOT:
            raise CompatError(f"{pkg['zip']}: ships {path}, which is generated data (the name sidecar of the user's own library): installing it would overwrite the user's copy")
        elif path.startswith(common) and path[len(common):] in NOT_SHIPPED:
            raise CompatError(f"{pkg['zip']}: ships {path}, which is {NOT_SHIPPED[path[len(common):]]} data: installing it would overwrite the user's copy")
        elif path.startswith(common) and path[len(common):] in by_name:
            role, slot = "owned", by_name[path[len(common):]]
        elif path.startswith("Platforms/"):
            role, slot = "shared", None
        elif any(path.startswith(f"Assets/{p}/common/tau-lang-") for p in (pkg.get("platforms") or [plat])):    # the menu languages and their font licence: the player runs in English without them
            role, slot = "shared", None
        elif any(path.startswith(f"Assets/{p}/common/tau-presets/") for p in (pkg.get("platforms") or [plat])):    # the factory meter presets (B-982): seeded when missing, a user's edited copy is only a warning (Tau Omega writes the user's). A Preview core keeps them in TAU's common/ (its media platform, the last of platform_ids), not under its own platform (P2.6: the Preview release failed here)
            role, slot = "shared", None
        else:
            raise CompatError(f"{pkg['zip']}: {path} has no layout role (not the core's folders, not a data-slot file, not Platforms/)")
        e = {"path": path, "role": role, "sha256": h, "slot": slot["id"] if slot else None,
             "required": (slot is None and "/common/tau-presets/" not in path and "/common/tau-lang-" not in path) or bool(slot and slot.get("required"))}      # a file with no data slot (core.json, data.json, the bitstream...) is essential; only a data-slot file the core can run without (tau-cold.bin, tau-loading.bin, tau-packs.bin) is optional (R-011, B-876)
        out.append(e)
    shipped = {e["path"] for e in out}
    # Where each slot's file lives on the card: parameter bit 1 (core folder) and bits [25:24] (which of platform_ids). Dev builds read
    # the library index and tau-assets.bin from TAU's common/ (B-673 option a), so the media and covers live there as well.
    platforms = pkg.get("platforms") or [plat]
    where = {sl["id"]: str(slot_dir("", sl, platforms, core)).lstrip("/").replace("\\", "/") + "/" for sl in slots}
    lib = next((sl for sl in slots if sl.get("filename") == "tau-library.tdb"), None)
    media = where[lib["id"]] if lib else common
    for sl in slots:
        fn = sl.get("filename")
        if fn and sl.get("nonvolatile"):                   # a save slot: its file is the user's, in Saves/ (not Assets/); a shipped seed was added above
            sp = where[sl["id"]].replace("Assets/", "Saves/", 1) + fn
            if fn not in SAVE_FILES:
                raise CompatError(f"{pkg['zip']}: nonvolatile data slot {sl['id']} names {fn}, which is not in tau_compat.SAVE_FILES")
            if not int(str(sl.get("parameters", "0")), 16) & CORE_SPECIFIC:
                raise CompatError(f"{pkg['zip']}: nonvolatile data slot {sl['id']} ({fn}) must be core-specific (parameter bit 1): each core keeps its own save file")
            if sl.get("deferload") or int(str(sl.get("parameters", "0")), 16) & 4:
                raise CompatError(f"{pkg['zip']}: nonvolatile data slot {sl['id']} ({fn}) must not be deferload and must not take another slot's file name (parameter bit 2)")
            if sp not in shipped:
                out.append({"path": sp, "role": "user", "slot": sl["id"], "required": False, "seed": False, **({"format": dict(fmts[fn])} if fn in fmts else {})})
            continue
        if fn:
            if common + fn in shipped or mine + fn in shipped:
                continue
            if fn not in NOT_SHIPPED:
                raise CompatError(f"{pkg['zip']}: data slot {sl['id']} names {fn}, which is neither shipped nor in tau_compat.NOT_SHIPPED")
            fmt = dict(fmts[fn])
            if fmt["name"] == "tau-library":
                fmt["root"] = "/" + where[sl["id"]]               # review M8: the absolute root the index must embed (B-136)
            out.append({"path": where[sl["id"]] + fn, "role": NOT_SHIPPED[fn], "slot": sl["id"], "required": bool(sl.get("required")),
                        "format": fmt})
        else:
            kind = BY_EXTENSION.get(tuple(sorted(sl.get("extensions", []))))
            if kind == "media":
                out.append({"path": media + "**/*.{" + ",".join(sorted(sl["extensions"])) + "}", "pattern": True, "role": "user",
                            "slot": sl["id"], "required": False})
            elif kind == "cover":
                f = dict(fmts["cover"]); tail = f.pop("tail")
                out.append({"path": media + "**/" + tail, "pattern": True, "role": "generated", "slot": sl["id"],
                            "required": False, "format": f})
            else:
                raise CompatError(f"{pkg['zip']}: data slot {sl['id']} has no filename and extensions {sl.get('extensions')} that tau_compat.BY_EXTENSION does not know")
    for fn in GENERATED_NO_SLOT:                           # the name sidecar (B-1009): generated beside the index, optional (the firmware shows the index text without it), never shipped
        out.append({"path": media + fn, "role": "generated", "slot": None, "required": False, "format": dict(fmts[fn])})
    out.append({"path": f"Settings/{core}/Interact/interact_persist.json", "role": "user", "slot": None, "required": False,
                "format": {"name": "interact_persist", "version": 1}})
    for ob in obsolete:
        if ob["core_id"] != core:
            continue
        path = ob["path"]
        if any(e["path"] == path for e in out):
            raise CompatError(f"{path} is listed as obsolete but this release still ships or uses it")
        out.append({"path": path, "role": "obsolete", "slot": None, "required": False})
    return sorted(out, key=lambda e: (e["path"], e["role"]))


# ---------------------------------------------------------------- the published JSON Schema (a minimal checker, no dependency)

def schema_errors(doc, schema=None, at="$"):
    """Checks the subset of JSON Schema the published file uses: type, const, enum, pattern, minimum, required, properties,
    additionalProperties (bool), items, oneOf-free. Unknown keys in an object are allowed unless additionalProperties is false."""
    schema = schema if schema is not None else json.loads(SCHEMA_FILE.read_text())
    errs = []
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    t = schema.get("type")
    if t:
        ok = any((isinstance(doc, int) and not isinstance(doc, bool)) if x == "integer" else isinstance(doc, types[x])
                 for x in (t if isinstance(t, list) else [t]))
        if not ok:
            return [f"{at}: expected {t}, got {type(doc).__name__}"]
    if "const" in schema and doc != schema["const"]:
        errs.append(f"{at}: must be {schema['const']!r}")
    if "enum" in schema and doc not in schema["enum"]:
        errs.append(f"{at}: {doc!r} not in {schema['enum']}")
    if "pattern" in schema and isinstance(doc, str) and not re.search(schema["pattern"], doc):
        errs.append(f"{at}: {doc!r} does not match {schema['pattern']}")
    if "minimum" in schema and isinstance(doc, int) and doc < schema["minimum"]:
        errs.append(f"{at}: below {schema['minimum']}")
    if isinstance(doc, dict):
        for k in schema.get("required", []):
            if k not in doc:
                errs.append(f"{at}: missing {k}")
        props = schema.get("properties", {})
        for k, v in doc.items():
            if k in props:
                errs += schema_errors(v, props[k], f"{at}.{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{at}: unexpected key {k}")
    if isinstance(doc, list) and "items" in schema:
        for i, v in enumerate(doc):
            errs += schema_errors(v, schema["items"], f"{at}[{i}]")
    return errs


# ---------------------------------------------------------------- check a card (or an unpacked install) against the manifest

def _format_ok(path, fmt):
    b = Path(path).read_bytes()
    n = fmt["name"]
    if n == "tau-library":
        if len(b) < 8 or b[:4] != (0x42494C54).to_bytes(4, "little"):
            return "not a Tau library index (magic)"
        if int.from_bytes(b[6:8], "little") > fmt["version"]:
            return f"index needs reader version {int.from_bytes(b[6:8], 'little')}, this release reads <= {fmt['version']}"
        if "root" in fmt:
            import tau_library
            try:
                root = tau_library.parse(b, sample_walk=False).root
            except Exception as e:                      # tau_library.LibError and any damage the parser trips on
                return f"index does not parse ({e})"
            if root != fmt["root"]:
                return f"index root is {root}, this core's media is under {fmt['root']} (B-136: tracks would not open)"
    elif n == "TAUA":
        if len(b) < 12 or b[:4] != b"TAUA":
            return "not a TAUA container (magic)"
        if int.from_bytes(b[4:6], "little") != fmt["version"]:
            return f"TAUA version {int.from_bytes(b[4:6], 'little')}, this release reads {fmt['version']}"
        if len(b) > fmt["max_bytes"]:
            return f"{len(b)} bytes, this release reads at most {fmt['max_bytes']}"
    elif n == "TPKB":                                  # the user's meter bin (data slot 10): the firmware reads v2 only, and a bin it refuses means Winamp Bars alone (or the core's own bin)
        import meter_bin
        if len(b) > fmt["max_bytes"]:
            return f"{len(b)} bytes, this release reads at most {fmt['max_bytes']}"
        try:
            meter_bin.open_toc(b)
        except meter_bin.BinError as e:
            return f"not a v2 meter bin this firmware would use ({e})"
    elif n == "TMSF":                                  # the meter-settings file (data slot 11): exactly 8,192 bytes; a file of a NEWER version is refused (its records would be ignored and never written); a zero, 0xFF or damaged file is fine (defaults)
        import meter_settings
        if len(b) != fmt["bytes"]:
            return f"{len(b)} bytes, the settings file is exactly {fmt['bytes']} (the Pocket stops at load with an error screen for any other size: \"Error in framework file id [11] size bad\")"
        if meter_settings.parse(b)["locked"]:
            return f"settings file of a newer version than {fmt['version']}: this release would ignore it and never write it"
    elif n == "tau-names":
        import struct, zlib
        if len(b) < 48 or b[:4] != b"TNMS":
            return "not a name sidecar (magic)"
        ver, _fl, bid = struct.unpack_from("<HHI", b, 4)
        if ver > fmt["version"]:
            return f"sidecar needs reader version {ver}, this release reads <= {fmt['version']}"
        if zlib.crc32(b[:32]) & 0xFFFFFFFF != struct.unpack_from("<I", b, 32)[0]:
            return "damaged header (crc)"
        idx = Path(path).with_name("tau-library.tdb")
        if idx.is_file():
            try:
                import tau_library
                if tau_library.parse(idx.read_bytes(), sample_walk=False).build_id != bid:
                    return "stale: bound to another build of the library index; the firmware ignores it (rebuild the library to refresh it)"
            except Exception:
                pass                                       # the index's own check reports a damaged index
    elif n == "tau-names-manifest":
        try:
            d = json.loads(b)
        except ValueError:
            return "not valid JSON"
        if not isinstance(d, dict) or "index_build_id" not in d or not isinstance(d.get("tracks"), list):
            return "not a name sidecar manifest (no index_build_id / tracks)"
    elif n == "TIM1":
        if b[:4] != b"TIM1":
            return "not a TIM1 image (magic)"
    elif n == "interact_persist":
        try:
            json.loads(b)
        except ValueError:
            return "not valid JSON"
    return None


def _glob(card, pattern):
    m = re.fullmatch(r"(.*?)\*\*/(?:\*\.\{([^}]*)\}|(.+))", pattern)
    base = Path(card) / m.group(1)
    if not base.is_dir():
        return []
    if m.group(2):
        exts = {"." + x for x in m.group(2).split(",")}
        return [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in exts and not p.name.startswith("._")]
    return [p for p in base.rglob(m.group(3).split("/")[-1]) if p.is_file() and str(p).endswith(m.group(3))]


def format_errors(layout, card, skip=(), max_pattern_files=2000):
    """Format problems of the generated/user files already on a card (no hashes, nothing about owned files): what an installer
    checks BEFORE it writes, so a card it cannot leave consistent is refused untouched (review M3). `skip`: card paths the
    installer itself will replace or rebuild."""
    card, out = Path(card), []
    for e in layout:
        if e["role"] not in ("generated", "user") or "format" not in e or e["path"] in skip:
            continue
        files = _glob(card, e["path"])[:max_pattern_files] if e.get("pattern") else [card / e["path"]]
        for f in files:
            if f.is_file():
                why = _format_ok(f, e["format"])
                if why:
                    out.append(f"{f.relative_to(card)}: {why}")
    return out


def still_read_by_other_core(card, path, core_id):
    """True when another core on the card has the same platform and reads `path` (Assets/<plat>/common/<file>) from common/: a slot
    naming that file without the core-specific bit. Obsolete common/ files are only removed when this is False (an older pinned
    build on the same platform may still need them)."""
    parts = Path(path).parts
    if len(parts) != 4 or parts[0] != "Assets" or parts[2] != "common":
        return False
    plat, name = parts[1], parts[3]
    for c in (Path(card) / "Cores").iterdir() if (Path(card) / "Cores").is_dir() else []:
        if c.name == core_id or not (c / "core.json").is_file():
            continue
        try:
            meta = json.loads((c / "core.json").read_text())["core"]["metadata"]
            slots = json.loads((c / "data.json").read_text())["data"]["data_slots"]
        except (OSError, ValueError, KeyError):
            continue
        if (meta.get("platform_ids") or [None])[0] == plat and any(
                s.get("filename") == name and not int(str(s.get("parameters", "0")), 16) & CORE_SPECIFIC for s in slots):
            return True
    return False


def check_card(doc, card, core=None, max_pattern_files=2000):
    """Returns [(level, message)], level 'error' or 'warn'. Checks one installed package (or every package whose core folder
    exists on the card): owned files present with the right hash, shared files present, generated/user files in a format this
    release reads, obsolete files gone, no stray files in the core's own folders."""
    card = Path(card)
    out = []
    pkgs = [p for p in doc["packages"] if (core is None and (card / "Cores" / p["core_id"]).is_dir()) or p["core_id"] == core]
    if not pkgs:
        return [("error", f"no package of {doc['release']} is installed on this card" + (f" ({core})" if core else ""))]
    for p in pkgs:
        listed = set()
        for e in p["layout"]:
            f = card / e["path"]
            listed.add(e["path"])
            if e["role"] in ("owned", "shared"):
                if not f.is_file():
                    if e["role"] == "owned" and not e["required"]:
                        out.append(("warn", f"{p['core_id']}: optional {e['path']} is missing (the core falls back without it)"))
                    elif "/tau-presets/" in e["path"]:                                # a factory preset the owner or Tau Omega removed: their choice, the firmware lists what the index names
                        out.append(("warn", f"{p['core_id']}: factory preset file {e['path']} is missing (removed by the owner or Tau Omega; a release unzipped over the card restores it)"))
                    else:
                        out.append(("error", f"{p['core_id']}: {e['path']} is missing"))
                elif sha(f.read_bytes()) != e["sha256"]:
                    out.append(("error" if e["role"] == "owned" else "warn", f"{p['core_id']}: {e['path']} differs from {doc['release']}"))
            elif e["role"] == "obsolete":
                if f.exists():
                    out.append(("warn", f"{p['core_id']}: {e['path']} is obsolete and should be removed"))
            elif e.get("pattern"):
                if "format" in e:
                    for g in _glob(card, e["path"])[:max_pattern_files]:
                        why = _format_ok(g, e["format"])
                        if why:
                            out.append(("warn" if why.startswith("stale:") else "error", f"{p['core_id']}: {g.relative_to(card)}: {why}"))
            elif f.is_file():
                if "format" in e:
                    why = _format_ok(f, e["format"])
                    if why:
                        out.append(("warn" if why.startswith("stale:") else "error", f"{p['core_id']}: {e['path']}: {why}"))
            elif e["required"]:
                out.append(("error", f"{p['core_id']}: required {e['path']} is missing"))
        plat = next((e["path"].split("/")[1] for e in p["layout"] if e["path"].startswith("Assets/") and f"/{p['core_id']}/" in e["path"]),
                    next((e["path"].split("/")[1] for e in p["layout"] if e["path"].startswith("Assets/")), None))
        for d in [card / "Cores" / p["core_id"]] + ([card / "Assets" / plat / p["core_id"]] if plat else []):
            if d.is_dir():
                for g in d.rglob("*"):
                    rel = str(g.relative_to(card))
                    if g.is_file() and not g.name.startswith("._") and g.name != ".DS_Store" and rel not in listed:
                        out.append(("warn", f"{p['core_id']}: {rel} is not part of {doc['release']} (stale file)"))
    return out


def package_match(doc, pkg_dir, core_id):
    """The manifest's entry for core_id if it describes exactly the package directory about to be installed (every owned/shared
    file present with its hash, and no unlisted file in the core's own folders), else (None, reasons)."""
    pkg_dir = Path(pkg_dir)
    entry = next((p for p in doc.get("packages", []) if p["core_id"] == core_id), None)
    if entry is None:
        return None, [f"{doc.get('release')} has no package for {core_id}"]
    errs, listed = [], set()
    for e in entry["layout"]:
        if e["role"] not in ("owned", "shared"):
            continue
        listed.add(e["path"])
        f = pkg_dir / e["path"]
        if not f.is_file():
            errs.append(f"{e['path']} is in the manifest but not in the package")
        elif sha(f.read_bytes()) != e["sha256"]:
            errs.append(f"{e['path']} differs from the manifest")
    owned_dirs = {"/".join(e["path"].split("/")[:3]) for e in entry["layout"] if e["role"] == "owned" and e["path"].startswith("Assets/")
                  and len(e["path"].split("/")) > 3 and e["path"].split("/")[2] == core_id} | {f"Cores/{core_id}"}
    for d in owned_dirs:
        for g in (pkg_dir / d).rglob("*") if (pkg_dir / d).is_dir() else []:
            rel = str(g.relative_to(pkg_dir))
            if g.is_file() and not g.name.startswith("._") and g.name != ".DS_Store" and rel not in listed:
                errs.append(f"{rel} is in the package but not in the manifest")
    return (entry if not errs else None), errs


# ---------------------------------------------------------------- release tags, the changelog, the persist registry

def tag_key(tag):
    """SemVer precedence for v-tags: v0.6.0-alpha.4 < v0.6.0-alpha.5 < v0.6.0-preview.1 < v0.6.0 < v0.6.1."""
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?", tag)
    if not m:
        raise CompatError(f"not a release tag: {tag!r}")
    pre = m.group(4)
    ids = [] if pre is None else [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre.split(".")]
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 1 if pre is None else 0, ids)


def changelog_releases(changelog=ROOT / "CHANGELOG.md"):
    """{tag: 'YYYY-MM-DD' or None} for every '## vX.Y.Z... — D Month YYYY' heading of Tau's own releases (the inherited v1.x
    history below the 'inherited upstream history' line is not Tau's release line and is ignored)."""
    out = {}
    for line in Path(changelog).read_text().splitlines():
        if "inherited upstream history" in line:
            break
        m = re.match(r"^## (v\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)(?:\s+\S+\s+(\d{1,2}) (\w+) (\d{4}))?", line)
        if m:
            d = None
            if m.group(2) and m.group(3) in MONTHS:
                d = f"{int(m.group(4)):04d}-{MONTHS[m.group(3)]:02d}-{int(m.group(2)):02d}"
            out[m.group(1)] = d
    return out


def load_registry(path=REGISTRY_FILE):
    return {int(k): v for k, v in json.loads(Path(path).read_text())["ids"].items()}


def registry_errors(pkgs, registry, releases, release=None):
    """Every persisted interact id of every package is in the registry under the same name; every `since` is a valid tag that is
    released (a CHANGELOG heading) or, for a release build, this release; with no release given (tests), a later tag than every
    heading is accepted as pending."""
    errs = []
    newest = max(releases, key=tag_key) if releases else None
    for k, v in sorted(registry.items()):
        try:
            sk = tag_key(v["since"])
        except CompatError as e:
            errs.append(f"persist id {k}: {e}")
            continue
        if release is not None:
            if sk > tag_key(release):
                errs.append(f"persist id {k}: since {v['since']} is later than the release {release} (set it to the tag that ships the change)")
            elif v["since"] != release and v["since"] not in releases:
                errs.append(f"persist id {k}: since {v['since']} is not a released tag (no CHANGELOG heading)")
        elif v["since"] not in releases and newest is not None and sk <= tag_key(newest):
            errs.append(f"persist id {k}: since {v['since']} is neither a released tag nor a pending later one")
    for p in pkgs:
        for i, t in persisted(p["interact"]).items():
            if i not in registry:
                errs.append(f"{p['core_id']}: interact.json persists id {i} ({t[0]}) which tools/persist_registry.json does not describe")
            elif registry[i]["name"] != t[0]:
                errs.append(f"{p['core_id']}: persist id {i} is named {t[0]!r} in interact.json but {registry[i]['name']!r} in the registry (renamed or reused? bump its meaning)")
    return errs


# ---------------------------------------------------------------- release-level facts

def changelog_section(release, changelog):
    lines = Path(changelog).read_text().splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(rf"^## {re.escape(release)}(\s|$)", l)), None)
    if start is None:
        raise CompatError(f"{Path(changelog).name} has no '## {release}' heading: update the changelog first")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def build(release, zips, previous, rbf=None, bitstream_version=None, changelog=ROOT / "CHANGELOG.md",
          omega_cfg=ROOT / "tools/omega_compat.json", root=ROOT, previous_release=None, registry_file=REGISTRY_FILE,
          require_changelog=True):
    m = re.fullmatch(r"v(\d+\.\d+\.\d+)(-[0-9A-Za-z.]+)?", release)
    if not m:
        raise CompatError(f"--release must look like v0.6.0 or v0.6.0-alpha.5: {release!r}")
    notes = [re.sub(r"^\s*-\s*Omega:\s*", "", l).strip() for l in changelog_section(release, changelog)
             if re.match(r"^\s*-\s*Omega:", l)] if require_changelog else []
    pkgs = [read_zip(z) for z in zips]
    if not pkgs:
        raise CompatError("no --zip given")
    if len({p["core_id"] for p in pkgs}) != len(pkgs):
        raise CompatError("two zips carry the same core")
    for p in pkgs:
        if p["version"] not in (m.group(1), release[1:]):
            raise CompatError(f"{p['zip']}: core.json version {p['version']} is not {m.group(1)} ({release})")
        if p["rom_version"] is not None and p["rom_version"].split("+")[0] != p["version"]:
            raise CompatError(f"{p['zip']}: the ROM says {p['rom_version']} but core.json says {p['version']}: the splash, Info and the Pocket's "
                              "core list would disagree (stamp it with tools/tau_version.py)")
    if len({p["date_release"] for p in pkgs}) != 1:
        raise CompatError("the zips disagree on date_release")
    if len({sha(p["bitstream"]) for p in pkgs}) != 1:
        raise CompatError("the zips carry different bitstreams")
    cv = bitstream_core_version(rbf, bitstream_version, root)
    feats = bitstream_features(rbf) if not bitstream_version else None
    if rbf is not None and Path(rbf).read_bytes().translate(REV) != pkgs[0]["bitstream"]:
        raise CompatError(f"{Path(rbf).name} is not the bitstream in the zips")
    for p in pkgs:
        if cv not in p["rom_accepts"]:
            raise CompatError(f"{p['zip']}: tau.rom accepts {p['rom_accepts']} but the bitstream is {cv} (black screen on the Pocket)")
        missing = sorted(set(p["rom_needs"]) - set(feats)) if feats is not None else []
        if missing:
            raise CompatError(f"{p['zip']}: tau.rom needs {missing} but the bitstream was built without them (the feature reads NO UNIT, B-653)")
    releases = changelog_releases(changelog)
    registry = load_registry(registry_file)
    errs = registry_errors(pkgs, registry, releases, release if require_changelog else None)
    if errs:
        raise CompatError("persist registry: " + "; ".join(errs[:4]))
    if previous is not None:
        if previous_release is None:
            raise CompatError("--previous needs --previous-release (the tag those zips are)")
        if tag_key(previous_release) >= tag_key(release):
            raise CompatError(f"previous release {previous_release} is not older than {release}")
        if previous_release not in releases:
            raise CompatError(f"previous release {previous_release} has no CHANGELOG heading")
        pm = re.fullmatch(r"v(\d+\.\d+\.\d+).*", previous_release).group(1)
        for z in previous:
            r = read_zip(z)
            if r["version"] not in (pm, previous_release[1:]) or (releases[previous_release] and r["date_release"] != releases[previous_release]):
                raise CompatError(f"{Path(z).name} is {r['version']} of {r['date_release']}, not {previous_release} "
                                  f"({pm} of {releases[previous_release]}): wrong previous zip")
    req = dict(tree_facts(root))
    req["persist_ids_changed"] = (persist_ids_changed(pkgs, previous, registry, previous_release) if previous is not None else [])
    cfg = json.loads(Path(omega_cfg).read_text())
    req["min_omega"] = cfg["min_omega"]
    if has_settings_file([layout(p, root, cfg.get("obsolete", [])) for p in pkgs]):
        req["meter_settings_version"] = settings_file_version(root)          # by presence, like the user meter bin (D-M24): no key = the release has no settings file
    return {
        "schema": SCHEMA,
        "release": release,
        "date_release": pkgs[0]["date_release"],
        "prerelease": m.group(2) is not None,
        "packages": [{"zip": p["zip"], "zip_sha256": p["zip_sha256"], "core_id": p["core_id"],
                      "bitstream_sha256": sha(p["bitstream"]), "bitstream_core_version": cv, "bitstream_features": feats,
                      "rom_sha256": p["rom_sha256"], "cold_sha256": p["cold_sha256"],
                      "rom_accepts": p["rom_accepts"], "rom_needs": p["rom_needs"], "rom_version": p["rom_version"],
                      "replaces": [c for c in REPLACES.get(p["core_id"], []) if c not in {q["core_id"] for q in pkgs}],
                      "layout": layout(p, root, cfg.get("obsolete", []))} for p in pkgs],
        "requires_omega": {k: req[k] for k in ("library_index_version", "assets_sections", "assets_read_limit_bytes",
                                               "report_tags_max", "persist_layout", "packs_abi", "packs_abi_minor", "persist_ids_changed", "min_omega",
                                               "meter_settings_version") if k in req},
        "notes": "\n".join(notes),
        "source": source_state(root),
        "previous_release": previous_release if previous is not None else None,
        "persist_registry": {str(i): {"name": registry[i]["name"], "meaning": registry[i]["meaning"], "since": registry[i]["since"]}
                             for i in sorted({i for p in pkgs for i in persisted(p["interact"])})},
    }


def zip_dir(pkg_dir, out_zip):
    """A deterministic zip of a package directory (Cores/, Assets/, Platforms/ only; sorted; fixed timestamps; no ._ or .DS_Store):
    the same package always gives the same bytes, so its hash in tau-compat.json is reproducible."""
    pkg_dir = Path(pkg_dir)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(pkg_dir.rglob("*")):
            rel = f.relative_to(pkg_dir)
            if f.is_file() and rel.parts[0] in ("Cores", "Assets", "Platforms") and not f.name.startswith("._") and f.name != ".DS_Store":
                zi = zipfile.ZipInfo(str(rel), (2026, 1, 1, 0, 0, 0))
                zi.compress_type, zi.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                z.writestr(zi, f.read_bytes())
    return Path(out_zip)


def dev_release_tag(core_version, label):
    """v<X.Y.Z>-dev.<label>: a dev build sorts before every preview/rc/release of the same X.Y.Z. `label` is made tag-safe."""
    safe = ".".join(x for x in re.split(r"[^0-9A-Za-z]+", str(label)) if x)
    return f"v{core_version}-dev.{safe}"


CORE_MARKER = "tau-compat.json"


def core_marker(root=ROOT):
    """The small file a packaged DEV core carries in its own folder (`Cores/<id>/tau-compat.json`) so Tau Omega can tell which library index version the core's firmware reads
    (Omega 0.6.7: it writes the cue index, version 2, only when every Tau core on the card reads it; a pre-release build with no marker is counted as reading version 2).
    Schema-2 layout shape, nothing else in it: the `tau-library` format version is the newest index the firmware loader accepts (LIB_VERSION_MAX of the tree it was built from)."""
    lib = re.search(r"#define\s+LIB_VERSION_MAX\s+(\d+)u", (root / "fw2" / "cores" / "library_core.h").read_text())
    if not lib:
        raise CompatError("cannot find LIB_VERSION_MAX in fw2/cores/library_core.h")
    reads = int(lib.group(1))
    return {"schema": 2, "packages": [{"layout": [{"path": "Assets/tau/common/tau-library.tdb", "role": "generated", "format": {"name": "tau-library", "version": reads}}]}]}


def build_dev(pkg_dir, label, rbf=None, bitstream_version=None, out_dir=None):
    """A dev package's own manifest (review M5): writes <out_dir>/<core>_<version>_dev.zip and <out_dir>/tau-compat.json (out_dir
    defaults to the package's parent, where install_dev_core.py looks). No changelog, no previous release: dev builds are not
    published. Returns the tau-compat.json path."""
    pkg_dir = Path(pkg_dir)
    out_dir = Path(out_dir) if out_dir else pkg_dir.parent
    cores = [d for d in (pkg_dir / "Cores").iterdir() if d.is_dir()]
    if len(cores) != 1:
        raise CompatError(f"{pkg_dir}/Cores must hold exactly one core")
    ver = json.loads((cores[0] / "core.json").read_text())["core"]["metadata"]["version"]
    z = zip_dir(pkg_dir, out_dir / f"{cores[0].name}_{ver}_dev.zip")
    tag = f"v{ver}" if "-" in ver else dev_release_tag(ver, label)      # packages stamp their full version into core.json since 2026-10-08
    doc = build(tag, [z], None, rbf=rbf, bitstream_version=bitstream_version, require_changelog=False)
    out = out_dir / "tau-compat.json"
    out.write_text(dumps(doc))
    return out


def dumps(doc):
    errs = schema_errors(doc)
    if errs:
        raise CompatError("does not match docs/schemas/tau-compat.schema.json: " + "; ".join(errs[:5]))
    return json.dumps(doc, indent=2) + "\n"


def verify(path, **kw):
    """Recompute from the zips and the tree; return a list of differences (empty = ok)."""
    have = json.loads(Path(path).read_text())
    want = build(**kw)
    errs = []

    def walk(a, b, at):
        if isinstance(a, dict) and isinstance(b, dict):
            for k in sorted(set(a) | set(b)):
                walk(a.get(k, "<missing>"), b.get(k, "<missing>"), f"{at}.{k}")
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and a and isinstance(a[0], dict) and isinstance(b[0], dict):
            for i, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f"{at}[{i}]")
        elif a != b:
            errs.append(f"{at}: file has {a!r}, recomputed {b!r}")
    errs += [f"schema: {e}" for e in schema_errors(have)]
    walk(have, want, "tau-compat")
    if list(have) != list(want):
        errs.append(f"key order {list(have)} != {list(want)}")
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    cc = sub.add_parser("check-card")
    cc.add_argument("file", type=Path)
    cc.add_argument("card", type=Path)
    cc.add_argument("--core")
    for name in ("build", "verify"):
        p = sub.add_parser(name)
        if name == "verify":
            p.add_argument("file", type=Path)
        p.add_argument("--release", required=True)
        p.add_argument("--zip", action="append", type=Path, required=True)
        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument("--previous", action="append", type=Path, help="the previous release's zip of each core (with --previous-release)")
        p.add_argument("--previous-release", help="the tag of the --previous zips, e.g. v0.6.0-alpha.4")
        g.add_argument("--no-previous", action="store_true", help="first compat file: persist_ids_changed = []")
        p.add_argument("--rbf", type=Path, help="raw RBF of the release (its fit manifest gives CORE_VERSION)")
        p.add_argument("--bitstream-version", help="CORE_VERSION when the RBF has no fit manifest")
        p.add_argument("--changelog", type=Path, default=ROOT / "CHANGELOG.md")
        if name == "build":
            p.add_argument("-o", "--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "check-card":
        doc = json.loads(a.file.read_text())
        errs = schema_errors(doc)
        res = [("error", f"schema: {e}") for e in errs] or check_card(doc, a.card, a.core)
        for lvl, msg in res:
            print(f"{lvl.upper():5} {msg}")
        bad = sum(1 for lvl, _ in res if lvl == "error")
        print(("FAIL" if bad else "ok  ") + f" card checked against {doc.get('release')}: {bad} error(s), {len(res) - bad} warning(s)")
        return 1 if bad else 0
    kw = dict(release=a.release, zips=a.zip, previous=None if a.no_previous else a.previous, rbf=a.rbf,
              bitstream_version=a.bitstream_version, changelog=a.changelog, previous_release=a.previous_release)
    try:
        if a.cmd == "build":
            a.out.write_text(dumps(build(**kw)))
            print(f"wrote {a.out}")
        else:
            errs = verify(a.file, **kw)
            for e in errs:
                print("FAIL:", e)
            if errs:
                return 1
            print(f"ok   {a.file.name} matches the zips and the tree")
    except CompatError as e:
        print("FAIL:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
