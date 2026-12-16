// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Byte helpers shared by every file-format core: little- and big-endian loads from a byte buffer and the zlib CRC-32 (reflected polynomial 0xEDB88320,
 * init 0xFFFFFFFF, final xor 0xFFFFFFFF; equal to Python's zlib.crc32). Pure, no libc, no MMIO; host-tested by sim/test_bytes_core.py.
 *
 * CRC-32 comes in three shapes. bytes_crc32(p, n) is the whole checksum. bytes_crc32_update(c, p, n) and bytes_crc32_byte(c, b) carry the raw register
 * (start at BYTES_CRC_INIT, finish with BYTES_CRC_DONE) for data that arrives in pieces. bytes_crc32_update_nib is the same function with a 64-byte nibble
 * table, about twice as fast: the library, cold-image, assets and pack loaders run it over large files; the small records use the bitwise loop.
 *
 * Loads: bytes_ld16le / bytes_ld32le / bytes_ld32be read plain memory; the _v forms read through a volatile pointer (the PSRAM images and the uncached tag
 * window), one byte access each, in address order. */
#ifndef BYTES_CORE_H
#define BYTES_CORE_H
#include <stdint.h>

#define BYTES_CRC_INIT 0xFFFFFFFFu
#define BYTES_CRC_DONE(c) (~(c))

static inline uint32_t bytes_crc32_byte(uint32_t c, uint32_t b)
{
    c ^= b & 0xFFu;
    for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    return c;
}
static inline uint32_t bytes_crc32_update(uint32_t c, const uint8_t *p, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++) { c ^= p[i]; for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u))); }
    return c;
}
static inline uint32_t bytes_crc32(const uint8_t *p, uint32_t n) { return BYTES_CRC_DONE(bytes_crc32_update(BYTES_CRC_INIT, p, n)); }

static const uint32_t bytes_crc_nib[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu, 0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu };
static inline uint32_t bytes_crc32_update_nib(uint32_t c, const uint8_t *p, uint32_t n)
{
    while (n--) {
        c ^= *p++;
        c = bytes_crc_nib[c & 15u] ^ (c >> 4);
        c = bytes_crc_nib[c & 15u] ^ (c >> 4);
    }
    return c;
}

static inline uint32_t bytes_ld16le(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8); }
static inline uint32_t bytes_ld32le(const uint8_t *p) { return bytes_ld16le(p) | (bytes_ld16le(p + 2) << 16); }
static inline uint32_t bytes_ld32be(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }
static inline uint32_t bytes_ld16le_v(const volatile uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8); }
static inline uint32_t bytes_ld32le_v(const volatile uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }
#endif
