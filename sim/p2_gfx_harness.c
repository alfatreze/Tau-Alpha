// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host check of the Player 2 graphics layer (fw2/gfx/gfx.c) against the engine model (sim/p2_engine_model.h). argv: scenario name. Prints "ok name" / "FAIL name" lines. */
#include "p2_engine_model.h"
#include "../fw2/platform/platform.h"
caps_t caps;
#include "../fw2/gfx/gfx.c"
static int fails;
static void chk(const char *name, int ok) { printf("%s %s\n", ok ? "ok  " : "FAIL", name); if (!ok) fails++; }
static void fill_front(uint16_t c) { gfx_rect(0, 0, 400, 360, c); gfx_fence(); }
static uint16_t blendpx(uint16_t s, uint16_t d, uint32_t a) { return em_blend_px(s, d, a); }

static void sc_bracket(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    const int act = gfx_frame_begin();
    chk("begin picks the idle buffer", act == 1 && gfx_cur_buf() == 1 && em_cpu == 1);
    gfx_fence(); chk("the idle buffer starts as a copy of the displayed one", em_px(1, 200, 200) == 0x1111 && em_px(1, 399, 359) == 0x1111);
    gfx_rect(10, 10, 50, 50, 0x2222); gfx_fence();
    for (uint32_t k = 0; k < 40u; k++) gfx_rect(100 + k, 100, 1, 200, 0x2222);          /* a long queue at the moment the flip is requested */
    chk("while drawing, the displayed buffer is untouched and the idle one has the picture", em_px(0, 20, 20) == 0x1111 && em_px(1, 20, 20) == 0x2222);
    gfx_frame_end(act); (void)gfx_front_buf();                              /* frame end only requests the flip; asking which buffer is shown waits for it */
    chk("the flip never lands with commands still queued", em_torn == 0);
    chk("after end the new picture is displayed and drawing goes there again", em_disp == 1 && em_cpu == 1 && em_px(em_disp, 20, 20) == 0x2222 && gfx_cur_buf() == 1);
    gfx_rect(100, 100, 10, 10, 0x3333); gfx_fence();
    chk("incremental drawing after the flip lands in the displayed buffer", em_px(1, 105, 105) == 0x3333);
    const int act2 = gfx_frame_begin(); gfx_rect(0, 0, 400, 360, 0x4444); gfx_frame_end(act2); (void)gfx_front_buf();
    chk("a second full redraw flips back", em_disp == 0 && em_px(0, 200, 200) == 0x4444 && em_cpu == 0);
}
static void sc_blitmode(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    for (uint32_t i = 0; i < 4u; i++) gfx_mb_write(400u * 512u + i * 2u, (uint32_t)(0x20u + 2u * i + 1u) << 16 | (0x20u + 2u * i));   /* a stash plane of indices 0x20..0x27 */
    for (uint32_t i = 0; i < 256u; i++) { gfx_clut_begin(i); gfx_clut_put((uint16_t)(0x8000u + i)); }
    const int act = gfx_frame_begin();
    gfx_rect(0, 0, 400, 360, 0x0001);
    gfx_cblit(0, 400, 30, 30, 8, 1);
    gfx_blit(30, 30, 60, 30, 8, 1);
    gfx_fence();
    chk("a palette blit lands in the idle buffer, not the displayed one", em_px(1, 30, 30) == 0x8020 && em_px(1, 37, 30) == 0x8027 && em_px(0, 30, 30) == 0x1111);
    chk("a copy inside the box reads and writes the idle buffer", em_px(1, 60, 30) == 0x8020 && em_px(1, 67, 30) == 0x8027);
    gfx_sblit(0, 400, 100, 100, 4, 1, 3);
    gfx_fence();
    chk("a scaled blit reads the stash and writes the idle buffer", em_px(1, 100, 100) == 0x0020 && em_px(1, 103, 100) == 0x0021 && em_px(0, 100, 100) == 0x1111);
    gfx_frame_end(act); (void)gfx_front_buf();
    chk("all of it is displayed after the flip", em_px(em_disp, 30, 30) == 0x8020);
    gfx_cblit(0, 400, 200, 200, 8, 1); gfx_fence();
    chk("after the flip a palette blit lands in the displayed buffer", em_px(em_disp, 200, 200) == 0x8020);
}
static void sc_stash(void)
{
    em_reset(); caps.dbuf = 1;
    const int act = gfx_frame_begin();
    const uint32_t t0 = em_cycles;
    gfx_rect_stash(0, 600, 112, 4, 0x5555); gfx_fence();
    chk("stash rows are shared: a fence with the idle buffer as the target completes quickly", em_cycles - t0 < 400000u && em_px(0, 5, 601) == 0x5555);
    gfx_frame_end(act);
}
static void sc_compose(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    chk("compose is possible with nothing pending", gfx_compose_begin(20, 100, 360, 100) == 1 && gfx_cur_buf() == 1);
    gfx_fence(); chk("the compose box starts as a copy of the shown one, outside it the idle buffer is untouched", em_px(1, 30, 110) == 0x1111 && em_px(1, 350, 190) == 0x1111 && em_px(1, 5, 5) == 0);
    gfx_rect(20, 100, 360, 100, 0x6666); gfx_rect(40, 120, 80, 60, 0x7777); gfx_fence();
    chk("the displayed buffer shows nothing of the compose yet", em_px(0, 50, 130) == 0x1111 && em_px(0, 30, 110) == 0x1111);
    gfx_compose_present(20, 100, 360, 100); gfx_fence();                    /* present does not wait for its own copy */
    chk("present copies the box onto the displayed buffer", em_px(0, 50, 130) == 0x7777 && em_px(0, 30, 110) == 0x6666 && em_px(0, 379, 199) == 0x6666);
    chk("present leaves everything outside the box alone and draws on the displayed buffer again", em_px(0, 10, 10) == 0x1111 && em_px(0, 20, 99) == 0x1111 && em_px(0, 380, 150) == 0x1111 && gfx_cur_buf() == 0 && em_cpu == 0);
    chk("a compose is refused while a flip is pending", (em_flip_pending = 1, gfx_compose_begin(20, 100, 360, 100) == 0));
}
static void sc_blend(void)
{
    em_reset(); caps.dbuf = 1;
    chk("the blend probe finds the blend", gfx_blend_ready() == 1);
    gfx_rect_stash(0, 600, 112, 100, 0x0841); gfx_rect(20, 100, 360, 100, 0xF81F); gfx_fence();
    gfx_blend_on(153);
    gfx_blend_blit(0, 600, 20, 100, 360, 100);
    gfx_blend_off();
    const uint16_t want = blendpx(0x0841, 0xF81F, 153);
    chk("a blend moves every pixel of the box toward the strip by the weight", em_px(0, 20, 100) == want && em_px(0, 379, 199) == want && em_px(0, 130, 150) == want && em_px(0, 19, 100) == 0 && em_px(0, 380, 100) == 0);
    gfx_blit(0, 600, 300, 300, 4, 1); gfx_fence();
    chk("a plain blit after blend off is a plain copy", em_px(0, 300, 300) == 0x0841);
    for (int k = 0; k < 12; k++) { gfx_blend_on(153); gfx_blend_blit(0, 600, 20, 100, 360, 100); gfx_blend_off(); }
    const uint16_t sr = 0x0841 >> 11;
    chk("repeated blends converge on the strip colour", (em_px(0, 100, 150) >> 11) <= sr + 1u);
}
static void sc_noblend(void)
{
    em_reset(); caps.dbuf = 1; em_has_blend = 0;
    chk("the blend probe says no on a bitstream without it", gfx_blend_ready() == 0);
}
static void sc_nodbuf(void)
{
    em_reset(); caps.dbuf = 0; em_has_dbuf = 0;
    chk("no double buffer: begin and compose say so", gfx_frame_begin() == 0 && gfx_compose_begin(0, 0, 10, 10) == 0);
    gfx_rect(5, 5, 10, 10, 0x1234); gfx_fence();
    gfx_cblit(0, 400, 30, 30, 8, 1); gfx_frame_end(0); gfx_fence();
    chk("drawing goes to buffer 0 and the registers were not touched", em_px(0, 8, 8) == 0x1234 && em_cpu == 0 && em_disp == 0 && em_nflips == 0);
}
static void sc_bar(void)
{
    em_reset(); caps.dbuf = 0; em_has_dbuf = 0;
    static const uint32_t hs[] = { 1, 5, 60, 127, 128, 200, 323 }, ls[] = { 0, 1, 2, 63, 127, 128, 129, 255, 256, 300, 323, 400, 511, 600 };
    int ok = 1;
    for (uint32_t hi = 0; hi < sizeof hs / sizeof *hs; hi++) for (uint32_t li = 0; li < sizeof ls / sizeof *ls; li++) {
        const uint32_t h = hs[hi], lit = ls[li], eff = lit > 511u ? 511u : lit, want_lit = eff > h ? h : eff;
        gfx_rect(0, 0, 400, 360, 0x0001);
        gfx_bar(10, 20, 7, h, lit, 0xF800, 0x001F); gfx_fence();
        for (uint32_t y = 0; y < 360u; y++) for (uint32_t x = 0; x < 400u; x++) {
            uint16_t want = 0x0001;
            if (x >= 10u && x < 17u && y >= 20u && y < 20u + h && y < 360u) want = (y - 20u) < h - want_lit ? 0x001F : 0xF800;
            if (em_px(0, x, y) != want) ok = 0;
        }
    }
    chk("a bar column: the bottom `lit` rows in the foreground, the rest in the background, for heights to 323 and lit counts past 127 (the two high bits) and past the height", ok);
    gfx_rect(0, 0, 400, 360, 0x0001); gfx_bar(390, 350, 30, 30, 15, 0xF800, 0x001F); gfx_fence();
    chk("a bar is clipped to the visible frame", em_px(0, 399, 359) == 0xF800 && em_px(0, 399, 349) == 0x0001);
}
static void sc_wide(void)
{
    em_reset(); caps.dbuf = 0; em_has_dbuf = 0;
    for (uint32_t i = 0; i < 300u; i += 2u) gfx_mb_write(420u * 512u + i, ((uint32_t)(0x1000u + i + 1u) << 16) | (0x1000u + i));        /* a 300-pixel source row in the stash */
    for (uint32_t i = 0; i < 256u; i++) { gfx_clut_begin(i); gfx_clut_put((uint16_t)(0x4000u + i)); }
    gfx_blit(0, 0, 0, 0, 1, 1); gfx_fence();
    gfx_blit_stash(0, 420, 10, 50, 300, 1); gfx_fence();
    int ok = 1; for (uint32_t i = 0; i < 300u; i++) if (em_px(0, 10 + i, 50) != (uint16_t)(0x1000u + i)) ok = 0;
    chk("a 300-pixel copy from the stash lands whole", ok);
    chk("no command was wider than the row buffer (127)", em_overwide == 0);
    gfx_cblit(0, 420, 20, 60, 300, 1); gfx_fence();
    ok = 1; for (uint32_t i = 0; i < 300u; i++) if (em_px(0, 20 + i, 60) != (uint16_t)(0x4000u + ((0x1000u + i) & 255u))) ok = 0;
    chk("a 300-pixel palette blit lands whole", ok);
    chk("... and again no command wider than 127", em_overwide == 0);
}
static void sc_mbbuf(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    const int act = gfx_frame_begin();
    gfx_rect(0, 0, 400, 360, 0x0000); gfx_fence();                                    /* the mailbox has no ordering with the queue: the report waits for the queue to drain too */
    chk("a frame draws into the idle buffer", act == 1 && gfx_cur_buf() == 1);
    gfx_mb_write_buf(100u * 512u + 10u, 0x22221111u); gfx_mb_write_buf(401u * 512u + 4u, 0x0000ABCDu); gfx_fence();
    chk("a visible-row mailbox write lands in the buffer being drawn into, not in the shown one", em_px(1, 10, 100) == 0x1111 && em_px(1, 11, 100) == 0x2222 && em_px(0, 10, 100) == 0x1111 && em_px(0, 11, 100) == 0x1111);
    chk("a stash-row mailbox write is shared (the same pixels whichever buffer is drawn into)", em_px(0, 4, 401) == 0xABCD);
    gfx_frame_end(act); (void)gfx_front_buf();
    chk("after the flip the written pixels are the ones displayed", em_disp == 1 && em_px(em_disp, 11, 100) == 0x2222);
    const int act2 = gfx_frame_begin(); gfx_rect(0, 0, 400, 360, 0x0000); gfx_fence(); gfx_mb_write_buf(50u * 512u + 20u, 0x44443333u); gfx_frame_end(act2); (void)gfx_front_buf();
    chk("and again the other way round (every view change alternates the buffers)", em_disp == 0 && em_px(em_disp, 20, 50) == 0x3333 && em_px(em_disp, 21, 50) == 0x4444);
}
static void sc_lazyflip(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    const int act = gfx_frame_begin(); gfx_rect(10, 10, 50, 50, 0x2222);
    gfx_frame_end(act);
    chk("frame end does not wait for the vblank: the flip is still pending", em_flip_pending == 1);
    gfx_rect(100, 100, 10, 10, 0x3333);                                    /* drawn before the flip lands: goes to the buffer that is about to be shown */
    chk("asking which buffer is shown settles the flip first", gfx_front_buf() == 1 && em_flip_pending == 0 && em_disp == 1);
    gfx_fence();
    chk("nothing torn; the picture and the later draw are on the displayed buffer, the old one is untouched", em_torn == 0 && em_px(1, 20, 20) == 0x2222 && em_px(1, 105, 105) == 0x3333 && em_px(0, 105, 105) == 0x1111 && gfx_cur_buf() == 1);
    const int a2 = gfx_frame_begin(); gfx_rect(0, 0, 400, 360, 0x4444); gfx_frame_end(a2);
    const int a3 = gfx_frame_begin();                                       /* the flip of a2 is still pending: begin waits for it, it does not refuse */
    chk("a begin right after an end waits for the flip instead of refusing", a2 == 1 && a3 == 1 && em_torn == 0 && em_disp == 0 && gfx_cur_buf() == 1);
    gfx_rect(0, 0, 400, 360, 0x5555); gfx_frame_end(a3);
    chk("a compose right after an end waits for the flip too", gfx_compose_begin(20, 100, 360, 100) == 1 && em_torn == 0 && em_disp == 1 && gfx_cur_buf() == 0);
    gfx_fence();
    chk("the second frame is the one displayed", em_px(1, 200, 200) == 0x5555 && em_px(0, 200, 200) == 0x4444);
}
static void sc_composeseq(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    int ok = 1;
    for (uint32_t t = 0; t < 3u; t++) {
        const uint16_t c1 = (uint16_t)(0x6000u + t), c2 = (uint16_t)(0x7000u + t);
        ok &= gfx_compose_begin(20, 100, 360, 100) == 1;
        gfx_rect(20, 100, 360, 100, c1); gfx_rect(40, 120, 80, 60, c2);          /* queued, no fence of the caller's own */
        gfx_compose_present(20, 100, 360, 100);
        if (t == 0u) chk("present returns without waiting for its own copy", em_qh != em_qt);
        ok &= gfx_cur_buf() == 0 && em_cpu == 0;
    }
    chk("three compose ticks in a row each succeed and the target is the displayed buffer after each", ok);
    gfx_fence();
    chk("the last tick is on screen, outside the box nothing changed, the idle buffer was not left dirty outside the box", em_px(0, 50, 130) == 0x7002 && em_px(0, 30, 110) == 0x6002 && em_px(0, 10, 10) == 0x1111 && em_px(0, 20, 99) == 0x1111 && em_px(1, 10, 10) == 0 && em_torn == 0);
}
static uint32_t wide_calls, wide_pairs, wide_x;
static uint32_t stub_wide(uint32_t x, uint32_t y, const uint8_t **s, uint16_t fg, uint16_t bg)
{
    (void)y; (void)fg; (void)bg; wide_calls++; wide_x = x;
    const uint8_t *p = *s;
    for (; (uint8_t)(p[0] - 1u) < 0x1Fu && p[1] >= 0x80u && x + 16u <= GFX_W; p += 2, x += 16u) wide_pairs++;
    *s = p; return x;
}
static const char *stub_tr(const char *s) { return strcmp(s, "MENU") ? s : "A\x01\x80\x01\x81" "B"; }
static void sc_lang(void)
{
    em_reset();
    const uint32_t a = gfx_text_width("A"), b = gfx_text_width("B");
    chk("with no hooks a built-in string is drawn as written", gfx_str("MENU")[0] == 'M' && gfx_text(0, 0, "A", 1, 0) == a);
    gfx_tr = stub_tr; gfx_wide = stub_wide;
    chk("width: the translation is measured, a wide character is 16 px", gfx_text_width("MENU") == a + 32u + b);
    chk("drawing: the run of wide characters goes to the hook once, after the Latin ones, and Latin goes on after it", gfx_text(10, 0, "MENU", 1, 0) == 10u + a + 32u + b && wide_calls == 1u && wide_pairs == 2u && wide_x == 10u + a);
    chk("an untranslated string is not touched", gfx_text_width("AB") == a + b);
    wide_pairs = 0;
    chk("no room: it stops at the edge instead of looping", gfx_text(GFX_W - 20u, 0, "\x01\x80\x01\x81\x01\x82", 1, 0) == GFX_W - 4u && wide_pairs == 1u);
    chk("a lead byte cut off from its pair is harmless", gfx_text_width("\x01") <= 16u);
    gfx_tr = 0; gfx_wide = 0;
}
static void sc_white(void)
{
    em_reset(); caps.dbuf = 1; fill_front(0x1111);
    gfx_blit(0, 0, 100, 100, 8, 8); gfx_rect(200, 200, 20, 20, 0xFFFF); gfx_fence();
    chk("a white fill right after a copy is white", em_px(0, 205, 205) == 0xFFFF);
    gfx_bar(230, 200, 7, 20, 10, 0xFFFF, 0xFFFF); gfx_blit(0, 0, 100, 120, 8, 8); gfx_bar(240, 200, 7, 20, 10, 0xFFFF, 0xFFFF); gfx_fence();
    chk("white on white after a copy is white in both halves", em_px(0, 242, 202) == 0xFFFF && em_px(0, 242, 218) == 0xFFFF);
    gfx_blit(0, 0, 100, 140, 8, 8); gfx_recover(); gfx_rect(260, 200, 20, 20, 0xFFFF); gfx_fence();
    chk("... and after a recovery", em_px(0, 265, 205) == 0xFFFF);
}
int main(int argc, char **argv)
{
    const char *s = argc > 1 ? argv[1] : "bracket";
    if (!strcmp(s, "bracket")) sc_bracket(); else if (!strcmp(s, "blitmode")) sc_blitmode(); else if (!strcmp(s, "stash")) sc_stash();
    else if (!strcmp(s, "compose")) sc_compose(); else if (!strcmp(s, "blend")) sc_blend(); else if (!strcmp(s, "noblend")) sc_noblend(); else if (!strcmp(s, "nodbuf")) sc_nodbuf(); else if (!strcmp(s, "wide")) sc_wide(); else if (!strcmp(s, "bar")) sc_bar(); else if (!strcmp(s, "mbbuf")) sc_mbbuf(); else if (!strcmp(s, "lazyflip")) sc_lazyflip(); else if (!strcmp(s, "composeseq")) sc_composeseq(); else if (!strcmp(s, "white")) sc_white(); else if (!strcmp(s, "lang")) sc_lang();
    return fails ? 1 : 0;
}
