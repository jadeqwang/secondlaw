# Handoff — Second Law karaoke video (2026-11-28)

Start here. Detailed history and provenance: `NOTES.md` (dated log). How the engine works: `README.md`.
Verification of every render: `out/VERIFY.md` (sections 1–8).

Repo: https://github.com/jadeqwang/secondlaw (**public**). Media (`out/`, `layers/`, `inputs/`, `*.mp4/mov/wav/mp3`)
and `assets/generated/video/_relay/` (holds Cloudflare account/KV ids) are gitignored; never commit them.

## Status: karaoke v3 is done

`out/second_law_karaoke_{backing,guide,full}.mp4`: 1920×1080, 30 fps, 216.53 s, H.264 ~46 Mb/s, AAC 320k.
v3 = procedural engine (mandalas, particles, light traces, river, lyrics) plus:
- **4 generated clips** (seedance-2.0, 1080p, start→end keyframe; artist approved), slowed forward-only, screen
  blend under the procedural layers, kept out of the lyric band. See VERIFY.md §7.
  intro_grains_fall 4.5–22.3 s · instrumental_pigment_wind 81–118 s · verse2_cell_division_light 121–158 s ·
  outro_braided_river 177–214.5 s.
- **Ground grain plate** (wooden-board v1) under the whole song at 40%, slow forward-only drift. VERIFY.md §8.

Rollback: `out/prev_v2/` (v2 = clips without the plate; MP4s + hashes + VERIFY). v1 MP4s were deleted;
its VERIFY and frame hashes remain in `out/prev_v1/`.

## Open items (in priority order)

1. **Artist watch-through of v3 in motion** (`out/preview.mp4` or the full MP4). The plate drift was tuned on
   stills only. Known subtle spots: interpolation warping on big grains in the wind gust (~88–98 s); possible
   faint once-a-second "breath" at the end of the cell clip; river clip is a still for its last 23 s (intended).
2. **Artist ear-checks** in `review/audio_checks/`: line 8 "don't burn" (chorus 1), line 11 "dissolve / away",
   and "Never travels back" vs "And never travels back" (aligner hears no "and"; displayed lyric omits it).
3. **Pigment texture plates** (`pigment_texture_plates`, 4 approved PNGs): need one engine feature, clipping a
   hook to the mandala layer's alpha (e.g. `clip_to: mandala`), then ~25% soft-light. Not started.
4. Full music video (`configs/full_video.yaml`) — later phase; clips are marked `reused_by_full_video`.

## How to change and re-render

- Python: `../.venv/bin/python` (Makefile default). Workers: 12 (shared machine, RAM-bound).
- Lyrics timing nudge: `lyric_offset_ms` → `make composite encode` (~7 min).
- Change a hook *below* the lyrics (clips, plates) → `make base composite encode` (~27 min).
  Change a procedural layer → `make layers composite encode` (~40 min; needs ~10 GB temp disk).
- Footage hooks live in `timing/sections_params.yaml` (`footage:`), options documented in README
  (blend, opacity, mask, scale/offset, hold_last, drift, filter, `conform:`). Re-run `python timing/build_timing.py`
  after editing (Makefile `timing` target does it). Hook order matters: the ground plate must stay last.
- Conformed clips: `tools/conform_footage.py` → `assets/generated/video/_conformed/` (commands in
  `conform_commands.sh`). Stills for checking: `tools/footage_stills.sh`, `tools/ground_stills.sh`, `make stills`.
- `make test` must pass.

## Generation (only if new clips are needed)

- Tools: `tools/gen/` (copied from the chaosmonkey-video stack). `source tools/gen/env.sh`, then `vgen.py`.
  Cloudflare unified catalog via the Wrangler OAuth login (`~/.config/.wrangler/`); FAL key in `~/.config/fal/env`.
- Spend so far $25.90 (cap was $40), log `assets/generated/video/spend.jsonl`. minimax/h3 first/last-frame
  calls returned 7003 errors (not investigated); seedance-2.0 works.
- Caution: `assets/generated/build_review.py` rewrites `manifest.json` and drops its `video` section —
  re-run `tools/gen/video_review.py` afterwards.

## Files outside this folder

`../inputs/` is the artist's original delivery (brief, lyrics, mp3/wav). `../inputs/Second Law.wav` is an
**earlier take**, not the final one — don't use it. The working copies are in `inputs/` (song.wav = Suno clip
53a274a7, stems in `inputs/stems/`).
