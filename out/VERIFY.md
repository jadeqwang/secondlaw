# Render engine verification (2026-11-27; generated footage added 2026-11-28, see section 7)

Timing used: `timing/lyrics_words.json` meta.timing_source = "reconciled: Suno alignment + wav2vec2-CTC
(MMS_FA) + stable-ts(large-v3) …" (final, not provisional; 100 BPM, beat 0.600 s from sections.yaml).
`sections.yaml` rebuilt with `python timing/build_timing.py` right before the final render.

## Deliverables

| file | spec |
| --- | --- |
| `out/second_law_karaoke_backing.mp4` | 1920×1080, 30 fps, H.264 High@4.2 yuv420p (CRF 18, `-tune grain`, VBV 40M/60M), AAC 320k 48 kHz, 216.53 s, 1.26 GB |
| `out/second_law_karaoke_guide.mp4` | same picture; instrumental + vocals at −12 dB |
| `out/second_law_karaoke_full.mp4` | same picture; `inputs/song.wav` |
| `layers/{pigment_ground,mandala,particles,light_traces,river,lyrics}.mov` | ProRes 4444, yuva444p12le (straight alpha), 6496 frames each, ~13 GB total |
| `layers/_cache/` | lossless RGB composite below the lyrics (lets `lyric_offset_ms` re-render the lyrics layer only) |

The picture was encoded once (`out/picture.mp4`) and stream-copied into the three MP4s. Average video
bitrate is ~46 Mb/s: the 4% film grain is what drives it; the VBV cap keeps it TV-playable.

Guide mix clip guard: instrumental + vocals×10^(−12/20) peaks at −0.9 dBFS (1 sample above −1 dBFS), so
ffmpeg's lookahead `alimiter` was applied at −1 dBFS (max gain reduction 0.1 dB on that one peak; the
rest of the mix is untouched). Backing peak −0.9 dBFS, full mix −3.4 dBFS (not processed).
Details: `out/audio/mix_report.json`.

## 1. Determinism

Every final frame's SHA-256 (of the exact RGB buffer sent to the encoder) is logged.

* Full render, composite path (layers pass → lossless cache → lyrics + grade): `out/frame_hashes.txt`.
* Full render, direct in-memory path (`render --direct`, no cache): `out/frame_hashes_direct.txt`.
  **All 6496 hashes identical between the two paths** (`cmp` clean).
* Standalone single frames via `render --at` vs the full render:

| frame | t (s) | `--at` sha256 | full-render sha256 | match |
| --- | --- | --- | --- | --- |
| 0 | 0.000 | 92dd10f056b00697… | 92dd10f056b00697… | yes |
| 750 | 25.000 | 10fb86d85c1b9ce1… | 10fb86d85c1b9ce1… | yes |
| 2104 | 70.133 | cd2c67268c5f7b11… | cd2c67268c5f7b11… | yes |
| 2146 | 71.533 (line 7 start, line change) | d2eb7c71bbdc5f49… | d2eb7c71bbdc5f49… | yes |
| 4950 | 165.000 | 098cf3ce80b1fca7… | 098cf3ce80b1fca7… | yes |
| 6495 | 216.500 | 1f56bd4f609fab80… | 1f56bd4f609fab80… | yes |

Stills: `out/stills/det_<frame>.png`.

## 2. Symmetry (geometry, not pixels)

`tests/test_symmetry.py` (`make test`): for both mandalas and 15 build states (2%…100% built, and
0.5/1.5/3 s into the chorus-1 ripple), the set of grains resting in the mandala layer before wind
scatter is rotated by 2π/8 and every rotated grain must coincide (KD-tree nearest neighbour, tol 1e-9
radius) with a grain of the set carrying the same colour and weight. Light-trace outlines are checked
the same way. Max error 1.05e-15 (float rounding). PASS. Full output: `out/verify_symmetry.txt`.
Symmetry is exact by construction: one sector is generated and rotated; every attribute the build
uses (reveal threshold, colour, shade, settle offset, ripple) is a function of the sector-local index
and radius only. Camera rotation/zoom act on the whole set. Only the wind release (scatter) breaks it.

## 3. Legibility

