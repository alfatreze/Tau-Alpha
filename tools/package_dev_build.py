#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Package a side-by-side Player 2 test core (fw2/, docs/specs/reference/PLAYER_V2_SPEC.md).

The ROM is work/diagnostics/player2/tau.rom (fw2/build.sh); --build-flags builds it right here first. Reuses the
CURRENT dist/ bitstream unless --rbf is given (then --rbf-sha256 is required: an unaudited RBF is refused).
Name the core with --number (a throwaway iteration), --semver (a release; make_release.py --player2 runs this
twice, the second time with --diagnostic-core) or --barcode.

  python3 tools/package_dev_build.py --number 52 --build-flags PLAYER2=1,FLAC2=1,LPC=1,PACKS=1,DIAG=1
  python3 tools/package_dev_build.py --semver 0.8.0 --rbf R --rbf-sha256 H --build-flags ...   # what make_release.py runs
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_data_slots as slots_lib
import tau_layout

root = Path(__file__).resolve().parent.parent
src = root / "dist"

# The old player's variants (profile, diagnostic, tempo, --release-diagnostic) called the retired fw/build.sh and were removed (B-1316).
KIND, DEFAULT_NOTE = "Player 2 build (new player, docs/specs/reference/PLAYER_V2_SPEC.md)", "new player, S2 platform page"

def fit_macros(rbf):
    """the macros of the bitstream's fit manifest (<rbf>.json), None when there is none"""
    f = Path(str(rbf) + ".json") if rbf else None
    return json.loads(f.read_text()).get("macros", []) if f is not None and f.is_file() else None
def wide_firmware(macros, dist_video):
    """1 when the bitstream has the 1,024-word draw engine, so the firmware must be the WIDE=1 build. No manifest: dist/'s bitstream, which has it when dist/'s video.json has the docked scaler mode."""
    if macros is not None: return int("TAU_WIDE_DRAW" in macros)
    return int(len(dist_video["video"]["scaler_modes"]) > 1)
