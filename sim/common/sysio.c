// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Minimal system-call layer for C programs on the RV32IM host simulator (tools/rv32sim.py), for use with sim/common/start.S
 * and sim/common/link.ld. Contract: the console is the simulator's byte register (0xF0000000), so write() to descriptors
 * 1 and 2 prints; reading, files and seeking do not exist (read returns 0 = end of input, others fail with an errno);
 * _sbrk grows the heap from _end and only grows, so heap_used() is also the high-water mark; _exit stops the run through
 * the exit register (0xF0000004). */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/stat.h>

#define SIM_CONSOLE (*(volatile uint32_t *)0xF0000000u)
#define SIM_EXIT    (*(volatile uint32_t *)0xF0000004u)

extern char _end[];
extern char _heap_limit[];
static char *heap_top;

void *_sbrk(ptrdiff_t incr)
{
    if (!heap_top) heap_top = _end;
    if (incr < 0 || (size_t)incr > (size_t)(_heap_limit - heap_top)) {
        errno = ENOMEM;
        return (void *)-1;
    }
    char *old = heap_top;
    heap_top += incr;
    return old;
}

uint32_t heap_used(void)
{
    return heap_top ? (uint32_t)(heap_top - _end) : 0u;
}

int _write(int fd, const char *buf, size_t len)
{
    if (fd != 1 && fd != 2) { errno = EBADF; return -1; }
    for (size_t i = 0; i < len; i++) SIM_CONSOLE = (uint8_t)buf[i];
    return (int)len;
}

int _read(int fd, char *buf, size_t len) { (void)fd; (void)buf; (void)len; return 0; }
int _close(int fd) { (void)fd; errno = EBADF; return -1; }
int _lseek(int fd, int off, int whence) { (void)fd; (void)off; (void)whence; errno = ESPIPE; return -1; }
int _isatty(int fd) { return fd >= 0 && fd <= 2; }

int _fstat(int fd, struct stat *st)
{
    (void)fd;
    st->st_mode = S_IFCHR;
    return 0;
}

int _getpid(void) { return 1; }
int _kill(int pid, int sig) { (void)pid; (void)sig; errno = EINVAL; return -1; }

void _exit(int code)
{
    SIM_EXIT = (uint32_t)code;
    for (;;) { }
}
