#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Validate TAU's side-by-side Analogue Pocket package identity and assets."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
CORE_DIR = DIST / "Cores/alfatreze.TAU"
ASSET_DIR = DIST / "Assets/tau/alfatreze.TAU"   # build-bound files are core-specific (tools/tau_layout.py)
PLATFORM_JSON = DIST / "Platforms/tau.json"
PLATFORM_ART = DIST / "Platforms/_images/tau.bin"


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def check_meter_slots(data, names):
    """data slot 10 (tau-meters.bin, the user's meter bin, decision D-M24): when a core declares it, it must be the user's optional file -- not core-specific (every Tau core of the platform shares it), not required (a missing
    file must never stop the core), not deferless -- and the package (`names`: every file path of the zip or folder) must not hold the file, or installing it would overwrite the user's copy. A core without slot 10 (v0.7.1) is fine:
    it ignores the file."""
    for slot in data:
        if slot.get("id") == 10 or slot.get("filename") == "tau-meters.bin":
            assert slot.get("id") == 10 and slot.get("filename") == "tau-meters.bin", f"data slot 10 must be tau-meters.bin: {slot}"
            assert not int(str(slot["parameters"]), 16) & 2, "data slot 10 (tau-meters.bin) must not be core-specific: it is the user's meter bin, shared by every Tau core"
            assert not slot.get("required"), "data slot 10 (tau-meters.bin) must be optional"
            assert slot.get("deferload"), "data slot 10 (tau-meters.bin) must be deferload"
    assert not any(str(n).endswith("tau-meters.bin") for n in names), "tau-meters.bin is the user's file and must never be shipped in a package"


def main():
    core = read_json(CORE_DIR / "core.json")["core"]["metadata"]
    data = read_json(CORE_DIR / "data.json")["data"]["data_slots"]
    platform = read_json(PLATFORM_JSON)["platform"]

    assert core["author"] == "alfatreze"
    assert core["shortname"] == "TAU"
    assert core["platform_ids"] == ["tau"]
    # Pocket hardware does not render the superscript-alpha metadata glyph.
    # Keep OS-visible strings ASCII and carry the brand mark in artwork and in
    # Tau's own framebuffer, where the project controls glyph rendering.
    assert 0 < len(core["description"]) <= 63, "core.json description must be 1..63 characters (Pocket limit)"
    assert "Tau Omega" in core["description"], "the description should say that music is synced with Tau Omega"
    assert core.get("url") == "https://github.com/alfatreze/Tau-Alpha" and len(core["url"]) <= 63, "core.json needs the repository url (openFPGA Library requirement, 63 characters at most)"
    assert platform["name"] == "Tau Alpha - Music Player"
    assert platform["manufacturer"] == "alfatreze"

    firmware = next(slot for slot in data if slot["id"] == 1)
    splash = next(slot for slot in data if slot["id"] == 4)
    assert firmware["filename"] == "tau.rom"
    assert splash["filename"] == "tau-loading.bin"
    assert (ASSET_DIR / firmware["filename"]).is_file()
    assert (ASSET_DIR / splash["filename"]).is_file()
    for slot in data:                                    # H4: every build-bound slot reads from the core's own folder
        if slot.get("filename") in ("tau.rom", "tau-cold.bin", "tau-loading.bin", "tau-packs.bin"):
            assert int(str(slot["parameters"]), 16) & 2, f"data slot {slot['id']} ({slot['filename']}) must be core-specific (parameter bit 1)"
    assert not any((DIST / "Assets/tau/common" / n).exists() for n in ("tau.rom", "tau-cold.bin", "tau-loading.bin", "tau-packs.bin")), \
        "build-bound files must not be in the platform-wide common/ folder"
    check_meter_slots(data, [str(p.relative_to(DIST)) for p in DIST.rglob("*") if p.is_file()])
    assert PLATFORM_ART.stat().st_size == 521 * 165 * 2
    assert (CORE_DIR / "icon.bin").stat().st_size == 36 * 36 * 2

    old_paths = [
        DIST / "Cores/HarpMudd.Mp3Player",
        DIST / "Assets/mp3player",
        DIST / "Platforms/mp3player.json",
        DIST / "Platforms/_images/mp3player.bin",
    ]
    assert not any(path.exists() for path in old_paths)

    # B-456: the Pocket hard-caps interact.json at 16 shown UI entries -- anything past that is
    # silently dropped from BOTH the Core Settings UI and persistence (APF's read-modify-write cycle
    # operates on the same declared list). This is exactly how theme/mode persistence silently broke
    # once: 5 new entries pushed a fine 12-entry file to 17, one over, with no error anywhere.
    interact = read_json(CORE_DIR / "interact.json")["interact"]["variables"]
    assert len(interact) <= 16, (
        f"interact.json has {len(interact)} variables, over the Pocket's hard 16-entry cap "
        "(docs/project/AUDIT_TRAIL.md B-456) -- entries past 16 are silently dropped from both the UI and "
        "persistence, not rejected with an error"
    )

    print("PASS: TAU package identity and side-by-side paths are consistent")


if __name__ == "__main__":
    main()
