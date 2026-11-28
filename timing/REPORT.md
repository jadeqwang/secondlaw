# Timing report: Second Law, final take 53a274a7

All times are on the song clock (s), before `lyric_offset_ms`. Line numbers use the 18-line display numbering. The brief's "line 10" is line 11 here.

## Method
1. **Three aligners, each run per line** on `inputs/stems/vocals.wav`. Each line gets its own window: Suno line times ±1.2 s, clipped halfway to the neighbouring lines. The known text is always forced; nothing is transcribed.
   - Suno alignment (`raw/suno_alignment_53a274a7.json`).
   - wav2vec2 CTC forced alignment (torchaudio `MMS_FA`): `ctc_align.py` → `raw/ctc_align.json`.
   - stable-ts `model.align()` with Whisper large-v3: `align.py --stage whisper` → `raw/whisper_align.json`. On this sung material it drifts 0.3–1.8 s early, so it is logged only and never decides anything.
2. **Vocal-stem features** at 10 ms (`features.py`): RMS, spectral-flux onset strength, pyin f0 and voicing, zero-crossing rate and spectral centroid. Together these separate silence, stop bursts, fricatives (zcr > 0.5, centroid > 6 kHz), breath (zcr ≈ 0.35, centroid ≈ 4.5 kHz), nasals (low centroid) and vowels.
3. **Reconciling the aligners** (`acoustics.py`, called by `align.py --stage reconcile`):
   - If Suno and CTC agree within 80 ms, the start is their mean.
   - If they disagree (25 words), every case was checked against the segment view. CTC was right in most of them; Suno tends to land on the vowel after the consonant. So CTC is the default, and the cases where the evidence pointed elsewhere are listed in `MANUAL_STARTS`, each with its evidence.
   - Word ends inside a line are the next word's start, unless there is silence of 120 ms or more. Line-final ends are the end of the sung tail: within 10 dB of the word's peak, breath and reverb rejected, 0.2 s allowed for an unvoiced final consonant.
   - Output: `aligned_words.json` and `raw/reconcile_log.json`.
4. **Overrides:** `corrections.yaml` holds line 11, "don't/burn" in both choruses, and the "track"/"back" tails. `build_timing.py` re-clamps the neighbouring word when a correction moves a boundary; the schema is unchanged.
5. **Checks:** `check_timing.py` confirms monotone times and no zero-length words (0 errors). `audio_checks.py` writes the listening files.

Rebuild: `python timing/ctc_align.py && python timing/align.py && python timing/analyze.py && python timing/build_timing.py && python timing/check_timing.py && python timing/audio_checks.py`

