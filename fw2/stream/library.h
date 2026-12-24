// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 library access (spec section 10): loads the index image (data slot 5) into PSRAM once, proves the PSRAM window first, then answers path/size queries. */
#ifndef P2_LIBRARY_H
#define P2_LIBRARY_H
#include <stdint.h>
#define LIBP_MAX_PATH 200u
extern uint8_t  lib_state;        /* 0 not loaded, 1 loaded, 2 failed */
extern uint8_t  lib_err;          /* LIB_E_* when failed, 0x80 = no PSRAM window */
extern uint32_t lib_ms;           /* load time */
extern uint32_t lib_n_tracks;
extern uint8_t  names_state;      /* the name sidecar tau-names.bin: 0 not tried, 1 loaded, 2 absent or refused */
extern uint8_t  names_err;        /* when 2: 0 not on the card, 1 no root, else NAMES_E_* (cores/names_core.h) */
extern uint32_t names_ms;         /* open + load time */
void     library_load(void);
uint32_t library_path(uint32_t id, char *out, uint32_t cap);      /* returns the length, 0 on failure */
uint32_t library_root(char *out, uint32_t cap);                     /* the media root of the loaded library, 0 when none (the meter presets live under it: tau-presets/<meter id>/) */
uint32_t library_albums(void);                                     /* the loaded index's album and artist counts (0 when no library is loaded): the About page */
uint32_t library_artists(void);
uint32_t library_size(uint32_t id);                                 /* bytes from the details record, 0 when the index has none */
uint32_t library_rate(uint32_t id);                                 /* source Hz from the details record, 0 when unknown */
uint32_t library_secs(uint32_t id);                                 /* the track's length in whole seconds from the index (0 = unknown) */
uint32_t library_codec(uint32_t id);                                /* 1 MP3, 2 FLAC, 0 unknown */
int library_cue(uint32_t id, uint32_t *start, uint32_t *end);          /* 1 and the segment {start, end} samples when the track is a cue segment of its file */
uint32_t library_chapters(uint32_t id, uint32_t *first);                /* the number of chapters of a track (0 = none) and the index of its first */
uint32_t library_chapter_start(uint32_t k);                            /* chapter k's start, samples at the file's rate */
void library_chapter_title(uint32_t k, char *out, uint32_t cap);       /* chapter k's title ("" when it has none) */
uint32_t library_seek_table(uint32_t id, const volatile uint8_t **ent);   /* the MP3 seek table of a track: its entries {byte offset, frame index} (8 B each) and their number, 0 = none */
int library_same_file(uint32_t a, uint32_t b);                         /* 1 when both tracks are in the same album folder and name the same file */
uint32_t library_album_jump(uint32_t id, int dir);                  /* first track of the previous (-1) / next (+1) album, 0xFFFFFFFF at the ends */
/* ReplayGain fields of the details record: flags (bits 4..7 = which exist), gains in centi-dB, peaks Q15. Returns 0 when the index has no details. */
int      library_rg(uint32_t id, uint32_t *flags, int32_t *tg, int32_t *ag, uint32_t *tp, uint32_t *ap);
/* Text of a track for the screen: title, artist and album (empty strings when unknown), and its stream facts. */
void     library_meta(uint32_t id, char *title, uint32_t tcap, char *artist, uint32_t acap, char *album, uint32_t bcap);
int      library_facts(uint32_t id, uint32_t *codec, uint32_t *ch, uint32_t *kbps, uint32_t *rate);
/* Browser access (cores/browse_core.h kinds). Counts and ids per level, the text of a row, and the queue a Play on a track row builds. */
uint32_t library_br_count(uint8_t kind, uint32_t parent);
uint32_t library_br_child(uint8_t kind, uint32_t parent, uint32_t pos);
void     library_br_text(uint8_t kind, uint32_t parent, uint32_t pos, char *out, uint32_t cap);
#define LQ_ALL_NATURAL 0xFEu                                                /* every track in id order (the natural order of Shuffle All) */
#define LQ_ALL_SHUFFLED 0xFFu
/* Fills q (u16 track ids) with the queue for Play on row `pos` of a level; *start is where playback begins in it. Returns the length. */
void     library_set_favs(uint32_t (*word)(uint32_t w));  /* favorites by track id, 32 a word: gives Home its FAVORITES row (the app wires it: stream does not know the user-state file) */
void     library_set_stats(uint32_t (*top)(int recent, uint32_t n_tracks, const volatile uint16_t **ids));   /* MOST PLAYED and RECENT, wired the same way */
int      library_src_name(uint8_t kind, uint32_t parent, char *out, uint32_t cap);      /* the album's, artist's or playlist's own name for a level; 0 = it has none */
void     library_album_facts(uint32_t album, char *artist, uint32_t cap, uint32_t *year, uint32_t *n, uint32_t *secs);
uint32_t library_build_id(void);                     /* the loaded library's build id (a record of another build is not trusted), 0 when none is loaded */
uint32_t library_build_queue(uint8_t kind, uint32_t parent, uint32_t pos, uint16_t *q, uint32_t cap, uint32_t *start, uint32_t seed);
/* The track's pre-converted cover file (album folder + tau-art/cover_128.pal256.timg), 0 when the index says the album has no such sidecar. */
uint32_t library_cover_path(uint32_t id, char *out, uint32_t cap);
uint16_t *library_queue_buf(void);
uint16_t *library_orig_buf(void);                                   /* the natural order, kept to undo a shuffle */                                  /* PSRAM array of LIB_MAX_TRACKS u16 */
/* User playlists (cores/uplist_core.h): `get` gives the section, or 0 when there is no user-state file. Call library_ulist_changed after every edit. */
struct ul_s;
void library_set_ulists(const struct ul_s *(*get)(void));
void library_ulist_changed(void);
void library_ulist_moved(uint32_t i, uint32_t from, uint32_t to);      /* two tracks of playlist i swapped */
void library_ulist_removed(uint32_t i, uint32_t k, uint32_t left);     /* track k of playlist i removed, `left` remain */
uint64_t library_track_key(uint32_t id);                 /* cores/trackkey_core.h; 0 = no library or no such track */
uint32_t library_lyrics(uint32_t id, uint8_t *dst, uint32_t cap, uint32_t *flags);      /* the track's words (cores/lyrics_core.h), 0 = none */
uint32_t library_lang(const char *name, uint8_t *dst, uint32_t cap);      /* a language file of the library folder into dst -> its length, 0 = none or too big */
#endif