`out/stills/line_01.png … line_18.png` (a still at every line's first word) and the grid
`out/stills/contact_sheet.png`. I looked at all 18. On the first pass, lines 7 and 15 (0.3 s after the
previous line ends) and line 8 had the outgoing line overlapping the incoming one. Fixed: on a line
change the outgoing line now scrolls up in lockstep with the incoming line, so they never overlap. In
short gaps the scroll is shortened so it always finishes ≥ 60 ms before the first word. Outgoing
lines are drawn beneath current ones and lose their dark halo at once. After the fix every line start
shows the current line clear in the top slot. The pigment, particles and traces never cross the text:
mandala centre sits above the lyric band, there is a soft dark band + per-glyph halo, and airborne
grains are dimmed 55% inside the band.

## 4. Footage hook (config only)

Made `out/test/testsrc.mp4` (ffmpeg testsrc2, 1280×720, 20 s). Added to `timing/sections_params.yaml`:
`footage: [{id: test_clip, path: out/test/testsrc.mp4, in: "section:instrumental", out: "countdown:9",
insert_after: mandala, blend: screen, opacity: 0.8, grade: false}]`, ran `build_timing.py`, rendered
`--at 1:30` → `out/stills/footage_hook_on.png` (test pattern behind the mandala, burnt-in timecode
00:00:09.367 = 90.0 − instrumental start 80.63: frame mapping correct). Rendered twice, same hash
(b0bdf841…). Restored `footage: []`, rebuilt, re-rendered → `out/stills/footage_hook_off.png`.
No code changed. `replace: <layer id>` swaps a layer for a clip in the same way.

## 5. No reverse motion (forward-only by construction)

* **Clock**: every parameter is a piecewise-linear track eased by convolution with a positive Hann
  kernel (1.5 beats), which preserves monotonicity. Progress, scatter and river tracks are then also
  clamped with a running max. Rotation angle and wind displacement are integrals of non-negative
  rates, so they never decrease. Camera zoom: one intro pull-back (1.06→1.0), then constant (the
  verse-2 return to 1.0 in sections_params was removed to avoid ping-pong).
* **Mandala**: each grain has one arrival time (first time progress ≥ its reveal threshold) and one
  release time (first time scatter ≥ its release threshold). Settle is a one-way inward slide. The
  ripple is a brightness wave plus a monotone outward loosening; grains never move back.
* **Wind**: released grains move along x by k·(Wc(t) − Wc(τ)) (monotone), lift is 1 − e^(−s), and the
  curl-noise wobble is a bounded, divergence-free lateral sway on top of a monotone drift. Arriving
  grains follow target − D·u^1.7 with u decreasing in t, so x only increases. A released grain is never
  re-drawn in the mandala.
* **Light traces**: the intro draw-on fraction is monotone. Residual strength grows with the released
  fraction (monotone). Intensity changes are fades, not motion.
* **River**: channels are born, drawn downstream, run dry and fade in a fixed order on a monotone q.
  A channel is never re-activated and each has its own seeded course (no old path). Motes move
  downstream on a monotone river clock that slows almost to a stop from line 18 ("Never travels
  back") and resumes with the surge.
* **Lyrics**: the sweep only advances; lines only scroll up; dissolve thresholds only rise.
* **Background**: static.

## 6. Render time (1080p30, 6496 frames, on a shared machine: other agents' Blender and Chrome were running, so 12 workers because of RAM)

| pass | time |
| --- | --- |
| `--direct` full picture in one in-memory pass (render + H.264 slow) | **18.2 min** |
| `make layers` (6 ProRes 4444 layer exports + lossless base cache) | 32.0 min |
| `make composite` (lyrics-only re-render + grade + H.264) | 6.3 min |
| `make lyrics-layer` (re-export layers/lyrics.mov only, after the line-change fix) | 4.6 min |
| `make encode` (3 mixes + 3 muxes) | ~1 min |
| `make preview` (960×540, 12 fps) | 2.8 min |

The picture alone is within the 30 min target. The 4-step `make all` takes ~40 min because exporting
six ProRes 4444 layers dominates. Optimisations done: vectorised `np.bincount` grain splatting, cached
static geometry and per-grain arrival/release times per seed, glow blurred at ¼ resolution, in-place
premultiplied blends, single-threaded workers, glibc `mallopt` to stop per-frame page-fault churn
(0.73 → 0.40 s/frame single core).

## Resolution independence

`render --at 1:08 --width 3840 --height 2160` → `out/stills/res_3840x2160.png`;
`--width 1080 --height 1920` → `out/stills/res_1080x1920.png`. Both render correctly with geometry,
line widths, grain footprint and cap height scaled. In 9:16 the lyric size is shrunk to fit the
widest line, so it would need a two-line wrap later (vertical is out of scope).

## 7. Generated footage (2026-11-28)

The four artist-approved clips (manifest `video` entries with `selected: true`, seedance-2.0, 1080p,
24 fps, 10 s) are in the render through the footage hook. The previous deliverables are in
`out/prev_v1/` (with `frame_hashes_v1.txt` and `VERIFY_v1.md`).

**Conform** (`tools/conform_footage.py`; the exact commands are in
`assets/generated/video/_conformed/conform_commands.sh`): the source is slowed by a uniform `setpts`
stretch, then `minterpolate` (mci/aobmc/bidir, scene-cut detection off) makes 30 fps. It plays forward only:
no loops and no reversal. Where the slow motion is shorter than the hook, the engine's `hold_last`
keeps showing the clip's own decoded last frame, so the hold is bit-identical. It is never replaced by the keyframe still.
Frame blending was rejected because at 3.5x it double-exposes every grain. All-intra encoding was
rejected because it made the grain shimmer (4x the frame-to-frame difference). The files are x264 CRF 12, GOP 30, 279 MB total.

| hook (karaoke_usage) | song range (s) | retime | stack / blend / opacity | placement + mask |
| --- | --- | --- | --- | --- |
| intro_grains_fall take_1 | 4.50 → 22.33 (`countdown:1-0.3`) | x2.0. The clip grain lands at 10.5 s, together with the procedural grain. Source 0–8.9 s used | above pigment_ground, under mandala/light_traces; screen 0.35; grade 0.25 | offset up 15% H (light line out of the band); lyric band 0.64–0.97 cleared; centre-weighted radial (floor 0.25); fades 2.5/2.5 s |
| instrumental_pigment_wind take_2 | 81.03 → 118.22 (`countdown:9-0.4`) | x3.5 (35 s), then 2.2 s hold on the near-empty last frame | above mandala, under particles; screen 0.30; grade 0.5 | band 0.66–1.0 at 35% (INSTRUMENTAL label, progress line and the clip's gravel floor); fades 2.5/3 s |
| verse2_cell_division_light take_2 | 121.02 → 158.25 (verse 2) | even source frames only (the clip moves every other frame), x3.7: growth now ~128–143 s | above pigment_ground, under mandala; screen 0.20; grade 0.5 | scale 1.15, offset up 10%; lyric band 0.60–1.0 cleared; mandala-centre hole (radial invert, floor 0.35), so it reads upper/outer; fades 3/3 s |
| outro_braided_river take_2 | 177.06 → 214.50 (`fade_black:ending`) | x1.38: the course change ends at 190.86, before line 18 "Never travels back" (190.906). Holds its own last frame for 23.6 s | above pigment_ground, under river; screen 0.25; grade 0.5 | lyric band 0.64–0.97 at 35%; 4 s fade-out 210.5–214.5, together with the river lines |

**Engine changes** (minimal; determinism kept):
* `Footage` hooks gain `hold_last`, `scale`, `offset` and `mask` (band + radial; computed once per hook).
* New time reference `fade_black:<section>`.
* `--layers` no longer exports footage hooks as ProRes unless `export_layer: true`. They are already files and still go into the base cache. This saves ~1.5 GB per clip, which the disk did not have.

**Checks**
* Stills `out/stills/footage_{intro,wind,cell,river}_<t>.png` (`sh tools/footage_stills.sh`) at the first and last moments, at line starts and inside each range. I looked at all of them. Lyrics and the INSTRUMENTAL label are fully legible. The clips stay under the mandala/particles/river. Nothing hard crosses the lyric band.
* No pop: the boundary frames of every hook (4.5, 22.33, 81.0, 118.3, 158.25, 177.0, 214.5) are hash-identical to v1, because the fades start and end at exactly 0.
* Full render vs v1: the frames that changed are exactly frames 136–669, 2431–3546, 3631–4747 and 5312–6428 (+6431, a near-black fade-out frame). Those are the four hook ranges. Every other frame is bit-identical to v1.
* Determinism: `render --at` vs the full-render hash at frames 300, 600 (intro); 2700, 3300, 3520 (wind, incl. hold); 3700, 4300, 4740 (cell); 5400, 5800, 6200, 6420 (river, incl. hold) all match.
  Stills: `out/stills/det_footage_<frame>.png`.
* Durations: all three MP4s 216.533 s. The audio streams are MD5-identical to `out/prev_v1/` (backing 60a984ed…, guide 38356195…, full b36bf295…).
* `make test` passes. The contact sheet at every line start was re-rendered (`out/stills/contact_sheet.png`, `line_*.png`) and checked: all 18 lines are legible. Lines 10–12 show the cell outlines upper-right, and lines 17–18 show the river texture faintly under the text.
* Render time (12 workers, shared machine): `make layers` 33.2 min, `make composite` 5.7 min, encode ~1 min, `make preview` 2.1 min. The conform (4 parallel minterpolate jobs) took ~9.5 min.
* Disk: the layers pass dipped to ~4 GB free (ProRes chunks coexist with the old `.mov` until concat). 14 GB free afterwards.

**Known weaknesses**
* minterpolate shows mild warping on large grains during the fastest part of the wind gust (~88–98 s). At 30% it sits under the particles.
* The cell clip's near-static tail shows a faint keyframe "breath" every 1 s (GOP 30). At 20% under the film grain I couldn't see it.
* The river hold is a static texture for 23 s; only the film grain and the procedural river move over it, which is as intended.

**Still plates (not integrated, out of scope)**
* `pigment_texture_plates`: an image hook clipped to the mandala alpha would need one more engine feature, `clip_to: mandala`, i.e. multiplying alpha by that layer's alpha. Use soft-light/multiply at ~25%, with one plate per pigment family or a mosaic.
* `ground_grain_plate`: an image hook `insert_after: pigment_ground`, normal blend ~40%, with `mask.band` (`band_floor` ~0.5) to darken under the lyrics. It would need a slow procedural drift (`offset` animated over time) to avoid a frozen look.

## 8. Ground grain plate (2026-11-28)

The v2 deliverables (section 7) are now in `out/prev_v2/`, together with `frame_hashes_v2.txt`, `VERIFY_v2.md` and `contact_sheet_v2.png`. `out/prev_v1/` is unchanged.

**Plate choice: v1 (wooden board).** I rendered A/B stills of both at 40% (intro, verse 1, instrumental, verse 2, outro). v2's stone field is good, but its top-left corner holds a pigment heap and a gold arc with sparkle crosses. At 40% these read as a fixed composition element: a static "light trace" that competes with the mandala and the procedural light traces/river. Removing them would need a crop of about 1.5x on a 1672 px source. v1 is evenly warm black with sparse flecks. At 40% the board grain is barely legible, and the frame mean moves only from (10, 9, 8) to (14, 12, 10) on an empty intro frame.

**Layering:** hook `plate_ground_grain` in `timing/sections_params.yaml` (listed last, `insert_after: pigment_ground`). The stack is now
pigment_ground → plate → river clip → cell clip → intro clip → mandala → wind clip → particles → light → river → lyrics.
* normal blend at 0.40, no palette grade
* lyric band 0.62–0.97 at half strength (`band_floor 0.5`), so the bare ground shows through more under the text
* present from frame 0 with no hook fade. The global fade to black takes it out together with everything else (frames ≥ 6430 are hash-identical to v2, i.e. black).

**Drift:** Lanczos cover-fit once to 2228x1254 (largest zoom 1.16; the aspect crop is about 1 px). Then each frame is a cv2 Lanczos4 affine. Zoom goes 1.06 → 1.16 and the view centre goes (−0.02, 0) → (+0.02, −0.012), both linear from `section:intro` to `fade_black:ending`. That is about 0.4–0.8 px/s: a slow push-in with a lateral drift. It never reverses and never shows an edge (coverage is asserted at load, and tested).

**Engine changes**
* `Footage`: `filter` (ffmpeg scaler) and `drift` for still images (`engine/compose.py`)
* `--layers --base-only` / `make base`: rebuilds only the base cache. The module ProRes layers don't change for a hook below the lyrics. A full `make layers` would have needed ~10 GB of temporary headroom, which the disk didn't have.
* new `tests/test_footage_drift.py`: determinism and order independence, forward-only, coverage, and that a bad pan is rejected
* `tools/ground_stills.sh`
* README footage section updated

**Checks**
* Stills `out/stills/ground_*.png` (intro 0/3/12/22.4, all 18 line starts, instrumental 85/100/115, outro 177.5/200/205, fade 210.5–216.4): I looked at all of them. Lyrics and the INSTRUMENTAL label are fully legible. The plate reads as a fine warm grain/fleck texture, not as a board photo. It stays under the mandala and the clips.
* Contact sheet at every line start (`make stills`): all 18 lines are legible.
* Determinism: `render --at` (separate processes, before the full render) vs the full-render hashes match at frames 0, 90, 360, 751, 1621, 2550, 3000, 3450, 4494, 5727, 6000, 6375 and 6435.
* Full render vs v2: frames 0–6429 differ (the plate covers the whole song). Frames 6430 and 6432–6495 are identical (black after the fade).
* Durations: all three MP4s are 216.533 s. The audio streams are MD5-identical to v2/v1 (backing 60a984ed…, guide 38356195…, full b36bf295…).
* `make test` passes (4 tests).
* Render time (12 workers): `make base` 19.5 min, `make composite encode` 6.6 min, `make preview` 2.4 min. The base cache is 5.1 GB (it was 4.1 GB: the plate texture compresses worse losslessly). MP4s are ~1.256 GB each (the 40 Mb/s cap holds).
* Disk: 9.6 GB free at the start, 8.5 GB after the base pass, 4.7 GB at the end (prev_v2 holds 3.8 GB).
