# Render engine verification (2026-11-27)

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
