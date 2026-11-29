# Working notes (provenance and decisions)

## Audio provenance (verified 2026-11-27)
- Final take = Suno clip `53a274a7-0a8f-4bdf-9440-114826948bdf` (liked; same batch/prompt as earlier take 5c778ac2).
  `../inputs/Second Law.mp3` is byte-identical (md5 d364501…) to its Suno mp3.
- `inputs/song.wav` = Suno wav download of 53a274a7, 216.52 s, 48 kHz.
- `../inputs/Second Law.wav` (216.400 s) is NOT the final take: waveform correlation with the final mp3 ≈ 0; its length matches the earlier take. Not used.
- `inputs/stems/instrumental.wav` = artist's Suno export of 53a274a7 with the vocal stem muted (clip cd30d476). Aligned with song within ~2.3 ms.
- `inputs/stems/vocals.wav` = Suno 12-stem split, Vocals take 1 (clip 75d42b21), sample-aligned with song.wav (lag 0). Used as guide vocal. (Take 2: d9f2efc7; backing vocals: 17969942 / 8f37ae8c.)
- Displayed lyrics: from the brief (inputs/lyrics.txt). Suno's lyrics also say "Never travels back"; the artist's lyrics.txt said "And never travels back" — check by ear.

## Timing
- timing/raw/suno_alignment_53a274a7.json: Suno alignment. Same bug as before on line 10: "dissolve" 142.765–142.859 (94 ms), "a" 142.859–144.936.
- 2026-11-27 timing pass: aligned_words.json = Suno + wav2vec2-CTC (MMS_FA) + stable-ts(large-v3, logged only), disagreements decided on vocal-stem features (timing/acoustics.py, raw/reconcile_log.json). corrections.yaml: line 11 (dissolve 142.03–144.49, away 144.49–147.99), don't/burn both choruses (confirmed), track/back tails.
- Measured 100 BPM (beat 0.600 s), key Bb minor (Suno agrees). Backing silent 191.03–~195.6; surge 195.6–205.4; fade_black_by 214.5. No "and" sung before "Never".
- Pipeline: ctc_align.py, align.py, analyze.py, build_timing.py, check_timing.py, audio_checks.py (-> review/audio_checks/).

## Work split (2026-11-27)
- timing/build_timing.py: lyrics.txt + aligned_words.json (or Suno fallback) + corrections.yaml + sections_params.yaml → lyrics_words.json, lyrics.lrc, sections.yaml.
- Countdowns only before section entries after ≥4 s silence (verse1, verse2, outro), 4 dots one beat apart ending on first word.
- Parallel tracks: timing (align.py, analysis.json, corrections.yaml, REPORT.md); engine (engine/, modules/, configs/, style/, Makefile, README); generated keyframes (shots.yaml, assets/generated/, review/) — stops at artist approval gate, no video generation.

## 2026-11-27 ~19:20
- Artist approved ALL keyframes (manifest updated). Next: generate video clips from approved keyframes (not started; no FAL/Cloudflare keys in env).
- Engine render agent was mid re-render (composite chunks); asked to fix lyric overlap at line starts 7, 8, 15 and reduce MP4 size (~1.26 GB each).
- User planning to restart machine once in-flight work finishes.

