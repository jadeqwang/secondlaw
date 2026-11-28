# Second Law — karaoke video (phase 1 of the music video)

Procedural, deterministic, config-driven renderer. The karaoke video and the future full video are
two configs (`configs/karaoke.yaml`, `configs/full_video.yaml`) over the same engine, timeline and
layers.

## Setup

```bash
uv venv ../.venv --python 3.12
uv pip install --python ../.venv/bin/python -r requirements.txt
# system: ffmpeg + ffprobe (libx264, prores_ks, aac)
```
Font: Source Serif 4 Semibold (Adobe, SIL OFL 1.1) is in `style/fonts/` with its licence
(`OFL-SourceSerif4-LICENSE.md`), downloaded from github.com/adobe-fonts/source-serif.

## One command

```bash
make all          # timing build -> layers -> composite -> encode the three MP4s
```
Steps (each is also its own target):

| target | does | output |
| --- | --- | --- |
| `make timing` | `timing/build_timing.py`: sections.yaml/lrc/json from the timing sources | `timing/` |
| `make layers` | renders every layer; ProRes 4444 with alpha per layer + lossless cache of the composite below the lyrics | `layers/<id>.mov`, `layers/_cache/` |
| `make composite` | cache + lyrics layer (+ anything above it) + grade, H.264 picture, per-frame SHA-256 | `out/picture.mp4`, `out/frame_hashes.txt` |
| `make encode` | audio mixes, picture muxed three times (video stream copied, not re-encoded) | `out/second_law_karaoke_{backing,guide,full}.mp4` |

Other targets: `make preview` (half resolution, 12 fps, guide audio → `out/preview.mp4`, ~3 min),
`make still AT=1:23` (one PNG in `out/stills/`), `make stills` (legibility contact sheet at every
line start), `make test` (symmetry test). `WORKERS=n` sets parallelism.

CLI directly: `python -m engine.render --at 1:23 [--dump-layers] [--width 3840 --height 2160]
[--set modules.mandala.radius=0.32]`.

## Adjusting lyric sync (`lyric_offset_ms`)

Set `lyric_offset_ms` in `configs/karaoke.yaml` (positive = lyrics later, negative = earlier), then

```bash
make composite encode
```
Only the lyrics layer re-renders. Everything below the lyrics is read from the lossless cache
written by `make layers` (`layers/_cache`), so no background layer is re-rendered. The offset is
applied inside `modules/lyrics/karaoke.py` only: word sweep, line changes, countdown dots, labels and
the instrumental progress line all move together. To also refresh the exported
`layers/lyrics.mov`, run `make lyrics-layer` (renders only the lyrics layer; the cache is untouched).

Timing changes (new `lyrics_words.json` or `sections.yaml`) affect the background too, so they need
`make all`.

## Adding a footage hook (no code changes)

Add an entry to `footage:` in `timing/sections_params.yaml` (then `make timing`, which copies it into
`sections.yaml`) or in the render config:

```yaml
footage:
  - id: wind_plate
    path: assets/generated/pigment_on_wind.mp4   # video or image
    in: "section:instrumental"                   # time references, never raw times:
    out: "countdown:9"                           #   line_start:N, line_end:N, section:<name>,
    insert_after: mandala                        #   section_end:<name>, countdown:N, "<ref>+1.5"
    blend: screen          # normal | screen | add | multiply
    opacity: 0.5
    grade: true            # pulled toward the palette by style/grade.py (match_footage)
    fit: cover             # or contain
    fade_in: 1.0
    fade_out: 1.0
    # replace: particles   # swap a layer for the clip instead of inserting
    # enabled: false       # keep the entry but switch it off
    # hold_last: true      # after the clip's last frame keep showing it until `out` (forward-only freeze)
    # scale: 1.15          # zoom after the fit;  offset: [dx, dy] shift in frame fractions (+y down)
    # mask: {band: [0.64, 0.97], band_feather: 0.06, band_floor: 0.0,       # keep the lyric band clear
    #        radial: {center: [0.5, 0.45], r: [0.35, 0.95], floor: 0.25, invert: false}}  # r in min(W,H)
    # export_layer: true   # also export layers/<id>.mov (off by default: the clip is already a file)
    # filter: lanczos      # ffmpeg scaler for the fit (default bicubic)
```
Still images (`.png`, `.jpg`, ...) can also `drift`, so that a whole-song plate never looks frozen:
```yaml
    drift:                       # still images only
      from: "section:intro"      # u = clip((t - from) / (to - from), 0, 1); defaults: hook in / out
      to: "fade_black:ending"
      scale: [1.06, 1.16]        # zoom about the frame centre at u = 0 -> 1 (>= 1)
      pan: [[-0.02, 0.0], [0.02, -0.012]]   # view-centre offset at u = 0 -> 1 (fractions of the image)
```
The image is fitted once at the largest zoom (aspect crop, then `filter` upscale) and each frame is a
Lanczos affine resample of it: a pure function of t, linear in time (zoom and pan never reverse), and
checked at load so the image always covers the frame. `ground_grain_plate` (v1) is wired up this way:
hook `plate_ground_grain` in `timing/sections_params.yaml`, normal 40% directly on `pigment_ground`
(listed last so the clips sit above it), lyric band at half strength. Stills: `sh tools/ground_stills.sh`.

