# LYRICS

One of the meters that ship with Tau Alpha (id `3c016eb518cef37b662679b4bad9dc05`, version 1.0.0, Apache-2.0).

This folder is a meter project for the SDK: `tau-meter build .` makes `dist/3c016eb518cef37b662679b4bad9dc05.tmeter`.
The source is the player's own: `src/fw2/ui/meter_pack_lyrics.c` redirects the player's drawing calls to the host table, and `meter_lyrics.c` is the drawing. The player headers it includes are copied under `src/` in the player's folder layout. **To write a new meter, start from the template (`template/` in `tau-alpha-meter-sdk`) and `tau_meter.h`, not from these.**