## 2026-11-27 ~19:50 — karaoke phase rendered
- 3 MP4s final in out/ (19:24), 216.53 s, 1080p30, H.264 ~46 Mb/s (40 Mb/s cap, -tune grain), AAC 320k. Lyric overlap at lines 7/8/15 fixed (outgoing line scrolls up and finishes before the first word). See out/VERIFY.md.
- Layers: layers/*.mov (ProRes 4444) + layers/_cache. Changing lyric_offset_ms → `make composite encode`.
- Open: video generation from 22 approved keyframes (needs FAL_KEY / Cloudflare creds or another route); artist ear-checks in review/audio_checks/; known weaknesses listed in VERIFY.md (busy outro, dusty airborne grains).

## 2026-11-27 ~21:40 — video clips, round 1 submitted
- Tools: tools/gen/ copied from chaosmonkey-video (newest fork of rewind-take-two's gen tools); outputs/logs under assets/generated/video/, relay prefix `secondlaw/`, cap $40 (spend.py), `. tools/gen/env.sh` for account/KV ids. Shot registry + prompts: tools/gen/shots.py.
- Model bytedance/seedance-2.0, image + last_frame_image, 10 s, 1080p, 24 fps, est $3.70/clip. No negative_prompt field -> NEGATIVE appended as "Avoid: ...".
- Start variant per shot (most consistent with the end frame):
  - intro_grains_fall: v1 -> end_r2. end_r2 is an image edit of v1 (same camera, arcs, heap, light line); only the grain moves.
  - instrumental_pigment_wind: v1 -> end. Same side-on L->R view and wind threads; v2 is frame-filling stripes, v3 is a low angle on the ground.
  - verse2_cell_division_light: v2 -> end. Already pinching (division under way), right-of-centre like the end cluster, and the same rich pigment ground; v1 is a lone cell with sparser ground, v4 is near-empty with a pareidolia caveat.
  - outro_braided_river: v3 -> end. Same diagonal upper-left -> lower-right braid, thick gold channels, saturated bars and gold-leaf patch top-right as the end frame.
- Round 1: 4 x 1080p submitted, est $14.80.

## 2026-11-27 ~22:05 — video round 1 reviewed (take_1, seedance-2.0 1080p, $14.80)
- intro_grains_fall take_1: PASS (lands on end frame, grain lands ~4 s, ripple, static).
- instrumental_pigment_wind take_1: FAIL — dissolve dense->sparse at ~4.5 s and second half drifts leftward (optical flow) = reverse motion.
- verse2_cell_division_light take_1: FAIL — hard cut at 4.0 s from the pinched cell to the end cluster.
- outro_braided_river take_1: FAIL — hard cut at 3.6 s, then drifts off the end frame.
- Round 2 (prompts revised in tools/gen/shots.py: "one continuous unbroken shot, no cuts/dissolves", locked camera, gradual over 10 s): for each failed shot take_2 = seedance-2.0 1080p ($3.70) and take_3 = minimax/h3 2K ($1.30). Running est total $29.80 of $40.
- Verdicts: assets/generated/video/verdicts.json; manifest "video" section + review/clips.html built by tools/gen/video_review.py.

## 2026-11-28 ~06:15 — video round 2 reviewed; all 4 shots have a usable clip (est spend $25.90 of $40)
- Selected (seedance-2.0, 1080p, 24 fps, 10 s, start keyframe -> end keyframe; files assets/generated/video/<shot>/take_N.mp4):
  - intro_grains_fall take_1 (v1 -> end_r2): PASS.
  - instrumental_pigment_wind take_2 (v1 -> end): PASS. Moves right all the way through (optical flow), no cuts. Caveat: the gust swells/looks closer at 2-5 s before it leaves.
  - verse2_cell_division_light take_2 (v2 -> end): PASS. Pinch -> budding -> cluster, no cut; growth is fast (3-6 s), then holds.
  - outro_braided_river take_2 (v3 -> end): PASS WITH CAVEAT. Continuous; new main channel drawn ~4-7 s; last frame matches the end keyframe's channel path but not all of the ground (MAD 14), so freeze on the clip's own last frame, not the keyframe.
- minimax/h3 2K alternatives (take_3 for wind/cell/river) all failed at once with "7003: User Input Error" (not billed; not investigated further).
- Checks: tools/gen/clipcheck.py (keyframe match, cut detection, horizontal flow). Review page: review/clips.html. Not integrated into the engine.
- Caution: assets/generated/build_review.py rewrites manifest.json and would drop the "video" section; re-run tools/gen/video_review.py after it.

## 2026-11-28 — generated footage integration, step 1: engine + conform (in progress)
- Engine (minimal, deterministic): footage hooks gain `scale`, `offset: [dx, dy]` and `mask: {band, band_feather, band_floor, radial{center, r, floor, invert}}` (engine/compose.py Footage; mask built once per hook); new time ref `fade_black:<section>` (engine/config.py); `--layers` no longer exports footage hooks as ProRes unless `export_layer: true` (they're in the base cache; saves disk). `make test` passes.
- Hooks for the 4 selected clips in timing/sections_params.yaml (`conform:` block = source + stretch). tools/conform_footage.py resolves in/out with the engine resolver and writes assets/generated/video/_conformed/<shot>.mp4 (minterpolate mci 24->30 fps slow-mo, tpad clone hold of the clip's own last frame, exact frame count; commands in _conformed/conform_commands.sh).
  - intro x2.0, 4.5 -> 22.33 (countdown:1-0.3); clip grain lands at 10.5 s with the procedural grain.
  - wind x3.5, 81.03 -> 118.22 (countdown:9-0.4), 2.2 s hold of near-empty last frame.
  - cell x3.7, 121.02 -> 158.25 (verse2), growth now ~2-22 s in.
  - river x1.38, 177.06 -> 214.5 (fade_black:ending); motion done by 190.86 (< line 18 at 190.906), then holds its own last frame 23.6 s.
- Retime method chosen by looking at frames of the wind clip at x3.5: minterpolate (mci/aobmc) stays crisp with mild warping; frame blending (framerate) double-exposes every grain.

## 2026-11-28 ~09:30 — footage step 2: config checked on stills, full render started
- Conform revised: all-intra x264 added grain shimmer (consecutive-frame diff x4) -> back to GOP 30 CRF 12; holds now done by the engine (`hold_last: true` re-uses the clip's own last decoded frame -> bit-identical hold, no keyframe tick). Cell clip only advances every other source frame (12 fps cadence) -> `decimate: 2` before minterpolate (removed the slow-mo judder).
- Looked at out/stills/footage_*.png (tools/footage_stills.sh): lyrics clear at all verse 2 / outro line starts; first/last frames of each hook hash-identical to the v1 render (fades start/end at exactly 0, no pop). Tweaks: intro grade_amount 0.25 (grain read grey); wind mask extended to the frame bottom (clip's gravel floor read as a table-top horizon).
- Previous deliverables moved to out/prev_v1/ (+ frame_hashes_v1.txt, VERIFY_v1.md). 19 GB free before render.

## 2026-11-28 ~10:15 — footage step 3: rendered + verified
- `make layers composite encode` done (layers 33.2 min, composite 5.7 min, encode ~1 min; preview 2.1 min). 3 MP4s 216.533 s, audio MD5-identical to v1; only frames inside the 4 hook ranges differ from v1; `--at` vs full-render hashes match at 12 frames in the clip ranges (incl. holds); `make test` passes; contact sheet re-checked. Details: out/VERIFY.md section 7.
- Disk dipped to ~4 GB free during the layers pass (chunks + old .mov coexist); 14 GB free after.
- Still plates (pigment_texture_plates, ground_grain_plate) not integrated; how-to noted in VERIFY.md section 7.

## 2026-11-28 ~12:50 — ground_grain_plate integration (step 1: engine + choice, stills checked)
- Plate: v1 (wooden board). v2's stone field is nice, but its top-left corner has a pigment heap + gold arc with sparkle crosses that read as a static composition element/light trace competing with the mandala and the procedural light traces; it can't be cropped out without ~1.5x zoom. v1 is uniform warm black with sparse flecks; at 40% the board grain is barely legible (A/B stills in the session scratchpad; out/stills/ground_*.png are the chosen config).
- Engine: Footage still images gain `filter` (ffmpeg scaler, lanczos) and `drift` {from, to, scale[2], pan[2]}: fitted once at max zoom, per-frame cv2 Lanczos4 affine, linear in song time (forward-only), coverage asserted at load. `--layers --base-only` / `make base` rebuilds only the base cache (module ProRes layers are unchanged by a below-lyrics hook; full `make layers` would need ~10+ GB headroom we don't have: 9.7 GB free).
- Hook `plate_ground_grain` (last in sections_params footage, insert_after pigment_ground -> directly on the ground, under all clips): normal 0.40, grade off, band [0.62,0.97] floor 0.5, drift scale 1.06->1.16, pan (-0.02,0)->(0.02,-0.012) over section:intro..fade_black:ending; global fade takes it to black. tests/test_footage_drift.py added; make test passes.
- v2 deliverables moved to out/prev_v2/ (+ frame_hashes_v2.txt, VERIFY_v2.md, contact_sheet_v2.png).
- ~13:15 `make base` done: 1167.5 s (19.5 min, 12 workers). Base cache 5.1 GB (was 4.1: the plate texture compresses worse losslessly). 8.5 GB free after. ProRes layers/*.mov untouched (still the 09:58-10:00 v2 files; unchanged by a below-lyrics hook). `make composite encode` started.
- ~13:10 plate render done + verified: `make composite encode` 6.6 min, preview 2.4 min. 3 MP4s 216.533 s, audio MD5 = v2; --at vs full hashes match at 13 frames; frames >= 6430 (black) identical to v2; contact sheet + ground_* stills checked; make test passes (4). Disk 4.7 GB free (prev_v2 = 3.8 GB). Details: out/VERIFY.md section 8.

## 2026-11-28 — handoff + cleanup
- HANDOFF.md written (start here). ../README.md points to it.
- Deleted exact duplicates/old: out/prev_v1/*.mp4 (v1 renders, 3.6 GB; VERIFY_v1.md + hashes kept), assets/generated/video/_relay/*.mp4 (byte-identical to take_N.mp4). out/stills/ground_lineNN_*.png hardlinked to identical line_NN.png. Kept out/prev_v2 as rollback; ../inputs untouched.