After changing only hooks below `lyrics`, `make base composite encode` is enough: `make base` rebuilds
just the base cache and skips the ProRes layer export (module layers are unchanged), which saves time
and ~18 GB of temporary disk.
Time references also accept `fade_black:ending` (the section's `fade_black_by`).

The four approved generated clips are wired up this way in `timing/sections_params.yaml`. Each hook's
`conform:` block (`source`, `stretch`, optional `decimate`) drives `tools/conform_footage.py`, which
writes `assets/generated/video/_conformed/<shot>.mp4` (forward-only minterpolate slow motion at 30 fps,
cut to the hook's range) and records the exact ffmpeg commands in `_conformed/conform_commands.sh`.
After changing a hook's in/out or conform block: `make timing`, `python tools/conform_footage.py`,
then `make layers composite encode`. Check stills with `sh tools/footage_stills.sh`.
Frames are decoded by ffmpeg at the frame's time (source frame = floor((t − in) × src_fps)), the
same way in a single still and in the full render. A hook placed below `lyrics` goes into the cached
base; one placed above it is rendered in the composite pass.

## Layout

```
engine/   config.py (config + time references), clock.py (time → section/beat/bar, eased tracks),
          compose.py (layer stack, footage hooks, blend modes), raster.py, render.py (CLI),
          encode.py (mixes + mux), contact.py (line-start stills)
modules/  background/ground.py, mandala/{geometry,build}.py, particles/wind.py, light/traces.py,
          river/channels.py, lyrics/karaoke.py
style/    palette.json, prompt.txt, grade.py (saturation curve, vignette, film grain), fonts/
configs/  karaoke.yaml, full_video.yaml (stub: no lyrics, intensity 1.0, footage examples)
tests/    test_symmetry.py
```
Visual parameters per section live in `timing/sections_params.yaml` (time-free; times enter only as
`line_start:N`, `start`/`end` or `frac:x` references) and are copied into `sections.yaml`.

## Stack choices and why

* **Python + numpy** for everything per grain: grain positions, reveal/release thresholds and
  closed-form wind trajectories are vectorised arrays (~140k grains per mandala), splatted with
  `np.bincount` (bilinear). This is the fastest way to draw hundreds of thousands of points without
  a GPU dependency, and it is bit-reproducible.
* **skia-python** for anti-aliased thin light lines and text; **HarfBuzz (uharfbuzz)** for real
  shaping (kerning, ligatures) so word extents for the sweep are exact; **OpenCV** for blurs/resizes.
  The glow is blurred at reduced resolution (cheap, soft, no flares).
* **ffmpeg** for every encode/decode: ProRes 4444 (alpha) for layers, lossless x264 RGB for the
  composite cache, H.264 for the picture, AAC 320k. `alimiter` for the guide mix's clip guard.
* **multiprocessing** over fixed 96-frame chunks; every frame is a pure function of
  (frame index, config, timing files, seeds), so chunks are independent.
* **Determinism**: no stepped simulations; all randomness is seeded (film grain per frame index);
  all time-varying parameters are sampled on one fixed 240 Hz grid; worker threads are pinned to 1.
  `render --at` produces the same SHA-256 as the full render (checked in `out/VERIFY.md`).
* **Resolution independence**: geometry is in u = min(W, H) units; line widths, blur radii, cap
  height and grain footprint scale with u/1080. 4K and 9:16 are `--width/--height` changes.

## Audio

* backing = `inputs/stems/instrumental.wav`; full = `inputs/song.wav`
* guide = instrumental + `inputs/stems/vocals.wav` at `audio.guide_vocal_gain_db` (−12 dB). The sum is
  measured first; only if it would exceed −1 dBFS is ffmpeg's lookahead limiter applied at −1 dBFS
  (it touches only those peaks). The decision is logged in `out/audio/mix_report.json`.
