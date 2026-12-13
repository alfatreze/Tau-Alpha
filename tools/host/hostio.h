// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host console and file access for the test programs run by tools/rv32sim.py (see the contract at the top of that file).
 * Contract used by the harnesses in tools/host/ (every function is static, so an unused one costs nothing and warns about nothing):
 *   hputc(c)        one console byte                          hputs(s)    a C string, no newline added
 *   hnl()           a newline                                 hputu(v)    v in decimal
 *   hputu64(v)      a 64-bit value in decimal                 hputx(v)    "0x" and eight upper-case hex digits
 *   hfilesize()     size of the simulator's data file         hread(off, dst, len)  copies up to len bytes from the file at
 *                   off to dst and returns the number copied (fewer at the end of the file, 0 past it)
 *   hexit(code)     stops the run with that exit code (never returns)
 * Because the programs are built with -ffreestanding -nostdlib, the header also defines the four string functions the
 * compiler may call on its own (memcpy, memmove, memset, memcmp); include it in exactly one file of a program. */
#ifndef HOSTIO_H
#define HOSTIO_H
#include <stddef.h>
#include <stdint.h>

#define HIO_BASE 0xF0000000u
#define HIO_REG(off) (*(volatile uint32_t *)(uintptr_t)(HIO_BASE + (off)))

#define HIO_UNUSED __attribute__((unused))

static HIO_UNUSED void hputc(int c) { HIO_REG(0x00) = (uint32_t)c & 0xFFu; }
static HIO_UNUSED void hnl(void) { hputc('\n'); }
static HIO_UNUSED void hputs(const char *s) { while (*s) hputc(*s++); }

static HIO_UNUSED void hputu64(uint64_t v)
{
    char b[21];
    int i = 20;
    b[i] = 0;
    do { b[--i] = (char)('0' + (unsigned)(v % 10u)); v /= 10u; } while (v);
    hputs(b + i);
}

static HIO_UNUSED void hputu(uint32_t v)
{
    char b[11];
    int i = 10;
    b[i] = 0;
    for (;;) { uint32_t q = v / 10u; b[--i] = (char)('0' + (v - q * 10u)); v = q; if (!v) break; }
    hputs(b + i);
}

static HIO_UNUSED void hputx(uint32_t v)
{
    hputs("0x");
    for (int s = 28; s >= 0; s -= 4) hputc("0123456789ABCDEF"[(v >> s) & 15u]);
}

static HIO_UNUSED uint32_t hfilesize(void) { return HIO_REG(0x1C); }

static HIO_UNUSED uint32_t hread(uint32_t off, void *dst, uint32_t len)
{
    HIO_REG(0x10) = (uint32_t)(uintptr_t)dst;
    HIO_REG(0x14) = off;
    HIO_REG(0x18) = len;
    return HIO_REG(0x18);
}

static HIO_UNUSED void hexit(int code)
{
    HIO_REG(0x04) = (uint32_t)code;
    for (;;) { }
}

/* the plain byte loops must not be turned back into calls to themselves */
#define HIO_LIBFN __attribute__((used, optimize("no-tree-loop-distribute-patterns")))

HIO_LIBFN void *memcpy(void *d, const void *s, size_t n)
{
    unsigned char *p = (unsigned char *)d;
    const unsigned char *q = (const unsigned char *)s;
    for (size_t i = 0; i < n; i++) p[i] = q[i];
    return d;
}

HIO_LIBFN void *memmove(void *d, const void *s, size_t n)
{
    unsigned char *p = (unsigned char *)d;
    const unsigned char *q = (const unsigned char *)s;
    if (p < q) { while (n--) *p++ = *q++; }
    else { p += n; q += n; while (n--) *--p = *--q; }
    return d;
}

HIO_LIBFN void *memset(void *d, int c, size_t n)
{
    unsigned char *p = (unsigned char *)d;
    for (size_t i = 0; i < n; i++) p[i] = (unsigned char)c;
    return d;
}

HIO_LIBFN int memcmp(const void *a, const void *b, size_t n)
{
    const unsigned char *p = (const unsigned char *)a, *q = (const unsigned char *)b;
    for (; n; n--, p++, q++) if (*p != *q) return (int)*p - (int)*q;
    return 0;
}

#endif
