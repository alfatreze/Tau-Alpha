#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Reference implementation of the user-state file `tau-user.bin` v1 (docs/specs/features/build-release/USER_STATE_FILE_SPEC.md section 3).

Written independently of the firmware's C code (fw2/cores/ustate_file_core.h); sim/test_p2_ustate_file.py checks the two against each other byte for byte. A Mac-side tool may read a file with `parse`, and may
write one only as a NEW generation (`commit`, seq + 1, in the other bank), never by rebuilding the file from its own copy of the data.

    python3 tools/user_state.py FILE                               # print the active generation
    python3 tools/user_state.py rebase FILE OLD.tdb NEW.tdb OUT    # move favorites and statistics to a rebuilt library index
"""
import struct, sys, zlib

MAGIC = b"TUSR"
VERSION = 1
BANK = 65536
FILE_SIZE = 2 * BANK
HDR = 32
MAX_SECS = 16
TRACKS = 16384
KNOWN = (b"FAVS", b"STAT", b"SOVF", b"PLST")
FIXED = {b"FAVS": 2048, b"STAT": 4 + 3 * TRACKS, b"SOVF": 4096}
SOVF_USED, SOVF_FAV, SOVF_UNFAV = 0x80, 0x01, 0x02
SOVF_KEY, SOVF_REC = 6, 10                                       # an overflow record: 48-bit track key (tools/track_key.py), plays u8, flags u8, last day u16


def _pad(n):
    return (n + 3) & ~3


def _sec_crc(sid, payload):
    return zlib.crc32(sid + struct.pack("<I", len(payload)) + payload) & 0xFFFFFFFF


def _gen(data, bank):
    """-> ('ok', gen) | ('newer', None) | ('bad', None)"""
    g = data[bank * BANK:(bank + 1) * BANK]
    magic, ver, nsec, seq, build, used, z0, z1, crc = struct.unpack_from("<4sHHIIIIII", g, 0)
    if magic != MAGIC:
        return "bad", None
    if ver > VERSION:
        return "newer", None
    if ver != VERSION or nsec > MAX_SECS or used > BANK - HDR or z0 or z1:
        return "bad", None
    pos, secs, crcs = 0, [], b""
    for _ in range(nsec):
        if pos + 12 > used:
            return "bad", None
        sid, length, scrc = struct.unpack_from("<4sII", g, HDR + pos)
        if length > used - pos - 12 or (sid in FIXED and length != FIXED[sid]) or any(s == sid for s, _p in secs):
            return "bad", None
        payload = bytes(g[HDR + pos + 12:HDR + pos + 12 + length])
        if _sec_crc(sid, payload) != scrc:
            return "bad", None
        secs.append((sid, payload))
        crcs += struct.pack("<I", scrc)
        pos += 12 + _pad(length)
    if pos != used or (zlib.crc32(g[:28] + crcs) & 0xFFFFFFFF) != crc:
        return "bad", None
    return "ok", {"seq": seq, "build": build, "used": used, "sections": secs}


def parse(data):
    """-> {'status' ok|none|locked|size, 'active' 0|1|None, 'seq', 'build', 'sections' {id: bytes}, 'order' [id]}"""
    empty = {"status": "size", "active": None, "seq": 0, "build": 0, "sections": {}, "order": []}
    if len(data) != FILE_SIZE:
        return empty
    st = [_gen(data, 0), _gen(data, 1)]
    if any(s == "newer" for s, _g in st):
        return dict(empty, status="locked")
    ok = [g if s == "ok" else None for s, g in st]
    if ok[0] and ok[1]:
        active = 1 if ((ok[1]["seq"] - ok[0]["seq"] + 2**31) % 2**32) - 2**31 > 0 else 0
    else:
        active = 0 if ok[0] else (1 if ok[1] else None)
    if active is None:
        return dict(empty, status="none")
    g = ok[active]
    return {"status": "ok", "active": active, "seq": g["seq"], "build": g["build"], "sections": dict(g["sections"]), "order": [s for s, _p in g["sections"]]}


def make_bank(seq, build, sections):
    """A whole 64 KiB generation; `sections` is a list of (id, payload)."""
    body, crcs = b"", b""
    for sid, payload in sections:
        c = _sec_crc(sid, payload)
        body += struct.pack("<4sII", sid, len(payload), c) + payload + bytes(_pad(len(payload)) - len(payload))
        crcs += struct.pack("<I", c)
    head = struct.pack("<4sHHIIIII", MAGIC, VERSION, len(sections), seq & 0xFFFFFFFF, build, len(body), 0, 0)
    out = head + struct.pack("<I", zlib.crc32(head + crcs) & 0xFFFFFFFF) + body
    if len(out) > BANK:
        raise ValueError("the sections do not fit in a generation")
    return out + bytes(BANK - len(out))


# ---- the PLST section: the user playlists ----
# version u8 (1), playlists u8, next default number u16; each playlist: name length u8, 0 u8, tracks u16, name (Latin-1), 6 bytes of track key per track (tools/track_key.py), little-endian.
PLST_CAP, PLST_LISTS, PLST_TRACKS, PLST_NAME = 10156, 32, 300, 31
PLST_GROW = 9420                                                    # the longest a writer may make it: room stays for the user themes


def plst_pack(lists, next_no):
    """lists: [(name, [key, ...])] -> the section's bytes"""
    if len(lists) > PLST_LISTS:
        raise ValueError("too many playlists")
    out = bytearray(struct.pack("<BBH", 1, len(lists), next_no))
    for name, keys in lists:
        n = name.encode("latin-1")
        if not 1 <= len(n) <= PLST_NAME or len(keys) > PLST_TRACKS:
            raise ValueError("playlist name or length out of range")
        out += struct.pack("<BBH", len(n), 0, len(keys)) + n + b"".join(int(k).to_bytes(6, "little") for k in keys)
    if len(out) > PLST_GROW:
        raise ValueError("playlists do not fit")
    return bytes(out)


