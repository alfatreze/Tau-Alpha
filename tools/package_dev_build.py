#!/usr/bin/env python3
"""Package a side-by-side developer test core from the Diagnostic Build.

Reuses the CURRENT dist/ bitstream unless --rbf is given (then --rbf-sha256 is required: an unaudited
RBF is refused). Library data slot 5 and cold-image data slot 6 are always added (the Diagnostic Build
needs both). Name the core with --semver (a feature milestone) or --number (a throwaway iteration).

  python3 tools/package_dev_build.py --semver 0.5.0-alpha.2
  python3 tools/package_dev_build.py --number 52 --variant diagnostic
  python3 tools/package_dev_build.py --release-diagnostic --rbf R --rbf-sha256 H   # what make_release.py runs
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_data_slots as slots_lib
import tau_layout

root = Path(__file__).resolve().parent.parent
src = root / "dist"

VARIANTS = {   # fw/build.sh target -> (ROM dir, kind text, default note)
    "profile":    ("library-diagnostic-profile", "diagnostic build with the media library plus decoder profiling",
                   "per-stage MP3/FLAC decode cost in the Check QR record"),
    "diagnostic": ("library-diagnostic", "diagnostic build with the media library", "Check, Tests and Stress pages"),
    # B-558: the release-style firmware (settings menu, Info page, no Check) built for the 192 KB link with the Cymo tempo funnel (TEMPO=1): fw/build.sh release
    # writes to work/ram192k/release when RAM_192K=1, so dist/ is never touched. Needs --build-flags with RAM_192K=1.
    # Player 2 (docs/features/PLAYER_V2_SPEC.md): built by fw2/build.sh, not fw/build.sh. Needs --build-flags (any KEY=VAL, e.g. PLAYER2=1) so the package is always built right here.
    "player2":    ("player2", "Player 2 build (new player, docs/features/PLAYER_V2_SPEC.md)", "new player, S2 platform page"),
    "tempo":      ("release", "release-style build with Cymo tempo for MP3 (Settings > Playback > TEMPO)", "pitch-preserving MP3 speed, release-style",
                   "release", "work/ram192k"),
}

def wants_packs(variant, build_flags):
    """a Player 2 build with PACKS=1 carries the meter bins: data slot 9 (tau-packs.bin, shipped, core-specific) and slot 10 (tau-meters.bin, the user's, never shipped)"""
    return variant == "player2" and "PACKS=1" in (build_flags or "")

def declare_packs_slots(core_dir):
    slots_lib.add_packs_slot(core_dir)                  # data slot 9 = tau-packs.bin: the meter packs of this firmware, shipped with it (the release must; a dev build does it too, so no merge into tau-assets.bin is needed)
    slots_lib.add_meters_slot(core_dir)                 # data slot 10 = tau-meters.bin: the USER's meter bin (Tau Omega writes it; preferred over tau-packs.bin when it is sound; never shipped)

def build_packs_bin(asset_dir, hang_pack=None):
    """tau-packs.bin of this tree, composed from the seven .tmeter packages (tools/player2/build_packs.py), into the core's asset folder"""
    subprocess.run([sys.executable, str(root / "tools/player2/build_packs.py"), str(asset_dir / "tau-packs.bin")] + (["--hang", hang_pack] if hang_pack else []), cwd=root, check=True)

def stage_packs(core_dir, asset_dir, hang_pack=None):
    """what a PACKS=1 Player 2 package gets, in one call (the slots, then the bin): the release path (make_release.py --player2) does exactly these two steps in main(); sim/test_release_slots.py stages with this, no firmware build"""
    declare_packs_slots(core_dir); build_packs_bin(asset_dir, hang_pack)

def save(p, v): p.write_text(json.dumps(v, indent=4) + "\n")
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def bitrev(a, b): b.write_bytes(a.read_bytes().translate(bytes(int(f"{x:08b}"[::-1], 2) for x in range(256))))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", choices=VARIANTS, default="profile",
                    help="profile = fw/build.sh player-library-diagnostic-profile (default); "
                         "diagnostic = player-library-diagnostic")
    ap.add_argument("--number", type=int, help="name the core 'TAU DEV NN' (throwaway iteration)")
    ap.add_argument("--barcode", type=int, help="name the core 'TAU DEV BARCODE NN' (alfatreze.TAU_DEV_BARCODE_NN): test builds of the barcode-study branch "
                                                "(keeps its numbering apart from TAU DEV NN and TAU DEV METER NN)")
    ap.add_argument("--semver", help="name the core after the release it works toward, e.g. 0.5.0-alpha.1 "
                                     "(X.Y.Z-tag.N, tag alpha/beta/rc); use for real feature milestones")
    ap.add_argument("--release-diagnostic", action="store_true",
                    help="the shipped Diagnostic Build ('TAU Diagnostics' or 'TAU Preview Diagnostics' by --channel, used by make_release.py): "
                         "variant diagnostic, needs --rbf/--rbf-sha256, no --number/--semver")
    ap.add_argument("--diagnostic-core", action="store_true",
                    help="with --variant player2 --semver: the Diagnostic Build of a Player 2 release ('TAU Diagnostics' or 'TAU Preview Diagnostics' by the version's channel), built with DIAG=1; "
                         "without it the core is the normal build (DIAG=0 in the flags): docs/DECISIONS.md D-U02, make_release.py --player2 builds both")
    ap.add_argument("--cover-slot", action="store_true", help="(kept for old command lines; data slot 7, the TIM1 cover image, is always declared now)")
    ap.add_argument("--hang-pack", metavar="KEY[:MODE]", help="a TEST package for the pack watchdog (W4): that meter's pack is replaced by its hang variant (needs --variant player2 and PACKS=1; the core's description says so)")
    ap.add_argument("--preset-probe", action="store_true", help="a TEST package for the preset-read measurement (docs/features/METER_PRESETS_EXTERNAL.md step 0b, B-963): writes preset-probe.bin (200 bytes: \"TPRB\" then byte i = (i*37+11) & 255) into the core's Assets folder, which the Diagnostic Build of this firmware opens and reads on every new track (Report rows PP ...)")
    ap.add_argument("--save-probe", action="store_true", help="a TEST package for the meter save file's S1 spike (docs/features/meters/METER_SAVE_FILE_SPEC.md, METER_SAVE_FILE_TEST.md): declares the nonvolatile data slot 11 (tau-save-probe.bin, 8,192 bytes, address "
                    "0x30000000) and ships a ZEROED seed file in Saves/<platform>/<core>/ (the installer creates it when missing and never overwrites it). Needs --variant player2, a Diagnostic Build (DIAG=1) and a bitstream built with TAU_SAVE")
    ap.add_argument("--save-file", action="store_true", help="declare the REAL meter-settings save slot (data slot 11, tau-meter-settings.bin, 8,192 bytes, address 0x30000000) and ship a ZEROED seed in Saves/<platform>/<core>/ (never overwritten by the installer). "
                    "Needs --variant player2, --rbf with a fit manifest that lists TAU_SAVE, and NO SAVE_PROBE=1 in --build-flags (the probe would overwrite the settings). Works for the normal build (DIAG=0) and the Diagnostic Build")
    ap.add_argument("--save-file-params", choices=("0x2", "0x22"), default="0x2", help="with --save-file: the slot's parameters; 0x22 adds bit 5 (the Pocket fills the memory with 0xFF if the file is missing): probe 2, does the Pocket create the file itself")
    ap.add_argument("--save-file-no-seed", action="store_true", help="with --save-file: ship NO zeroed seed (probe 2: the file is missing on purpose)")
    ap.add_argument("--save-probe-params", choices=("0x2", "0x22"), default="0x2", help="the save slot's parameters: 0x2 (core-specific; the seed file must exist) or 0x22 (adds bit 5, the Pocket fills the memory with 0xFF when the file is missing: the second probe)")
    ap.add_argument("--save-probe-no-seed", action="store_true", help="with --save-probe: ship NO zeroed seed file (the second probe: the slot has parameters 0x22 and the file is missing, to see whether the Pocket creates it itself)")
    ap.add_argument("--note", help="replaces the default text after the build kind in the description")
    ap.add_argument("--rbf", type=Path, help="pair the ROM with this raw Quartus RBF instead of dist/'s")
    ap.add_argument("--rbf-sha256", help="expected SHA-256 of --rbf (required with --rbf)")
    ap.add_argument("--build-flags",
                    help="B-448: build fw/build.sh's player-<variant> target ourselves, right here, right "
                         "before packaging, with these env flags (comma-separated KEY=VAL, e.g. "
                         "'RAM_192K=1,CLK66=1,SDRAM_BUSY=1,LPC_FW=1') -- closes a real gap where a "
                         "manually-run flagged build and a LATER unflagged rebuild of the exact same "
                         "target (e.g. tools/check_heap_gap.py, which rebuilds every tracked target with "
                         "no flags of its own) land at the identical work/diagnostics/<romdir>/tau.rom "
                         "path, so running any check script between 'build the real firmware' and "
                         "'package it' can silently swap in the wrong variant -- same reported sizes, "
                         "genuinely different bytes, no error anywhere. A_36 shipped exactly that: an "
                         "unflagged ROM paired with a bitstream built for TAU_RAM_192K/TAU_CLK66/"
                         "TAU_SDRAM_BUSY/TAU_LPC, which just showed as an immediate black screen on real "
                         "hardware with no diagnostic signal at all. Passing this makes the build the "
                         "literal last step before the packaging that follows it, in the same process, "
                         "so nothing else can run in between. Omit it to keep using whatever is already "
                         "sitting at that path (the previous behaviour, still fine for make_release.py's "
                         "own --release-diagnostic, which never uses these flags).")
    ap.add_argument("--channel", choices=("stable", "preview"), default="stable",
                    help="with --release-diagnostic: the release channel it ships in (make_release.py passes it)")
    args = ap.parse_args()
    if args.release_diagnostic:
        if args.number is not None or args.semver or args.barcode is not None or not args.rbf:
            sys.exit("--release-diagnostic takes --rbf/--rbf-sha256 and no --number/--semver/--barcode")
        args.variant = "diagnostic"
    elif args.diagnostic_core and not (args.semver and args.variant == "player2"):
        sys.exit("--diagnostic-core goes with --variant player2 --semver")
    elif [args.number is not None, bool(args.semver), args.barcode is not None].count(True) != 1:
        sys.exit("give exactly one of --number, --semver or --barcode")

    romdir, kind, default_note, *extra = VARIANTS[args.variant]
    target = extra[0] if extra else f"player-{romdir}"
    base = extra[1] if len(extra) > 1 else "work/diagnostics"
    rom = root / base / romdir / "tau.rom"
    if args.variant == "tempo" and (args.build_flags is None or "RAM_192K=1" not in args.build_flags):
        sys.exit("--variant tempo needs --build-flags including RAM_192K=1 (otherwise fw/build.sh release would overwrite dist/)")
    if args.build_flags is not None:
        env = dict(os.environ)
        for kv in args.build_flags.split(","):
            kv = kv.strip()
            if not kv:
                continue
            if "=" not in kv:
                sys.exit(f"--build-flags: '{kv}' is not KEY=VAL")
            k, v = kv.split("=", 1)
            env[k.strip()] = v.strip()
        if args.variant == "tempo":
            env.setdefault("TEMPO", "1")
        print(f"building {target} ({args.build_flags}) ...", file=sys.stderr)
        r = subprocess.run(["bash", "fw2/build.sh"] if args.variant == "player2" else ["bash", "fw/build.sh", target], cwd=root, env=env)
        if r.returncode != 0:
            sys.exit(f"build failed ({target}, {args.build_flags})")
    if not rom.exists():
        sys.exit(f"{rom} missing -- build it first (bash fw/build.sh {target})")
    if args.rbf:
        if not args.rbf_sha256:
            sys.exit("--rbf also needs --rbf-sha256 (refusing an unaudited RBF)")
        rbf = args.rbf if args.rbf.is_absolute() else root / args.rbf
        # 2026-09-28: --rbf bit-reverses whatever it's given (see bitrev() below), assuming a RAW
        # Quartus .rbf. Pointing it at an already-reversed file (e.g. another installed core's own
        # Cores/.../bitstream.rbf_r, copied off the card to reuse its bitstream) silently reverses it
        # a SECOND time, producing a corrupted configuration file that looks like a normal file (right
        # size, passes its own --rbf-sha256 check on the INPUT) but makes the FPGA fail to configure --
        # on a real Pocket this showed as "Error in framework RS:Bridge not responding" (the fabric
        # never comes up, so the bridge never answers), not a build-time or packaging-time error.
        # Every raw Quartus RBF this project has ever produced is named "ap_core.rbf" or similar, never
        # "*.rbf_r" -- that suffix is this project's own bitrev() output naming convention, so refusing
        # it here catches the real mistake without needing a "type" flag. To reuse an already-reversed
        # file (e.g. another core's exact bitstream), copy it directly over the packaged
        # Cores/<id>/bitstream.rbf_r afterwards instead of routing it through --rbf.
        if rbf.suffix == ".rbf_r" or rbf.name.endswith("_r"):
            sys.exit(f"{rbf} looks already bit-reversed (name ends .rbf_r) -- --rbf wants the RAW "
                      "Quartus .rbf and will reverse it again, corrupting it. Copy an already-reversed "
                      "file directly over the packaged bitstream.rbf_r instead, or point --rbf at the "
                      "raw .rbf this one was made from.")
        if digest(rbf) != args.rbf_sha256:
            sys.exit(f"RBF hash mismatch: expected {args.rbf_sha256}, got {digest(rbf)}")
        already_reversed = False
    else:
        rbf, already_reversed = src / "Cores/alfatreze.TAU/bitstream.rbf_r", True

    if args.save_probe_no_seed and not args.save_probe:
        sys.exit("--save-probe-no-seed needs --save-probe")
    flags_list = (args.build_flags or "").split(",")
    if (args.save_file_no_seed or args.save_file_params != "0x2") and not args.save_file:
        sys.exit("--save-file-no-seed and --save-file-params need --save-file")
    if args.save_probe and args.save_file:
        sys.exit("--save-probe and --save-file are two different uses of data slot 11: pick one")
    if args.save_probe and "SAVE_PROBE=1" not in flags_list:
        sys.exit("--save-probe needs SAVE_PROBE=1 in --build-flags (the boot self-test is off by default since W2 S2: it overwrites the save RAM)")
    if args.save_file:
        man_file = Path(str(rbf) + ".json") if args.rbf else None
        if args.variant != "player2" or args.release_diagnostic:
            sys.exit("--save-file needs --variant player2 (the Diagnostic Build core of a release, --diagnostic-core, is allowed: make_release.py --player2 gives both release cores the slot)")
        if "SAVE_PROBE=1" in flags_list:
            sys.exit("--save-file: SAVE_PROBE=1 would make the firmware overwrite the settings file with the probe pattern at every boot")
        if man_file is None or not man_file.is_file() or "TAU_SAVE" not in json.loads(man_file.read_text()).get("macros", []):
            sys.exit("--save-file needs --rbf with its fit manifest (<rbf>.json from tools/vm_fit.py collect) that lists TAU_SAVE: a bitstream without the save RAM would silently keep the settings in the old two-tuning pool")
    if args.save_probe:
        man_probe = Path(str(rbf) + ".json") if args.rbf else None
        if args.variant != "player2" or "DIAG=1" not in (args.build_flags or "").split(",") or args.release_diagnostic or args.diagnostic_core:
            sys.exit("--save-probe needs --variant player2 and a Diagnostic Build (--build-flags DIAG=1,PACKS=1: the flag is required so that the firmware built here is the one packaged): the self-test and its SV rows are diagnostic-only (docs/features/meters/METER_SAVE_FILE_TEST.md)")
        if man_probe is None or not man_probe.is_file():
            sys.exit("--save-probe needs --rbf with its fit manifest (<rbf>.json from tools/vm_fit.py collect): a bitstream without the save RAM would run the probe on nothing")
        if "TAU_SAVE" not in json.loads(man_probe.read_text()).get("macros", []):
            sys.exit(f"--save-probe: {man_probe.name} says this bitstream was not built with TAU_SAVE (macros: {json.loads(man_probe.read_text()).get('macros')}); the Report would show SV PRESENT 0")

    if args.release_diagnostic:
        # The release's Diagnostic Build, in its channel (RELEASE_SYSTEM_SPEC section 4): "TAU Diagnostics" beside TAU, or
        # "TAU Preview Diagnostics" in the Preview channel. It replaces the old alfatreze.TAU_DIAGNOSTIC (own platform, own media copy).
        ch = tau_layout.CHANNELS[args.channel]
        platform, short, title = ch["platform"], ch["diag"], ch["name"]
        core_id, platforms = f"alfatreze.{short}", list(ch["platforms"])
        desc, out = "TAU developer build: settings, Info page and diagnostic tests", root / "work/diagnostics/library-diagnostic/pocket"
    elif args.barcode is not None:
        # Dev channel (B-673, option a): one TAU Dev platform, TAU's media read in place, listed under TAU too. Shortnames may hold
        # spaces (B-673), so the Pocket shows "TAU DEV BARCODE 05" as written.
        nn = f"{args.barcode:02d}"
        platform, short, label = tau_layout.DEV_PLATFORM, f"TAU DEV BARCODE {nn}", f"barcode-study test build {nn}"
        core_id, title, platforms = f"alfatreze.{short}", tau_layout.DEV_PLATFORM_NAME, list(tau_layout.CHANNELS["dev"]["platforms"])
        out = root / f"work/diagnostics/tau-dev-barcode-{nn}/pocket"
    elif args.semver:
        # Preview channel (RELEASE_SYSTEM_SPEC section 4): one rolling "TAU Preview" core (release-style firmware) or "TAU Preview
        # Diagnostics" (diagnostic firmware) on the TAU Preview platform, reading TAU's media in place; the exact version is in
        # core.json and the ROM. Replaces the old one-platform-per-build TAU_0_6_0_A_N scheme.
        sch = tau_layout.channel_of(args.semver)
        if not re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?", args.semver) or sch == "dev" or (sch == "stable" and args.variant != "player2"):
            sys.exit(f"--semver must be a pre-release version such as 0.6.0-preview.2 (or X.Y.Z with --variant player2, a Stable release): got {args.semver!r}")
        ch = tau_layout.CHANNELS[sch]
        platform, title, platforms = ch["platform"], ch["name"], list(ch["platforms"])
        short = ch["diag"] if args.diagnostic_core else ch["core"] if args.variant in ("tempo", "player2") else ch["diag"]
        core_id, label = f"alfatreze.{short}", args.semver
        out = root / f"work/diagnostics/tau-{sch}-{args.semver}{'-diag' if args.diagnostic_core else ''}/pocket"
    else:
        nn = f"{args.number:02d}"
        platform, short, label = tau_layout.DEV_PLATFORM, f"TAU DEV {nn}", f"numbered test build {nn}"
        core_id, title, platforms = f"alfatreze.{short}", tau_layout.DEV_PLATFORM_NAME, list(tau_layout.CHANNELS["dev"]["platforms"])
        out = root / f"work/diagnostics/tau-dev-{nn}/pocket"
    shared_media = len(platforms) > 1                  # reads TAU's library, tau-assets.bin and music in place (B-673 option a)
    # The full version every view shows (owner, 2026-10-08): Select Core row (core.json), splash and Info (the ROM's TAUVER field).
    # SemVer numeric identifiers have no leading zeros, so "dev.5", not "dev.05".
    base_ver = json.loads((src / "Cores/alfatreze.TAU/core.json").read_text())["core"]["metadata"]["version"].split("-")[0]
    full_ver = (None if args.release_diagnostic else args.semver if args.semver else
                f"{base_ver}-dev.barcode.{args.barcode}" if args.barcode is not None else f"{base_ver}-dev.{args.number}")
    if not args.release_diagnostic:
        desc = f"TAU {label}: {kind}, " + (args.note or default_note) + (f" [HANG TEST: the {args.hang_pack.split(':')[0]} pack hangs after 200 pictures]" if args.hang_pack else "") + (" [PRESET READ PROBE]" if args.preset_probe else "") + (" [SAVE PROBE]" if args.save_probe else "")
    if args.semver and not args.note:
        # A Stable or Preview release keeps the core.json description of dist/ (63 characters at most; it also tells people how to get music onto the card); the fuller text goes to info.txt, the About screen.
        desc = json.loads((src / "Cores/alfatreze.TAU/core.json").read_text())["core"]["metadata"]["description"]
        if args.diagnostic_core: desc = "TAU diagnostics: every counter, the Check, diagnostic tests"
        release_info = ("TAU music player for the Analogue Pocket. It plays MP3 and FLAC from the SD card: the music, covers and library index must be put there with Tau Omega "
                        "(the companion app) or with the Python tools in the project repository (tools/sync_media.py). https://github.com/alfatreze/Tau-Alpha\n")

    if out.exists(): shutil.rmtree(out)
    c = out / "Cores" / core_id
    shutil.copytree(src / "Cores/alfatreze.TAU", c)
    if already_reversed: shutil.copy2(rbf, c / "bitstream.rbf_r")
    else: bitrev(rbf, c / "bitstream.rbf_r")
    j = json.loads((c / "core.json").read_text())
    m = j["core"]["metadata"]; m["shortname"] = short
    if full_ver: m["version"] = full_ver
    m["platform_ids"] = platforms
    # core.json description is limited to 63 characters (cores vanish from the menu otherwise, B-142);
    # the full text goes to info.txt, the About-screen field that is meant for it.
    if args.semver and not args.note:
        (c / "info.txt").write_text(release_info)
    if len(desc) > 63:
        (c / "info.txt").write_text(desc + "\n")
        desc = desc[:60] + "..."
    m["description"] = desc
    save(c / "core.json", j)
    slots_lib.add_library_slot(c, persist_words=args.variant != "player2")                       # data slot 5 + persist words 24-26 (27 retired)
    if len(platform) > 15 or not re.fullmatch(r"[a-z0-9][a-z0-9_]*", platform):
        raise ValueError(f"invalid Analogue Pocket platform shortname: {platform!r}")
    if len(short) > 31: raise ValueError(f"core shortname exceeds Pocket limit: {short!r}")
    if c.name != f"{m['author']}.{short}": raise ValueError("core folder does not match author.shortname metadata")
    if not (rom.parent / "tau-cold.bin").exists(): sys.exit(f"{rom.parent}/tau-cold.bin missing")
    slots_lib.add_cold_slot(c)                          # data slot 6 = the cold image
    with_packs = wants_packs(args.variant, args.build_flags)
    if with_packs: declare_packs_slots(c)               # data slots 9 and 10; the bin itself is built below, once the asset folder exists
    if args.save_file:
        slots_lib.add_save_slot(c, args.save_file_params)                                   # data slot 11 = tau-meter-settings.bin (the real file); its seed is written below
    if args.save_probe:
        slots_lib.add_save_probe_slot(c, args.save_probe_params)     # data slot 11 = tau-save-probe.bin (nonvolatile, 8 KB at 0x30000000); its seed file is written below
    slots_lib.add_assets_slot(c)                        # data slot 8 = tau-assets.bin (extra themes; optional file)
    slots_lib.add_cover_slot(c)                         # data slot 7 = the cover image (TIM1 reader, on by default since B-325)
    if shared_media:                                    # library index and tau-assets.bin come from TAU's common/ (platform_ids[1])
        save(c / "data.json", tau_layout.read_shared_media(json.loads((c / "data.json").read_text())))
    a = out / "Assets" / platform
    cd = a / core_id                                   # H4: build-bound files are core-specific (tools/tau_layout.py)
    cd.mkdir(parents=True)
    shutil.copy2(rom, cd / "tau.rom")
    shutil.copy2(rom.parent / "tau-cold.bin", cd / "tau-cold.bin")
    shutil.copy2(src / "Assets/tau/alfatreze.TAU/tau-loading.bin", cd / "tau-loading.bin")
    if args.save_probe and not args.save_probe_no_seed:   # the zeroed seed: the Pocket only writes back a slot it LOADED, so the first file must exist (the installer creates it when missing, never overwrites)
        sd = out / "Saves" / platform / core_id
        sd.mkdir(parents=True)
        (sd / "tau-save-probe.bin").write_bytes(bytes(slots_lib.SAVE_SIZE))
    if args.save_file and not args.save_file_no_seed:
        sd = out / "Saves" / platform / core_id
        sd.mkdir(parents=True)
        (sd / "tau-meter-settings.bin").write_bytes(bytes(slots_lib.SAVE_SIZE))
    if args.preset_probe:
        (cd / "preset-probe.bin").write_bytes(b"TPRB" + bytes((i * 37 + 11) & 255 for i in range(4, 200)))
    if with_packs: build_packs_bin(cd, args.hang_pack)     # every pack, from this tree, in slot order
    if full_ver:
        import tau_version
        try:
            print("version", tau_version.stamp_file(cd / "tau.rom", full_ver, root))
        except tau_version.VersionError as e:
            sys.exit(f"cannot stamp the version into the ROM: {e} (rebuild the firmware with --build-flags)")
    # No Assets/<platform>/<core>/<title>.json any more (RELEASE_SYSTEM_SPEC section 11): no data slot has the instance bit, and it used
    # `variant_select`, a key the instance schema does not have, so the Pocket never read it. Older cards: listed as obsolete in tools/omega_compat.json.
    p = out / "Platforms"; (p / "_images").mkdir(parents=True)
    shutil.copy2(src / "Platforms/_images/tau.bin", p / "_images" / f"{platform}.bin")
    if (src / "Platforms" / f"{platform}.json").is_file():          # TAU's own platform: ship its exact file (shared with TAU)
        shutil.copy2(src / "Platforms" / f"{platform}.json", p / f"{platform}.json")
    else:
        save(p / f"{platform}.json", {"platform": {"category": "Media", "name": title, "year": 2026, "manufacturer": "alfatreze"}})
    man = Path(str(rbf) + ".json") if args.rbf else None
    if man is not None and not man.is_file():                                # an `apdt quartus-fit pull` directory: its macro list and job manifest are the same facts (tools/fit_manifest.py)
        job = Path(rbf).parent / "_apdt_job"
        if (job / "macros.txt").is_file() and (job / "manifest.json").is_file():
            import fit_manifest
            jm = json.loads((job / "manifest.json").read_text()); rq = jm.get("requested", {})
            man.write_text(json.dumps({"name": jm.get("label") or Path(rbf).parent.name, "seed": rq.get("seed"), "macros": fit_manifest.macros_of((job / "macros.txt").read_text()),
                                       "rbf_sha256": args.rbf_sha256, "append": (rq.get("qsf_append_given") or [None])[0], "commit": rq.get("staged_commit"), "rtl_dirty": rq.get("staged_rtl_dirty")}, indent=1) + "\n")
            print(f"note: wrote {man} from the apdt job files ({job})", file=sys.stderr)                    # B-653: what this bitstream was built with (tools/vm_fit.py collect)
    pair_cmd = [sys.executable, "tools/check_fw_bitstream_pair.py", str(out)]
    if man is not None and man.is_file():
        shutil.copy2(man, out / "bitstream-manifest.json")                    # stays in the package root: install_dev_core.py reads it, it is never copied to the card
        pair_cmd += ["--bitstream-manifest", str(out / "bitstream-manifest.json")]
    else:
        print("note: no bitstream manifest for this RBF; the firmware/bitstream FEATURE check is skipped (the version check still runs)", file=sys.stderr)
    r = subprocess.run(pair_cmd, cwd=root)   # B-581
    if r.returncode != 0:
        sys.exit("firmware/bitstream pairing check failed (see above); package left in " + str(out) + " but do not install it")
    # Review M5: a dev package carries its own release manifest next to it (tau-compat.json + a deterministic zip), so the installer
    # and Tau Omega's local-package flow get the same layout and pairing facts as a GitHub release. Needs the fit manifest for the
    # bitstream's CORE_VERSION and features; without one it is skipped with a note (dev builds on dist/'s bitstream).
    if not args.release_diagnostic:
        sys.path.insert(0, str(root / "tools"))
        import tau_compat
        label = args.semver or (f"barcode.{args.barcode}" if args.barcode is not None else args.number)
        if man is not None and man.is_file():
            try:
                cp = tau_compat.build_dev(out, label, rbf=rbf)
                print(f"manifest {cp} ({json.loads(cp.read_text())['release']})")
            except tau_compat.CompatError as e:
                sys.exit(f"tau-compat.json for this dev package failed: {e}")
        else:
            print("note: no fit manifest for this RBF: no tau-compat.json for this dev package (the installer skips its card check)", file=sys.stderr)
    print(core_id, digest(c / "bitstream.rbf_r"), digest(cd / "tau.rom"))

if __name__ == "__main__":
    main()