## Line 11: "Though the years dissolve away" (high confidence for dissolve/away; medium for "Though")
| word | Suno | new | evidence |
|---|---|---|---|
| Though | 140.486–140.884 | 140.34–140.87 | "th" frication from 140.34 after silence (centroid 7–7.6 kHz, zcr .75, same as this singer's "the" at 140.84); vowel on Bb3 140.57–140.83 |
| the | 140.884–141.380 | 140.87–141.40 | unchanged |
| years | 141.380–142.765 | 141.40–142.03 | vowel on C#4 141.47–141.83; final "s" 141.86–142.00; RMS dip 142.01 |
| dissolve | 142.765–142.859 (94 ms) | 142.03–144.49 | "d" 142.03; "di" Ab4→Bb4 142.13–142.65; "ss" 142.67–142.97; "solve" held on F4 143.00–144.19; "l" to Eb4; devoiced "v" 144.40–144.49 |
| away | 142.859–145.542 | 144.49–147.99 | "a" on Eb4 144.51–145.00; "way" on F4 from 145.03; melisma F4→Eb4→C4 to about 147.95 |

CTC independently gave dissolve 142.05–144.60 and "way" at 145.02. The open question for the ear: does "away" start at 144.49 or at 145.03?

## "don't" (high confidence)
The line is almost whispered, so the bursts and silences are clean.
- Chorus 1: closure 79.29–79.31; "d" 79.33; vowel to 79.76; silence 79.77–79.93; "b" 79.94; "urn" to 80.63.
- Chorus 2: "d" 175.31; vowel to 175.72; silence 175.75–175.91; "b" 175.93; "urn" to 176.56.

Suno was right to within 35 ms. Only its "burn" ends were early (80.25 and 176.24), and those are corrected.

## Other start changes vs Suno (> 80 ms)
| line | word | Suno → new | evidence |
|---|---|---|---|
| 2 | Remembers | 34.918 → 34.680 | silence until the "R" burst at 34.66 |
| 2 | single | 37.211 → 37.090 | "s" starts 37.08 |
| 4 | Nothing | 54.149 → 54.030 | voicing onset, after breath at 53.63–53.83 |
| 4 | quite | 56.502 → 56.313 | "k" burst 56.33 |
| 4 | erase | 58.593 → 58.175 | "quite" held to its "t" at 58.07; vowel from 58.13 |
| 7 | the | 71.901 → 71.807 | "th" 71.84 (Suno was on the vowel) |
| 7 | colors | 72.163 → 72.028 | "k" 72.04 |
| 7 | come | 73.070 → 72.989 | "k" 72.99 |
| 9 | woman's | 121.319 → 121.203 | CTC; weak evidence |
| 9 | in | 123.102 → 123.245 | vowel after the "st" of "ghost" |
| 9 | every | 123.761 → 123.866 | CTC; ambiguous legato glide, ±0.1 s |
| 9 | cell | 125.681 → 125.550 | "s" starts 125.55 |
| 10 | echoes | 132.366 → 131.930 | vowel at 131.93; Suno sat on the internal "ch" |
| 10 | of | 133.319 → 133.400 | voicing after the "z" of "echoes" |
| 12 | remains | 152.435 → 152.247 | "r" 152.13–152.25 |
| 12 | same | 154.453 → 154.360 | "s" 154.36 |
| 14 | turn | 165.336 → 165.238 | "t" around 165.17–165.20 |
| 15 | colors | 168.149 → 168.004 | "k" 168.01 |
| 15 | come | 169.067 → 168.987 | "k" 168.93–169.03 |
| 17 | The | 183.449 → 183.350 | burst 183.35; 183.08–183.28 is breath, then silence |

Suno was kept against CTC for line 3 "in", "a" and "of", and for "undone" in both choruses. There the nasal "m" runs 73.42–73.66 and 169.40–169.63, and the vowel opens at Suno's times.

Line-final ends now follow the held notes: light →52.18, undone →77.42 and →172.51, away →147.99, name →136.96, turn →71.23 and →167.22, track →186.92, back →194.95.

## Line-start check (largest 30 ms RMS rise near the start)
Within 45 ms on 15 of 18 lines. Exceptions:
- Line 2 (−61 ms): the start is on the first burst.
- Line 3 "Written" (+161 ms): noise from 44.31 runs into the word. Judged breath; check by ear, and use 44.33 if it is part of "Wr-".
- Lines 7 and 15 "Let": legato out of "turn", ±0.1 s.
- Line 8: legato out of the "undone" hum.

## Tempo / key / grid (analysis.json)
- 100 BPM, beat 0.600 s, 4/4: grid fit 0.5998 s, librosa 99.4, Suno 100. This differs from the brief's 99; dots are 0.600 s apart.
- Key Bb minor: Suno agrees. librosa's key profile is a near-tie (Bb major .587 vs Bb minor .578). The vocal pitch classes decide it: Db 2197 vs D 28, Gb 96 vs G 0.
- Beat grid: `beats_s` (librosa). Duration 216.52 s.

## Energy
- (a) The backing cuts to digital silence at 191.03 (right after "Never" at 190.95). It is out until about 195.2 and back at full level by the 195.75 downbeat. Hold the visuals still from about 190.95 to 195.6.
- (b) The surge runs at chorus level from 195.6 to 205.4, then steps down to −18 to −24 dBFS, with a last hit at about 210.0.
- Fade: −30 dBFS at 212.6, −40 at 214.0, −45 at 214.5, −50 at 215.1; silent from about 215.5.
- `fade_black_by` 214.5, with the light fade from about 210.5 (set in `sections_params.yaml`).

## Sections
| section | start | end | line starts | countdown dots |
|---|---|---|---|---|
| intro | 0 | 25.03 | – | 22.63, 23.23, 23.83, 24.43 |
| verse1 | 25.03 | 62.29 | 25.03, 34.68, 44.47, 54.03 | |
| chorus1 | 62.29 | 80.63 | 62.29, 67.04, 71.53, 78.13 | |
| instrumental | 80.63 | 121.02 | – | 118.62, 119.22, 119.82, 120.42 |
| verse2 | 121.02 | 158.25 | 121.02, 130.62, 140.34, 149.81 | |
| chorus2 | 158.25 | 176.56 | 158.25, 163.03, 167.53, 174.12 | |
| gap | 176.56 | 183.35 | – | 180.95, 181.55, 182.15, 182.75 |
| outro | 183.35 | 194.95 | 183.35, 190.91 | |
| ending | 194.95 | 216.52 | – | fade_black_by 214.5 |

## "And never travels back"
No "and" is sung. After "track" (to 186.92) there is breath to 187.46, then a held wordless C5/Db5 note from 187.50 to 190.88, a 40 ms gap, and "N" of "Never" at 190.95.
- Whisper returns no text for 186.8–190.92, and "Never travels back" for the whole phrase.
- Forced "and" through CTC scores about 0.01–0.02.

Confidence medium-high. If the artist hears "and", its only possible place is the held note at 187.50–190.88. Display text unchanged.

## Wordless vocals in the vocal stem (not lyrics)
- 22.1–24.1: hum during the Verse 1 countdown.
- 81.6–86.2 and 91.2–98.2: "ooh".
- 111.1–115.7: "ah".
- 177.8–180.9: "hmm".
- 187.5–190.9: the held note before "Never".

## Listen and confirm (review/audio_checks/)
- `line11_vocal_clicks_new.wav` against `line11_vocal_clicks_suno.wav`, plus `line11_w0…w4_*.wav`.
- `line08_dont_ch1_*` and `line16_dont_ch2_*`.
- `outro_and_check_vocal.wav` / `_mix.wav`.
- `full_song_word_clicks.mp3` and `full_vocal_word_clicks.mp3`: a click at every word start, higher click at line starts.
- Also check "Written" (44.47 vs 44.33), "Though" (140.34) and line 9 "every" (123.87).
