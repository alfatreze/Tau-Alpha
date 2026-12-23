#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The user-state file v1 (fw2/cores/ustate_file_core.h, docs/specs/features/build-release/USER_STATE_FILE_SPEC.md) on the host: the firmware's own C code against a RAM model
(sim/p2_ustate_file_harness.c) and against the independent Python reference (tools/user_state.py), byte for byte: random commits, a power cut at any write, damaged bytes, unknown sections, newer versions,
a full overflow table, saturation, a stale library build, the sequence wrap. Mutants of the firmware core (sim/mutants/ustate_file_core_h.mut) must FAIL."""
import random, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate
sys.path.insert(0, str(ROOT / "tools"))
import user_state as us
import toolchain
B = us.BANK
ZERO = bytes(us.FILE_SIZE)


def build(td, bug=0):
    exe = Path(td) / f"ustate{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(exe), str(ROOT / "sim/p2_ustate_file_harness.c")], bug), capture_output=True, text=True, env=toolchain.host_env())
    if r.returncode:
        print(r.stderr)
        sys.exit(1)
    return exe


class H:
    def __init__(self, exe, td):
        self.exe, self.td = exe, Path(td)

    def run(self, data, tear, *args):
        i, o = self.td / "in.bin", self.td / "out.bin"
        i.write_bytes(data)
        r = subprocess.run([str(self.exe), str(i), str(o), str(tear), *map(str, args)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"harness {r.returncode}: {r.stderr}")
        return o.read_bytes(), r.stdout.strip()

    def commit(self, data, lib, edits, plst=None, tear=-1):
        e = [":".join(map(str, x)) for x in edits]
        pl = "=" if plst is None else (bytes(plst).hex() or "-")
        out, txt = self.run(data, tear, "commit", lib, pl, *e)
        return out, int(txt.split("=")[1])

    def get(self, data, lib, tracks):
        _o, txt = self.run(data, -1, "get", lib, *tracks)
        parts = txt.split()
        d = {k: int(v) for k, v in (p.split("=") for p in parts[:4])}
        d["tracks"] = {int(t): (int(f), int(c), int(day)) for t, f, c, day in (p.split(":") for p in parts[4:])}
        return d


def rand_edits(rng, n):
    out = []
    for _ in range(n):
        k = rng.choice("FFPPPLS")
        t = rng.choice([0, 1, 7, 8, 100, 4095, us.TRACKS - 1, us.TRACKS, rng.randrange(us.TRACKS)])
        if k == "F":
            out.append(("F", t, rng.randrange(2)))
        elif k == "P":
            out.append(("P", t, rng.choice([0, 1, 20000, 65535])))
        elif k == "L":
            out.append(("L", rng.choice([1, 300, 0xFFFFFF00])))
        else:
            out.append(("S", rng.choice([1, 2, 3, 0xDEADBEEF, 0x1234DEADBEEF, rng.getrandbits(48)]), rng.choice([0, 1, 5, 300]), rng.choice([0, 1, 2]), rng.choice([0, 9000])))
    return out


def rand_plst(rng):
    return rng.choice([None, None, None, b"", rng.randbytes(1), rng.randbytes(37), rng.randbytes(2000), rng.randbytes(9000)])


def suite(h):
    """-> the list of failed checks."""
    failed = []

    def check(name, ok, extra=""):
        if not ok:
            failed.append(f"{name}  {extra}")
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
        return ok

    rng = random.Random(909)
    cur = ZERO
    ok_all, step = True, 0
    for step in range(120):
        e, pl = rand_edits(rng, rng.choice([0, 1, 3, 20, 60])), rand_plst(rng)
        c_out, c_ret = h.commit(cur, 0x1234, e, pl)
        p_out, p_ret = us.commit(cur, 0x1234, e, pl)
        if c_out != p_out or c_ret != p_ret:
            ok_all = False
            break
        cur = c_out
    check("random commits: the C code and the Python reference give the same 131,072 bytes and the same dropped count", ok_all, f"step {step}")
    # reads agree
    tracks = [0, 1, 7, 8, 100, 4095, us.TRACKS - 1]
    p = us.parse(cur)
    g = h.get(cur, 0x1234, tracks)
    favs, stat = p["sections"].get(b"FAVS", bytes(2048)), p["sections"].get(b"STAT", bytes(us.FIXED[b"STAT"]))
    want = {t: ((favs[t // 8] >> t % 8) & 1, stat[4 + 3 * t], struct.unpack_from("<H", stat, 5 + 3 * t)[0]) for t in tracks}
    check("favorite, play count, day and listened seconds read back as the reference has them", g["tracks"] == want and g["listen"] == struct.unpack_from("<I", stat)[0], (g, want))
    # a power cut at any point of a commit
    base = cur
    edits = [("F", 5, 1), ("P", 9, 100), ("L", 10), ("S", 77, 1, 1, 5)]
    done, _r = us.commit(base, 0x1234, edits, b"new list")
    before, after = us.parse(base), us.parse(done)
    seen = set()
    ok_all, untouched = True, True
    keep = before["active"] or 0
    cuts = [0, 1, 2, 5, 100, 600, 3000, 9000, 14000, 17000, 22000, 30000, 45000, 60000] + list(range(16300, 16420, 7))
    for k in cuts + [10**7]:
        torn, _r = h.commit(base, 0x1234, edits, b"new list", tear=k)
        now = us.parse(torn)
        if now["sections"] == before["sections"] and now["seq"] == before["seq"]:
            seen.add("old")
        elif now["sections"] == after["sections"] and now["seq"] == after["seq"]:
            seen.add("new")
        else:
            ok_all = False
        if torn[keep * B:(keep + 1) * B] != base[keep * B:(keep + 1) * B]:
            untouched = False
    check("a power cut at any sampled write leaves exactly the old or exactly the new state", ok_all and seen == {"old", "new"}, (ok_all, seen))
    check("the valid generation is never modified while the next one is built", untouched)
    # damage: one flipped byte anywhere in the newest generation falls back to the older one (or, if it hits unused zero fill, changes nothing)
    two = done
    a = us.parse(two)["active"] or 0
    newest, older = us.parse(two), us.parse(base)
    used = struct.unpack_from("<I", two, a * B + 16)[0]
    ok_all = True
    for off in [0, 4, 8, 12, 16, 20, 28, 32, 36, 40, 44, 2100, 30000, 32 + used - 1, 32 + used, B - 1] + [rng.randrange(32 + used) for _ in range(40)]:
        d = bytearray(two)
        d[a * B + off] ^= 1 << rng.randrange(8)
        r = h.get(bytes(d), 0x1234, [])
        pp = us.parse(bytes(d))
        hit_used = off < 32 + used
        exp = older if hit_used else newest
        if off in (4, 5) and pp["status"] == "locked":
            ok_all &= r["locked"] == 1
        else:
            ok_all &= pp["seq"] == exp["seq"] and r["active"] == exp["active"]
    check("a damaged byte in the newest generation gives the older generation, never a third state (C and Python agree)", ok_all)
    both = bytearray(two)
    both[40] ^= 1
    both[B + 40] ^= 1
    r = h.get(bytes(both), 1, [5])
    out, _r = h.commit(bytes(both), 0xABCD, [("F", 5, 1)])
    check("both generations damaged: empty state, and the next commit starts again in bank A with seq 1 and the library's build id",
          r["active"] == -1 and r["tracks"][5] == (0, 0, 0) and us.parse(out)["active"] == 0 and us.parse(out)["seq"] == 1 and us.parse(out)["build"] == 0xABCD)
    # a section this version does not know survives
    extra = us.make_bank(5, 7, [(b"FAVS", bytes(2048)), (b"ZZZZ", b"omega data, 23 bytes..."), (b"PLST", b"abc")]) + bytes(B)
    out, ret = h.commit(extra, 7, [("F", 1, 1)])
    po = us.parse(out)
    check("an unknown section is carried byte for byte by the device's commit, and missing sections are added", po["sections"].get(b"ZZZZ") == b"omega data, 23 bytes..." and po["sections"].get(b"PLST") == b"abc" and b"STAT" in po["sections"] and out == us.commit(extra, 7, [("F", 1, 1)])[0], po["order"])
    # stale build
    r = h.get(out, 8, [1])
    out2, _r = h.commit(out, 8, [("S", 99, 1, 1, 3)])
    check("another library build is reported stale and the stored build id is kept", r["stale"] == 1 and h.get(out, 7, [])["stale"] == 0 and us.parse(out2)["build"] == 7)
    # newer version
    newer = bytearray(out)
    newer[4:6] = (2).to_bytes(2, "little")
    got, ret = h.commit(bytes(newer), 7, [("F", 2, 1)])
    check("a file of a newer version is never written", ret == -1 and got == bytes(newer) and us.commit(bytes(newer), 7, [("F", 2, 1)]) == (None, -1))
    # no room
    got, ret = h.commit(out, 7, [], bytes(20000))
    check("a playlist section that does not fit is refused and nothing is written", ret == -1 and got == out and us.commit(out, 7, [], bytes(20000)) == (None, -1))
    largest = us.BANK - 32 - 4 * 12 - 2048 - us.FIXED[b"STAT"] - 4096
    got, ret = h.commit(ZERO, 1, [], bytes([7]) * largest)
    check(f"the largest playlist section ({largest} bytes) fits", ret == 0 and len(us.parse(got)["sections"][b"PLST"]) == largest and got == us.commit(ZERO, 1, [], bytes([7]) * largest)[0])
    # overflow table full and saturation
    e = [("S", 1000 + i, 1, 0, 0) for i in range(412)]
    got, ret = h.commit(ZERO, 1, e)
    check("the overflow table holds 409 tracks; three more are reported dropped", ret == 3 and got == us.commit(ZERO, 1, e)[0], ret)
    e = [("P", 3, 9)] * 300 + [("L", 0xFFFFFFF0), ("L", 0x100), ("S", 5, 200, 0, 0), ("S", 5, 200, 2, 4)]
    got, ret = h.commit(ZERO, 1, e)
    g = h.get(got, 1, [3])
    sv = us.parse(got)["sections"][b"SOVF"]
    check("play counts stop at 255, listened seconds at the u32 limit, overflow counts at 255", g["tracks"][3][1] == 255 and g["listen"] == 0xFFFFFFFF and sv[6] == 255 and got == us.commit(ZERO, 1, e)[0], (g, sv[:8]))
    # 48-bit keys: two that share their low 32 bits are two records
    e = [("S", 0x1111DEADBEEF, 2, 1, 7), ("S", 0x2222DEADBEEF, 3, 0, 9), ("S", 0x1111DEADBEEF, 1, 0, 0)]
    got, ret = h.commit(ZERO, 1, e)
    sv = us.parse(got)["sections"][b"SOVF"]
    check("overflow records keep all 48 bits of the key",
          ret == 0 and got == us.commit(ZERO, 1, e)[0] and sv[:6].hex() == "efbeadde1111" and sv[6] == 3 and sv[10:16].hex() == "efbeadde2222" and sv[16] == 3, sv[:20].hex())
    # sequence wrap
    wrap = us.make_bank(0xFFFFFFFF, 1, [(b"PLST", b"old")]) + us.make_bank(0, 1, [(b"PLST", b"new")])
    check("the sequence wraps: 0 is newer than 0xFFFFFFFF", h.get(wrap, 1, [])["active"] == 1)
    return failed


def main():
    with tempfile.TemporaryDirectory() as td:
        failed = suite(H(build(td), td))
        for bug, what in ((1, "the valid generation overwritten in place"), (2, "the header CRC not inverted"), (3, "unknown sections dropped"), (4, "section CRCs not checked"),
                          (5, "sequence compared as a plain number"), (6, "play count wraps"), (7, "the build id replaced on every commit")):
            try:
                caught = bool(_quiet(H(build(td, bug), td)))
            except Exception:            # a broken core may crash the harness or a check: that is a failure too
                caught = True
            print(("ok   " if caught else "FAIL ") + f"mutant must FAIL: {what}")
            if not caught:
                failed.append(what)
    print("FAILED" if failed else "all ok")
    return 1 if failed else 0


def _quiet(h):
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        return suite(h)


if __name__ == "__main__":
    sys.exit(main())