def plst_unpack(b):
    """-> (lists, next number); an empty section is no playlists; ValueError for anything malformed"""
    if not b:
        return [], 1
    ver, n, next_no = struct.unpack_from("<BBH", b, 0)
    if ver != 1 or n > PLST_LISTS or len(b) > PLST_CAP:
        raise ValueError("not a playlist section")
    at, lists = 4, []
    for _ in range(n):
        ln, _z, tracks = struct.unpack_from("<BBH", b, at)
        end = at + 4 + ln + 6 * tracks
        if not 1 <= ln <= PLST_NAME or tracks > PLST_TRACKS or end > len(b):
            raise ValueError("bad playlist record")
        lists.append((b[at + 4:at + 4 + ln].decode("latin-1"), [int.from_bytes(b[k:k + 6], "little") for k in range(at + 4 + ln, end, 6)]))
        at = end
    if at != len(b):
        raise ValueError("bytes left over")
    return lists, next_no


def _apply(e, favs, stat, sovf):
    """One edit; -> 1 if dropped. Edits: ('F', track, on) ('P', track, day) ('L', seconds) ('S', key, plays, favflag, day)."""
    if e[0] == "F":
        _k, t, on = e
        if t >= TRACKS:
            return 1
        favs[t // 8] = favs[t // 8] | (1 << t % 8) if on else favs[t // 8] & ~(1 << t % 8)
    elif e[0] == "P":
        _k, t, day = e
        if t >= TRACKS:
            return 1
        at = 4 + 3 * t
        stat[at] = min(255, stat[at] + 1)
        if day:
            struct.pack_into("<H", stat, at + 1, day)
    elif e[0] == "L":
        struct.pack_into("<I", stat, 0, min(0xFFFFFFFF, struct.unpack_from("<I", stat, 0)[0] + e[1]))
    elif e[0] == "S":
        _k, key, plays, flag, day = e
        free = at = None
        k6, plays = int(key).to_bytes(SOVF_KEY, "little"), min(plays, 255)
        for r in range(0, len(sovf) - SOVF_REC + 1, SOVF_REC):
            if not sovf[r + 7] & SOVF_USED:
                free = r if free is None else free
            elif sovf[r:r + SOVF_KEY] == k6:
                at = r
                break
        if at is None:
            if free is None:
                return 1
            at = free
            sovf[at:at + SOVF_REC] = k6 + struct.pack("<BBH", 0, SOVF_USED, 0)
        sovf[at + 6] = min(255, sovf[at + 6] + plays)
        if flag:
            sovf[at + 7] = (sovf[at + 7] & ~(SOVF_FAV | SOVF_UNFAV)) | (flag & (SOVF_FAV | SOVF_UNFAV))
        if day:
            struct.pack_into("<H", sovf, at + 8, day)
    else:
        return 1
    return 0


def commit(data, lib_build, edits, plst=None):
    """-> (new file, edits dropped) or (None, -1) when nothing may be written (a newer version, or no room)."""
    p = parse(data)
    if p["status"] in ("locked", "size"):
        return None, -1
    old = p["sections"]
    favs = bytearray(old.get(b"FAVS", bytes(FIXED[b"FAVS"])))
    stat = bytearray(old.get(b"STAT", bytes(FIXED[b"STAT"])))
    sovf = bytearray(old.get(b"SOVF", bytes(FIXED[b"SOVF"])))
    dropped = sum(_apply(e, favs, stat, sovf) for e in edits)
    secs = [(b"FAVS", bytes(favs)), (b"STAT", bytes(stat)), (b"SOVF", bytes(sovf)), (b"PLST", bytes(plst) if plst is not None else old.get(b"PLST", b""))]
    secs += [(s, old[s]) for s in p["order"] if s not in KNOWN]
    if len(secs) > MAX_SECS:
        return None, -1
    dst = 0 if p["active"] is None else 1 - p["active"]
    try:
        bank = make_bank(p["seq"] + 1 if p["active"] is not None else 1, p["build"] if p["active"] is not None and p["build"] else lib_build, secs)
    except ValueError:
        return None, -1
    return data[:dst * BANK] + bank + data[(dst + 1) * BANK:], dropped


REBASE_KEEP = 300                                                # overflow records a rebase may leave: the other 109 stay free for the player


def index_keys(data):
    """-> (track key of every track, build id) of a library index"""
    import track_key
    import tau_library as L
    ix = L.parse(data)
    return [track_key.key(L.track_path(ix, i)[len(ix.root):], ix.marks[i][0] if ix.marks and ix.tracks[i][6] & L.TF_CUE else None) for i in range(len(ix.tracks))], ix.build_id


def rebase(data, old_keys, new_keys, new_build):
    """Moves the state to another build of the library index (USER_STATE_FILE_SPEC.md section 11). old_keys: the track keys of the index the file belongs to (its build id), None when that index is not known.
    -> (new file, info), (data, None) when there is nothing to do, (None, reason) when it must not be written."""
    p = parse(data)
    if p["status"] in ("locked", "size"):
        return None, p["status"]
    if p["status"] == "none" or not p["build"]:
        return data, None
    old = p["sections"]
    favs, stat, sovf = (bytearray(old.get(s, bytes(FIXED[s]))) for s in (b"FAVS", b"STAT", b"SOVF"))
    at = {}
    for i, k in enumerate(new_keys):
        at[k] = None if k in at else i                           # None: two tracks have the key, neither is chosen
    recs = [(int.from_bytes(sovf[r:r + 6], "little"), sovf[r + 6], sovf[r + 7], struct.unpack_from("<H", sovf, r + 8)[0]) for r in range(0, len(sovf) - SOVF_REC + 1, SOVF_REC) if sovf[r + 7] & SOVF_USED]
    same = p["build"] == new_build
    if same and not any(at.get(k) is not None for k, _n, _f, _d in recs):
        return data, None
    aside, moved = {}, 0                                          # key -> [favorite, plays, day]
    if not same:
        if old_keys is None:
            return None, "unknown"
        f2, s2 = bytearray(len(favs)), bytearray(len(stat))
        s2[:4] = stat[:4]
        for i in range(TRACKS):
            v = [favs[i // 8] >> i % 8 & 1, stat[4 + 3 * i], struct.unpack_from("<H", stat, 5 + 3 * i)[0]]
            if not v[0] and not v[1]:
                continue
            if i >= len(old_keys) or old_keys.count(old_keys[i]) > 1:
                return None, "unclear"
            t = at.get(old_keys[i])
            if t is None:
                aside[old_keys[i]] = v
                continue
            moved += 1
            f2[t // 8] |= v[0] << t % 8
            struct.pack_into("<BH", s2, 4 + 3 * t, v[1], v[2])
        favs, stat = f2, s2
    for k, plays, flag, day in recs:                              # newer than the tables: the favorite mark wins, plays add up
        t = at.get(k)
        v = aside.setdefault(k, [0, 0, 0]) if t is None else [favs[t // 8] >> t % 8 & 1, stat[4 + 3 * t], struct.unpack_from("<H", stat, 5 + 3 * t)[0]]
        if flag & (SOVF_FAV | SOVF_UNFAV):
            v[0] = 1 if flag & SOVF_FAV else 0
        v[1], v[2] = min(255, v[1] + plays), day or v[2]
        if t is not None:
            favs[t // 8] = favs[t // 8] & ~(1 << t % 8) | v[0] << t % 8
            struct.pack_into("<BH", stat, 4 + 3 * t, v[1], v[2])
    keep = sorted((k for k, v in aside.items() if v[0] or v[1]), key=lambda k: (-aside[k][0], -aside[k][1], k))
    table = b"".join(k.to_bytes(6, "little") + struct.pack("<BBH", aside[k][1], SOVF_USED | (SOVF_FAV if aside[k][0] else 0), aside[k][2]) for k in keep[:REBASE_KEEP])
    secs = [(b"FAVS", bytes(favs)), (b"STAT", bytes(stat)), (b"SOVF", table + bytes(FIXED[b"SOVF"] - len(table))), (b"PLST", old.get(b"PLST", b""))]
    secs += [(s, old[s]) for s in p["order"] if s not in KNOWN]
    if len(secs) > MAX_SECS:
        return None, "room"
    try:
        bank = make_bank(p["seq"] + 1, new_build, secs)
    except ValueError:
        return None, "room"
    dst = 1 - p["active"]
    return data[:dst * BANK] + bank + data[(dst + 1) * BANK:], {"moved": moved, "folded": sum(at.get(k) is not None for k, *_ in recs), "aside": len(keep[:REBASE_KEEP]), "dropped": len(keep[REBASE_KEEP:])}


def main(argv):
    if len(argv) == 5 and argv[0] == "rebase":
        (ok, ob), (nk, nb) = index_keys(open(argv[2], "rb").read()), index_keys(open(argv[3], "rb").read())
        data = open(argv[1], "rb").read()
        out, info = rebase(data, ok if parse(data)["build"] == ob else None, nk, nb)
        if out is None:
            print(f"not written: {info}")
            return 1
        open(argv[4], "wb").write(out)
        print(info or "nothing to do")
        return 0
    if len(argv) != 1:
        print(__doc__)
        return 2
    p = parse(open(argv[0], "rb").read())
    print(f"status {p['status']}  bank {p['active']}  seq {p['seq']}  build {p['build']:08x}")
    if p["status"] == "ok":
        favs, stat, sovf = p["sections"].get(b"FAVS", b""), p["sections"].get(b"STAT", b""), p["sections"].get(b"SOVF", b"")
        print(f"favorites {sum(bin(b).count('1') for b in favs)}")
        if stat:
            print(f"listened {struct.unpack_from('<I', stat)[0]} s, tracks played {sum(1 for t in range(TRACKS) if stat[4 + 3 * t])}")
        print(f"overflow records {sum(1 for r in range(0, len(sovf) - SOVF_REC + 1, SOVF_REC) if sovf[r + 7] & SOVF_USED)}")
        print("sections " + ", ".join(f"{s.decode('latin-1')} {len(p['sections'][s])}" for s in p["order"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
