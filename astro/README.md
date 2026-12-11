# Kannada astrology reels

A second kind of reel, beside the daily AI reels. The AI reels' path is unchanged: their Kaggle notebook
(`kaggle/reel_maker.ipynb`) and their kernel settings come out byte for byte as before.

## How one reel is made

1. **Script.** Nandan approves the Kannada script in `calendar.md` (in his project folder, not here).
2. **Voice, on his Mac.** His own voice, cloned in Kannada (IndicF5, MIT; only his own voice is cloned). Six versions of
   every sentence are made, each is read back by a Kannada speech recogniser, and for each sentence the version with
   every word right and the planned rise and fall of pitch is kept. Then a studio finish. This also gives
   `timing.json`: when every sentence and word is said.
3. **Private upload.** `reel.json` (scenes and on-screen words), `timing.json` and `voice.m4a` go into a **private**
   Kaggle dataset, one per reel. None of it is in this public repository.
4. **Queue.** `python3 scripts/queue_tool.py add-astro <id> <date> <owner>/<dataset> "<title>"` adds the item on its
   fixed day: Monday or Thursday, the day before it is posted. `queue/prompts.json` keeps Mondays and Thursdays free
   of AI items while the series runs (`reserved`).
5. **Kaggle** (the same daily workflow at 03:30 IST). `scripts/make_kernel.py` sees `"kind": "astro-kn"`, builds
   `kaggle/astro_reel.ipynb` (made by `kaggle/build_astro_nb.py`) and attaches the private dataset. The notebook:
   - paints the pictures named in `reel.json` with **z-image** (Z-Image Turbo, Apache-2.0)
   - makes a quiet background with **sfx** (Stable Audio 3); if that fails, `render_reel.py` makes its own drone and bells
   - runs `astro/render_reel.py`: the drawn graphics, the Kannada captions and the voice on top, 1080×1920, 30 fps
6. **Email only.** The reel is emailed to Nandan (attached when it fits). It is **not** made a GitHub release and not
   put on the website, because this repository is public. Nandan checks it and posts it himself.

## render_reel.py

`python3 astro/render_reel.py JOBDIR OUT.mp4 [--workers N] [--stills 1,4.5,20] [--from S --to S]`

- **Drawn, not painted:** everything that states a fact is drawn by code so it is always right: the nine lights
  (the nine grahas), the six lamps (the six Vedangas), the South Indian chart of twelve boxes (no letters or numbers,
  so it shows nobody's real chart). The picture model only paints backgrounds with no text.
- **Captions:** 2 to 4 words at a time, the word being said in gold, Noto Sans Kannada (`fonts/`, SIL Open Font
  Licence) shaped with raqm so Kannada letters join correctly. They sit at 70% of the height, above the part
  Instagram covers with its own buttons and text.
- **Scene effects** (`fx` in `reel.json`): `rush`, `eye`, `two-lights`, `merge`, `lamps`, `rings`, `birth`, `chart`,
  `chart-sweep`, `eye-chart`, `end`. Each scene starts when the voice reaches its first line.
- **Sound:** the voice on top at −14 LUFS; the background about 20 dB under it, and pushed down further while he speaks.

## GPU time

Measured per run in `report.json` (`total_seconds` and every step) and given in the email.
