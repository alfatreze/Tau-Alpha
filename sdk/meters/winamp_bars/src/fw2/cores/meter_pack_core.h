// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Loader for meter packs (.tmpk) and for the bundle file that carries them (tau-packs.bin), portable like fw2/cores/cold_core.h: no MMIO, no libc, tested on the host under
 * tools/rv32sim.py against files made by tools/pack_meter.py. Pack header, 48 bytes little endian:
 *   0 magic 'TMPK'   4 abi u16   6 meter id u16   8 image size u32 (code + read-only data + the initial values of .data; copied into the slot, CRC'd)
 *   12 origin u32 (the slot address the pack was linked at)   16 entry offset u32   20 image crc32   24 .data offset in the image   28 .data size
 *   32 scratch origin u32 (where .data and .bss run: the on-chip meter scratch)   36 .bss size (zeroed after .data in scratch)
 *   40 pstate offset (state kept in the slot's PSRAM, zeroed)   44 pstate size
 * Refusal order: header (E21), ABI (E22), meter id (E23), origin (E24), sizes (E25: file length exact, image and pstate inside the slot, .data inside the
 * image), CRC (E26), entry inside the image (E27), scratch origin (E28), state larger than the scratch area (E29). A refusal leaves the meter unavailable
 * and the firmware on its built-in meters; nothing is executed.
 * Two steps: mpk_install() verifies a pack and copies its image into its slot (done once, at boot, for every pack in the bundle); mpk_activate() prepares the shared
 * scratch for ONE meter (copies its .data, zeroes its .bss and its slot state), done whenever that meter becomes the active one -- so only the active meter's
 * working state is resident, and switching meters costs a few hundred bytes of copying.
 * Bundle (tau-packs.bin): 'TPKB' u32 | version u16 (1) | count u16 | the packs back to back (each is its own 48-byte header plus image, so its length is
 * 48 + image size). Errors in one pack never affect the others. */
#ifndef TAU_METER_PACK_CORE_H
#define TAU_METER_PACK_CORE_H

#include "library_core.h"

/* The ABI numbers a pack and the firmware agree on (fw2/ui/meter_pack.h adds the host table). Player 2 restarted the ABI at 1 (ABI 2 added text, the stash rectangle and
 * the blend calls for Scope and VU Master; ABI 3 the mailbox, fence and blit calls for Chladni; ABI 4 mtr_in_t.degrade and the bar and scroll methods; ABI 5 the palette
 * load and blit; then versioned: major 1, minor 0 = all of that): the table is a thin layer over gfx_* (not raw engine calls).
 *   scratch: MTR_PACK_SCRATCH_SIZE bytes of hot RAM at a fixed address just under the tag landing zone (fw2/platform/link.ld reserves it in a PACKS build); the active meter's .data and .bss live there.
 *   slots:   MTR_PACK_SLOTS slots of MTR_PACK_SLOT_SIZE in free PSRAM after the cold image (8 MiB + 1 MiB), executed at the 0x24xx_xxxx alias and written through the 0xA4xx_xxxx data alias.
 *            Slot i belongs to meter slot_ids[i] (the manifest's p2.pack id: the meter's index in the registry table). Host tests override the bases (the simulator has no PSRAM window). */
/* Versioned ABI: the u16 in the pack header is major << 8 | minor. A MAJOR change breaks packs (a field removed, reordered or resized, a call's meaning changed): old packs are refused. A MINOR change only APPENDS (a host table
 * entry, an mtr_in_t field): the firmware runs every pack whose minor is not above its own, because the pack never touches what it was not built against. A pack declares the minor it NEEDS (the highest appended entry it
 * uses: `#define MTR_PACK_NEEDS_MINOR n` in its source, default 0), not the firmware's current one, so it keeps running on firmware that predates later additions. sim/test_p2_meter_pack.py fails until the tracked
 * prefix fingerprints and the minor agree with the two structs.
 * Minor 4 appends nothing: it is a promise. A pack that declares it takes a box wider than 400 columns (the docked 16:9 picture: up to 640). A pack with a lower minor never gets one
 * (MTR_PACK_WIDE_MINOR, act_from_row in fw2/ui/meters_packs.c): it was written for the 400-column screen and may size arrays by it, so it is drawn 400 wide in the middle. */
#define MTR_PACK_ABI_MAJOR 1u
#ifndef MTR_PACK_ABI_MINOR
#define MTR_PACK_ABI_MINOR 4u
#endif
#define MTR_PACK_WIDE_MINOR 4u
#define MTR_PACK_ABI ((MTR_PACK_ABI_MAJOR << 8) | MTR_PACK_ABI_MINOR)
#ifndef MTR_PACK_SCRATCH_ORG
#define MTR_PACK_SCRATCH_ORG  0x00026C00u
#endif
#define MTR_PACK_SCRATCH_SIZE 0x1000u
#ifndef MTR_PACK_SLOT_BASE
#define MTR_PACK_SLOT_BASE    0x24900000u
#endif
#define MTR_PACK_SLOT_SIZE    0x10000u
#define MTR_PACK_SLOTS        8u
#define MTR_PACK_STATS        4u
#define MTR_PACK_PROBE_ID_BASE 0x100u   /* header ids from here are window-linked probe copies; the normal installer has no slot for them and skips them */

#define MPK_MAGIC 0x4B504D54u
#define MPK_HDR   48u
#define MPKB_MAGIC 0x424B5054u
#define MPKB_HDR  8u
enum { MPK_OK = 0, MPK_E_NOFILE = 20, MPK_E_HDR = 21, MPK_E_ABI = 22, MPK_E_ID = 23, MPK_E_ORIGIN = 24, MPK_E_SIZE = 25, MPK_E_CRC = 26, MPK_E_ENTRY = 27, MPK_E_SCRATCH_ORG = 28, MPK_E_SCRATCH_CAP = 29,
       MPKB_E_HDR = 30, MPKB_E_FULL = 31,
       MPK_E_STRIKE = 40,   /* not a load refusal: the pack ran and overran its cycle limit three times (cores/pack_strike_core.h) */
       MPK_E_DESC = 41,     /* a pack-only meter's descriptor is missing or damaged (cores/meter_desc_core.h): the meter is not listed */
       MPK_E_DESC_BIG = 42  /* ... or too big for the host's caches */ };

typedef struct {                  /* what an installed pack needs to be activated and called */
    uint32_t meter, size, entry, data_off, data_size, bss, ps_off, ps_size;
} mpk_info_t;

static inline int mpk_install(lib_read_fn rd, void *ctx, uint8_t *win, volatile uint8_t *slot, uint32_t slot_origin, uint32_t slot_cap,
                       uint32_t scratch_origin, uint32_t scratch_cap, uint32_t want_meter, mpk_info_t *info)
{
    if (!rd(ctx, 0u, win, MPK_HDR)) return rd(ctx, 0u, win, 1u) ? MPK_E_HDR : MPK_E_NOFILE;
    if (bytes_ld32le_v(win) != MPK_MAGIC) return MPK_E_HDR;
    const uint32_t abi = bytes_ld16le_v(win + 4), id = bytes_ld16le_v(win + 6), size = bytes_ld32le_v(win + 8), origin = bytes_ld32le_v(win + 12), entry = bytes_ld32le_v(win + 16);
    const uint32_t crc0 = bytes_ld32le_v(win + 20), data_off = bytes_ld32le_v(win + 24), data_size = bytes_ld32le_v(win + 28), s_org = bytes_ld32le_v(win + 32), bss = bytes_ld32le_v(win + 36);
    const uint32_t ps_off = bytes_ld32le_v(win + 40), ps_size = bytes_ld32le_v(win + 44);
    if ((abi >> 8) != MTR_PACK_ABI_MAJOR || (abi & 0xFFu) > MTR_PACK_ABI_MINOR) return MPK_E_ABI;      /* another major, or a pack that needs more than this firmware offers */
    if (id != want_meter) return MPK_E_ID;
    if (origin != slot_origin) return MPK_E_ORIGIN;
    if (size == 0u || size > slot_cap || ps_off < size || ps_off > slot_cap || ps_size > slot_cap - ps_off) return MPK_E_SIZE;
    if (data_off > size || data_size > size - data_off) return MPK_E_SIZE;
    const uint32_t total = MPK_HDR + size;
    if (!rd(ctx, total - 1u, win, 1u)) return MPK_E_SIZE;       /* the last byte must exist; one past it is the caller's business (a bundle continues there) */
    uint32_t crc = BYTES_CRC_INIT;
    for (uint32_t off = 0; off < size; ) {
        uint32_t n = size - off;
        if (n > LIB_WIN) n = LIB_WIN;
        if (!rd(ctx, MPK_HDR + off, win, n)) return MPK_E_SIZE;
        crc = bytes_crc32_update_nib(crc, win, n);
        volatile uint8_t *d = slot + off;
        for (uint32_t i = 0; i < n; i++) d[i] = win[i];
        off += n;
    }
    if (BYTES_CRC_DONE(crc) != crc0) return MPK_E_CRC;
    if (entry >= size) return MPK_E_ENTRY;
    if (s_org != scratch_origin) return MPK_E_SCRATCH_ORG;
    const uint32_t bss_off = (data_size + 3u) & ~3u;
    if (bss_off > scratch_cap || bss > scratch_cap - bss_off) return MPK_E_SCRATCH_CAP;
    info->meter = id; info->size = size; info->entry = slot_origin + entry; info->data_off = data_off; info->data_size = data_size; info->bss = bss; info->ps_off = ps_off; info->ps_size = ps_size;
    return MPK_OK;
}

/* Prepares the scratch and the slot's state for this pack: .data copied from the slot, .bss and the slot state zeroed. Cannot fail: mpk_install checked every size. */
static inline void mpk_activate(const mpk_info_t *info, volatile uint8_t *slot, volatile uint8_t *scratch)
{
    const uint32_t bss_off = (info->data_size + 3u) & ~3u;
    for (uint32_t i = 0; i < info->data_size; i++) scratch[i] = slot[info->data_off + i];
    for (uint32_t i = 0; i < info->bss; i++) scratch[bss_off + i] = 0u;
    for (uint32_t i = 0; i < info->ps_size; i++) slot[info->ps_off + i] = 0u;
}

/* One pack, installed and activated in one call (the test harnesses, and a firmware that has a single pack). */
static inline int mpk_load(lib_read_fn rd, void *ctx, uint8_t *win, volatile uint8_t *slot, uint32_t slot_origin, uint32_t slot_cap,
                    volatile uint8_t *scratch, uint32_t scratch_origin, uint32_t scratch_cap, uint32_t want_meter, uint32_t *entry_addr)
{
    mpk_info_t info;
    const int e = mpk_install(rd, ctx, win, slot, slot_origin, slot_cap, scratch_origin, scratch_cap, want_meter, &info);
    if (e) return e;
    if (rd(ctx, MPK_HDR + info.size, win, 1u)) return MPK_E_SIZE;      /* a single-pack file ends exactly at the image: a trailing byte is a malformed file */
    mpk_activate(&info, slot, scratch);
    *entry_addr = info.entry;
    return MPK_OK;
}

/* ---- the bundle ------------------------------------------------------------------------------------------------------------------------------- */
typedef struct { lib_read_fn rd; void *ctx; uint32_t base; } mpkb_rd_t;
static inline int mpkb_rd(void *c, uint32_t off, uint8_t *dst, uint32_t len) { const mpkb_rd_t *r = (const mpkb_rd_t *)c; return r->rd(r->ctx, r->base + off, dst, len); }

/* Per meter slot: the state of the pack for it. status MPK_OK + info valid = installed; anything else = refused (the code says why) or 0xFF = no pack in the bundle for it. */
typedef struct { uint8_t status; mpk_info_t info; } mpkb_slot_t;

/* The length of a bundle read through `rd` (a data-slot file: its size is not known to the firmware): walk the pack headers and require the last byte of the last pack to exist. 0 when there is no bundle, it is not
 * one, or it is cut short (a truncated file is refused whole: the release ships it with its packs, so a missing tail is damage, not a partial install). `win` needs MPK_HDR bytes. */
static inline uint32_t mpkb_length(lib_read_fn rd, void *ctx, uint8_t *win)
{
    if (!rd(ctx, 0u, win, MPKB_HDR) || bytes_ld32le_v(win) != MPKB_MAGIC || bytes_ld16le_v(win + 4) != 1u) return 0u;
    const uint32_t count = bytes_ld16le_v(win + 6);
    uint32_t off = MPKB_HDR;
    for (uint32_t k = 0; k < count; k++) {
        if (!rd(ctx, off, win, MPK_HDR) || bytes_ld32le_v(win) != MPK_MAGIC) return 0u;
        const uint32_t size = bytes_ld32le_v(win + 8);
        if (size == 0u || size > 0x100000u) return 0u;
        off += MPK_HDR + size;
    }
    return (off > MPKB_HDR && rd(ctx, off - 1u, win, 1u)) ? off : 0u;
}
/* Reads the bundle of `file_len` bytes and installs every pack it finds. `slot_data` is the first slot's data-alias address (slot i is at slot_data + i * MTR_PACK_SLOT_SIZE); `slot_ids[i]` is the meter id slot i belongs to.
 * Returns MPK_OK (even if some packs were refused: see slots[i].status), MPK_E_NOFILE (no file) or MPKB_E_HDR (not a bundle). `seen` receives the number of packs in the file. */
static inline int mpkb_install_all(lib_read_fn rd, void *ctx, uint8_t *win, uint32_t file_len, volatile uint8_t *slot_data, const uint16_t slot_ids[MTR_PACK_SLOTS],
                            uint32_t scratch_origin, uint32_t scratch_cap, mpkb_slot_t slots[MTR_PACK_SLOTS], uint32_t *seen)
{
    for (uint32_t i = 0; i < MTR_PACK_SLOTS; i++) slots[i].status = 0xFFu;
    *seen = 0u;
    if (file_len == 0u || !rd(ctx, 0u, win, MPKB_HDR)) return MPK_E_NOFILE;
    if (bytes_ld32le_v(win) != MPKB_MAGIC || bytes_ld16le_v(win + 4) != 1u) return MPKB_E_HDR;
    const uint32_t count = bytes_ld16le_v(win + 6);
    uint32_t off = MPKB_HDR;
    for (uint32_t k = 0; k < count; k++) {
        if (off + MPK_HDR > file_len || !rd(ctx, off, win, MPK_HDR)) return MPK_OK;       /* a truncated bundle: what came before stays */
        const uint32_t id = bytes_ld16le_v(win + 6), size = bytes_ld32le_v(win + 8);
        const uint32_t next = off + MPK_HDR + size;
        if (bytes_ld32le_v(win) != MPK_MAGIC || size == 0u || next > file_len) return MPK_OK;    /* cannot find the next pack: stop here */
        (*seen)++;
        int s = -1;
        for (uint32_t k2 = 0; k2 < MTR_PACK_SLOTS; k2++) if (slot_ids[k2] == id) s = (int)k2;
        if (s < 0) { off = next; continue; }                                                /* a meter that cannot be a pack here: skipped */
        mpkb_rd_t r = { rd, ctx, off };
        slots[s].status = (uint8_t)mpk_install(mpkb_rd, &r, win, slot_data + (uint32_t)s * MTR_PACK_SLOT_SIZE, MTR_PACK_SLOT_BASE + (uint32_t)s * MTR_PACK_SLOT_SIZE,
                                               MTR_PACK_SLOT_SIZE, scratch_origin, scratch_cap, id, &slots[s].info);
        off = next;
    }
    return MPK_OK;
}
#endif
