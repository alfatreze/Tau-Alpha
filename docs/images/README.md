# Pictures for the README, the guide and social media

**`player/`** holds pictures of TAU 0.9, used by the README and the user guide: 400 x 360 for the Pocket's screen, 640 x 360 for the TV. They are not photos or Pocket screenshots. They come from the player's own screen code (`fw2/ui`, `fw2/gfx`) run on a computer over a software model of the drawing engine, with a made-up library, a made-up cover and a demo signal, so they show no one else's artwork. The tool is `tools/screens/` on `main`; the 0.9 version of it is not in the repository yet.

**`social-preview-1280x640.png`** (GitHub's social preview, uploaded by hand in the repository settings: there is no API for it) and **`tau-alpha-<version>-banner.png`** (2000x640, for the top of the README) are set in Space Grotesk (`third_party/font/`, OFL) and made by `tools/make_social_images.py`. For 0.9.0:

    cd docs/images/player
    python3 ../../../tools/make_social_images.py --version 0.9.0 --shots now-playing.png library.png themes.png theme-classic-gb.png

The words (title, subtitle, bullets, footer) and the colours are constants at the top of the script.