def wants_packs(build_flags):
    """a build with PACKS=1 carries the meter bins: data slot 9 (tau-packs.bin, shipped, core-specific) and slot 10 (tau-meters.bin, the user's, never shipped)"""
    return "PACKS=1" in (build_flags or "")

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
    ap.add_argument("--variant", choices=("player2",), default="player2", help="kept for old command lines: Player 2 is the only build")
    ap.add_argument("--number", type=int, help="name the core 'TAU DEV NN' (throwaway iteration)")
    ap.add_argument("--barcode", type=int, help="name the core 'TAU DEV BARCODE NN' (alfatreze.TAU_DEV_BARCODE_NN): test builds of the barcode-study branch "
                                                "(keeps its numbering apart from TAU DEV NN and TAU DEV METER NN)")
    ap.add_argument("--semver", help="name the core after the release it works toward, e.g. 0.5.0-alpha.1 "
                                     "(X.Y.Z-tag.N, tag alpha/beta/rc); use for real feature milestones")
    ap.add_argument("--diagnostic-core", action="store_true",
                    help="with --semver: the Diagnostic Build of a Player 2 release ('TAU Diagnostics' or 'TAU Preview Diagnostics' by the version's channel), built with DIAG=1; "
                         "without it the core is the normal build (DIAG=0 in the flags): docs/project/DECISIONS.md D-U02, make_release.py --player2 builds both")
    ap.add_argument("--cover-slot", action="store_true", help="(kept for old command lines; data slot 7, the TIM1 cover image, is always declared now)")
    ap.add_argument("--hang-pack", metavar="KEY[:MODE]", help="a TEST package for the pack watchdog (W4): that meter's pack is replaced by its hang variant (needs PACKS=1; the core's description says so)")
    ap.add_argument("--preset-probe", action="store_true", help="a TEST package for the preset-read measurement (docs/specs/features/meters/METER_PRESETS_EXTERNAL.md step 0b, B-963): writes preset-probe.bin (200 bytes: \"TPRB\" then byte i = (i*37+11) & 255) into the core's Assets folder, which the Diagnostic Build of this firmware opens and reads on every new track (Report rows PP ...)")
    ap.add_argument("--save-probe", action="store_true", help="a TEST package for the meter save file's S1 spike (docs/specs/features/meters/METER_SAVE_FILE_SPEC.md, the S1 ladder in section 7.2): declares the nonvolatile data slot 11 (tau-save-probe.bin, 8,192 bytes, address "
                    "0x30000000) and ships a ZEROED seed file in Saves/<platform>/<core>/ (the installer creates it when missing and never overwrites it). Needs a Diagnostic Build (DIAG=1) and a bitstream built with TAU_SAVE")
    ap.add_argument("--slot128-probe", action="store_true", help="a TEST package for the 128 KiB nonvolatile slot (0.9 user-state file, RTL_BUNDLE_0_9.md section 1a): data slot 12, tau-slot-probe.bin, 131,072 bytes at 0x50000000, a zeroed seed file. Needs --rbf with a fit manifest that lists TAU_SLOT128; read the result with tools/decode_slot_probe.py")
    ap.add_argument("--dock-probe", action="store_true", help="a TEST package for the docked 16:9 raster (RTL_BUNDLE_0_9.md R2, DOCKED_16_9_SPEC.md section 8): video.json gets ONE scaler mode, 640 x 360, aspect 16:9, and the core shows tau_dock_probe's test picture on it (the Pocket's own screen too). Needs --rbf with a fit manifest that lists TAU_DOCKPROBE and TAU_VID24")
    ap.add_argument("--wide-raster", action="store_true", help="the one 24 MHz raster for both screens (DOCKED_16_9_SPEC.md section 10): video.json gets TWO scaler modes, slot 0 = 400 x 360 10:9 (handheld), slot 1 = 640 x 360 16:9 (docked). On by itself when the fit manifest of --rbf lists TAU_WIDE_RASTER")
    ap.add_argument("--user-state-no-seed", action="store_true", help="with --user-state: parameters 0x22 and no seed file (a release; an update must never carry a file over the user's)")
    ap.add_argument("--user-state", action="store_true", help="declare the user-state file (data slot 12, tau-user.bin, 128 KiB; 0.9 favorites). Needs --rbf whose fit manifest lists TAU_USERSLOT")
    ap.add_argument("--userslot-probe", action="store_true", help="a TEST package for the PSRAM-backed user-state slot (RTL_BUNDLE_0_9.md R5): data slot 12, tau-slot-probe.bin, 131,072 bytes at 0x50000000, seeded with the fixed pattern of tools/decode_userslot_probe.py; the file must come back identical after a Quit. Needs --rbf with a fit manifest that lists TAU_USERSLOT")
    ap.add_argument("--save-file", action="store_true", help="declare the REAL meter-settings save slot (data slot 11, tau-meter-settings.bin, 8,192 bytes, address 0x30000000) and ship a ZEROED seed in Saves/<platform>/<core>/ (never overwritten by the installer). "
                    "Needs --rbf with a fit manifest that lists TAU_SAVE, and NO SAVE_PROBE=1 in --build-flags (the probe would overwrite the settings). Works for the normal build (DIAG=0) and the Diagnostic Build")
    ap.add_argument("--save-file-params", choices=("0x2", "0x22"), default="0x2", help="with --save-file: the slot's parameters; 0x22 adds bit 5 (the Pocket fills the memory with 0xFF if the file is missing): probe 2, does the Pocket create the file itself")
    ap.add_argument("--save-file-no-seed", action="store_true", help="with --save-file: ship NO zeroed seed (probe 2: the file is missing on purpose)")
    ap.add_argument("--save-probe-params", choices=("0x2", "0x22"), default="0x2", help="the save slot's parameters: 0x2 (core-specific; the seed file must exist) or 0x22 (adds bit 5, the Pocket fills the memory with 0xFF when the file is missing: the second probe)")
    ap.add_argument("--save-probe-no-seed", action="store_true", help="with --save-probe: ship NO zeroed seed file (the second probe: the slot has parameters 0x22 and the file is missing, to see whether the Pocket creates it itself)")
    ap.add_argument("--note", help="replaces the default text after the build kind in the description")
    ap.add_argument("--rbf", type=Path, help="pair the ROM with this raw Quartus RBF instead of dist/'s")
    ap.add_argument("--rbf-sha256", help="expected SHA-256 of --rbf (required with --rbf)")
    ap.add_argument("--build-flags",
                    help="build the firmware right here (bash fw2/build.sh) with these env flags (comma-separated KEY=VAL, e.g. "
                         "'PLAYER2=1,FLAC2=1,LPC=1,PACKS=1,DIAG=1') just before packaging, so no other build can swap the ROM in between "
                         "(B-448). Omit it to package the ROM already at work/diagnostics/player2/tau.rom.")
    args = ap.parse_args()
    if args.diagnostic_core and not args.semver:
        sys.exit("--diagnostic-core goes with --semver")
    elif [args.number is not None, bool(args.semver), args.barcode is not None].count(True) != 1:
        sys.exit("give exactly one of --number, --semver or --barcode")

    rom = root / "work/diagnostics/player2/tau.rom"
    if args.build_flags is not None:
        env = dict(os.environ); flags = {}
        for kv in args.build_flags.split(","):
            kv = kv.strip()
            if not kv:
                continue
            if "=" not in kv:
                sys.exit(f"--build-flags: '{kv}' is not KEY=VAL")
            k, v = kv.split("=", 1)
            env[k.strip()] = flags[k.strip()] = v.strip()
        # the firmware and the bitstream refuse each other when one has 1,024-word rows and the other has not: the bitstream decides
        fit = args.rbf if args.rbf is None or args.rbf.is_absolute() else root / args.rbf
        want = wide_firmware(fit_macros(fit), json.loads((root / "dist/Cores/alfatreze.TAU/video.json").read_text()))
        if "WIDE" in flags and flags["WIDE"] != str(want):
            sys.exit(f"--build-flags WIDE={flags['WIDE']} does not go with this bitstream (it needs WIDE={want}): leave WIDE out")
        env["WIDE"] = str(want)
        print(f"building player2 ({args.build_flags}) ...", file=sys.stderr)
        r = subprocess.run(["bash", "fw2/build.sh"], cwd=root, env=env)
        if r.returncode != 0:
            sys.exit(f"build failed (fw2/build.sh, {args.build_flags})")
    if not rom.exists():
        sys.exit(f"{rom} missing -- build it first (bash fw2/build.sh, or pass --build-flags)")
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
    if args.dock_probe:
        man_dp = Path(str(rbf) + ".json") if args.rbf else None
        mac_dp = json.loads(man_dp.read_text()).get("macros", []) if man_dp is not None and man_dp.is_file() else []
        if "TAU_DOCKPROBE" not in mac_dp or "TAU_VID24" not in mac_dp:
            sys.exit("--dock-probe needs --rbf with its fit manifest (<rbf>.json) that lists TAU_DOCKPROBE and TAU_VID24: another bitstream would show the 400 x 360 picture on a 640 x 360 mode")
    mac_wr = json.loads(Path(str(rbf) + ".json").read_text()).get("macros", []) if args.rbf and Path(str(rbf) + ".json").is_file() else []
    if args.wide_raster and (args.dock_probe or not {"TAU_WIDE_RASTER", "TAU_VID24"} <= set(mac_wr)):
        sys.exit("--wide-raster needs --rbf with its fit manifest (<rbf>.json) that lists TAU_WIDE_RASTER and TAU_VID24, and no --dock-probe")
    if "TAU_WIDE_RASTER" in mac_wr: args.wide_raster = True      # it asks for scaler slot 1 when docked
    if args.user_state:
        if args.slot128_probe or args.userslot_probe: sys.exit("--user-state and the slot probes all use data slot 12: pick one")
        man_st = Path(str(rbf) + ".json") if args.rbf else None
        if man_st is None or not man_st.is_file() or "TAU_USERSLOT" not in json.loads(man_st.read_text()).get("macros", []):
            sys.exit("--user-state needs --rbf with its fit manifest (<rbf>.json) that lists TAU_USERSLOT")
    if args.userslot_probe:
        if args.slot128_probe: sys.exit("--userslot-probe and --slot128-probe both use data slot 12: pick one")
        man_us = Path(str(rbf) + ".json") if args.rbf else None
        if man_us is None or not man_us.is_file() or "TAU_USERSLOT" not in json.loads(man_us.read_text()).get("macros", []):
            sys.exit("--userslot-probe needs --rbf with its fit manifest (<rbf>.json) that lists TAU_USERSLOT: a bitstream without the slot would give back a zero file")
    if args.slot128_probe:
        man_s128 = Path(str(rbf) + ".json") if args.rbf else None
        if man_s128 is None or not man_s128.is_file() or "TAU_SLOT128" not in json.loads(man_s128.read_text()).get("macros", []):
            sys.exit("--slot128-probe needs --rbf with its fit manifest (<rbf>.json) that lists TAU_SLOT128: a bitstream without the probe would show a zero file forever")
    if args.save_probe and args.save_file:
        sys.exit("--save-probe and --save-file are two different uses of data slot 11: pick one")
    if args.save_probe and "SAVE_PROBE=1" not in flags_list:
        sys.exit("--save-probe needs SAVE_PROBE=1 in --build-flags (the boot self-test is off by default since W2 S2: it overwrites the save RAM)")
    if args.save_file:
        man_file = Path(str(rbf) + ".json") if args.rbf else None
        if "SAVE_PROBE=1" in flags_list:
            sys.exit("--save-file: SAVE_PROBE=1 would make the firmware overwrite the settings file with the probe pattern at every boot")
        if man_file is None or not man_file.is_file() or "TAU_SAVE" not in json.loads(man_file.read_text()).get("macros", []):
            sys.exit("--save-file needs --rbf with its fit manifest (<rbf>.json from tools/vm_fit.py collect) that lists TAU_SAVE: a bitstream without the save RAM would silently keep the settings in the old two-tuning pool")
    if args.save_probe:
        man_probe = Path(str(rbf) + ".json") if args.rbf else None
        if "DIAG=1" not in (args.build_flags or "").split(",") or args.diagnostic_core:
            sys.exit("--save-probe needs a Diagnostic Build (--build-flags DIAG=1,PACKS=1: the flag is required so that the firmware built here is the one packaged): the self-test and its SV rows are diagnostic-only (docs/specs/features/meters/METER_SAVE_FILE_SPEC.md section 7.2)")
        if man_probe is None or not man_probe.is_file():
            sys.exit("--save-probe needs --rbf with its fit manifest (<rbf>.json from tools/vm_fit.py collect): a bitstream without the save RAM would run the probe on nothing")
        if "TAU_SAVE" not in json.loads(man_probe.read_text()).get("macros", []):
            sys.exit(f"--save-probe: {man_probe.name} says this bitstream was not built with TAU_SAVE (macros: {json.loads(man_probe.read_text()).get('macros')}); the Report would show SV PRESENT 0")

    if args.barcode is not None:
        # Dev channel (B-673, option a): one TAU Dev platform, TAU's media read in place, listed under TAU too. Shortnames may hold
        # spaces (B-673), so the Pocket shows "TAU DEV BARCODE 05" as written.
        nn = f"{args.barcode:02d}"
        platform, short, label = tau_layout.DEV_PLATFORM, f"TAU DEV BARCODE {nn}", f"barcode-study test build {nn}"
        core_id, title, platforms = f"alfatreze.{short}", tau_layout.DEV_PLATFORM_NAME, list(tau_layout.CHANNELS["dev"]["platforms"])
        out = root / f"work/diagnostics/tau-dev-barcode-{nn}/pocket"
    elif args.semver:
        # Stable or Preview channel (RELEASE_SYSTEM_SPEC section 4): the normal core, or the Diagnostic Build with --diagnostic-core;
        # the exact version is in core.json and the ROM.
        sch = tau_layout.channel_of(args.semver)
        if not re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?", args.semver) or sch == "dev":
            sys.exit(f"--semver must be a Stable (X.Y.Z) or Preview (X.Y.Z-preview.N) version: got {args.semver!r}")
        ch = tau_layout.CHANNELS[sch]
        platform, title, platforms = ch["platform"], ch["name"], list(ch["platforms"])
        short = ch["diag"] if args.diagnostic_core else ch["core"]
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
    full_ver = (args.semver if args.semver else f"{base_ver}-dev.barcode.{args.barcode}" if args.barcode is not None else f"{base_ver}-dev.{args.number}")
    desc = f"TAU {label}: {KIND}, " + (args.note or DEFAULT_NOTE) + (f" [HANG TEST: the {args.hang_pack.split(':')[0]} pack hangs after 200 pictures]" if args.hang_pack else "") + (" [PRESET READ PROBE]" if args.preset_probe else "") + (" [SAVE PROBE]" if args.save_probe else "")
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
    man_sleep = Path(str(rbf) + ".json") if args.rbf else None
    if man_sleep is not None and man_sleep.is_file() and "TAU_SLEEP" in json.loads(man_sleep.read_text()).get("macros", []):
        j["core"]["framework"]["sleep_supported"] = True          # the bitstream answers the Pocket's 00A0/00A4 (docs/specs/features/playback/SLEEP_RESUME_SPEC.md); without the macro the core stays power-off only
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
    if args.dock_probe:      # the docked 16:9 test: the one scaler mode is the wide raster (video.json of dist/ is 400 x 360, 10:9)
        save(c / "video.json", {"video": {"magic": "APF_VER_1", "scaler_modes": [{"width": 640, "height": 360, "aspect_w": 16, "aspect_h": 9, "rotation": 0, "mirror": 0}]}})
    if args.wide_raster:     # the slot numbers are tau_scanout_wide.sv's SLOT_NARROW and SLOT_WIDE
        save(c / "video.json", {"video": {"magic": "APF_VER_1", "scaler_modes": [{"width": w, "height": 360, "aspect_w": a, "aspect_h": 9, "rotation": 0, "mirror": 0} for w, a in ((400, 10), (640, 16))]}})
    sys.path.insert(0, str(root / "tools"))
    import tau_compat
    (c / tau_compat.CORE_MARKER).write_text(json.dumps(tau_compat.core_marker(root), separators=(",", ":")) + "\n")     # which library index version this core reads (Tau Omega's shared-library rule)
    slots_lib.add_library_slot(c, persist_words=False)                       # data slot 5 only: Player 2's interact.json has no room for the persist words
    if len(platform) > 15 or not re.fullmatch(r"[a-z0-9][a-z0-9_]*", platform):
        raise ValueError(f"invalid Analogue Pocket platform shortname: {platform!r}")
    if len(short) > 31: raise ValueError(f"core shortname exceeds Pocket limit: {short!r}")
    if c.name != f"{m['author']}.{short}": raise ValueError("core folder does not match author.shortname metadata")
    if not (rom.parent / "tau-cold.bin").exists(): sys.exit(f"{rom.parent}/tau-cold.bin missing")
    slots_lib.add_cold_slot(c)                          # data slot 6 = the cold image
    with_packs = wants_packs(args.build_flags)
    if with_packs: declare_packs_slots(c)               # data slots 9 and 10; the bin itself is built below, once the asset folder exists
    if args.save_file:
        slots_lib.add_save_slot(c, args.save_file_params)                                   # data slot 11 = tau-meter-settings.bin (the real file); its seed is written below
    if args.slot128_probe or args.userslot_probe:
        slots_lib.add_slot128_probe_slot(c)                              # data slot 12 = tau-slot-probe.bin (nonvolatile, 128 KiB at 0x50000000); its zeroed seed is written below
    if args.user_state:
        slots_lib.add_user_state_slot(c, "0x22" if args.user_state_no_seed else "0x2")      # data slot 12 = tau-user.bin; its zeroed seed is written below (a release: no seed, the Pocket creates it)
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
    if args.slot128_probe:
        sd = out / "Saves" / platform / core_id
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "tau-slot-probe.bin").write_bytes(bytes(slots_lib.SLOT128_SIZE))
    if args.user_state and not args.user_state_no_seed:
        sd = out / "Saves" / platform / core_id
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "tau-user.bin").write_bytes(bytes(slots_lib.USER_STATE_SIZE))
    if args.userslot_probe:
        import decode_userslot_probe
        sd = out / "Saves" / platform / core_id
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "tau-slot-probe.bin").write_bytes(decode_userslot_probe.seed())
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
    man = Path(str(rbf) + ".json") if args.rbf else None                    # B-653: what this bitstream was built with (tools/vm_fit.py collect)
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
