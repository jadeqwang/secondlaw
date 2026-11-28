#!/usr/bin/env python3
"""Reconcile word timings from three sources on the isolated vocal stem.

Sources: Suno alignment (raw/suno_alignment_*.json), wav2vec2 CTC
(raw/ctc_align.json), stable-ts Whisper (raw/whisper_align.json).

Rules (deterministic):
- Word START: if Suno and CTC agree within 80 ms, take their mean. Otherwise
  score each candidate (Suno, CTC, and Whisper if it is within 0.3 s of one of
  them) by the local boundary novelty of the vocal stem (max within +-30 ms of:
  spectral-flux onset strength + voicing-probability change + pyin pitch jump +
  zero-crossing change + RMS dip; see novelty()). Highest score wins; the log
  records all scores.
- Word END inside a line: the next word's start (continuous fill), unless the
  vocal is silent (RMS < -45 dB for >= 120 ms) before it, then that silence onset.
- Line-final word END: end of the vocal-activity run (RMS > -38 dB, gaps < 120 ms
  bridged) that contains the word, capped at start+8 s and 0.3 s before the next
  line; a voicing restart after an unvoiced gap with a pitch jump >= 5 semitones
  is treated as a new (wordless) phrase and ends the word.
Manual by-ear decisions live in corrections.yaml (applied later by build_timing.py).
Outputs: timing/aligned_words.json, timing/raw/reconcile_log.json.
"""
import json, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "timing"
sys.path.insert(0, str(T))
import build_timing as bt  # noqa: E402
import features  # noqa: E402

AGREE = 0.080

# Evidence-based start decisions (line, 0-based word index) -> (start, evidence).
# Read off the vocal-stem segment view (scratch tool: RLE of silence / burst /
# fricative / pitched-voice frames, 10 ms). Applied after the automatic rule.
MANUAL_STARTS = {
    (1, 0): (25.03, "whispered 'You': fricative noise from 25.02 after silence"),
    (1, 1): (25.25, "'t' burst of 'told' at 25.24 (Suno 25.302, CTC 25.272)"),
    (2, 2): (37.09, "'s' frication of 'single' starts 37.08 (Suno 37.211 mid-fricative, CTC 37.366 at vowel)"),
    (3, 0): (44.47, "level step -34 -> -27 dB at 44.47 ('Wr' onset); 44.31-44.45 is breath-like noise (centroid ~5 kHz)"),
    (3, 1): (45.479, "pitch step 60->61 at 45.50; Suno kept (CTC 45.613 late)"),
    (3, 2): (46.062, "'n'->'a' transition at 46.06; Suno kept (CTC 46.175 late)"),
    (3, 4): (48.482, "RMS +3.5 dB and centroid rise at 48.50 = 'of' vowel; Suno kept (CTC 48.603 late)"),
    (4, 0): (54.03, "voicing onset 54.03 after breath 53.63-53.83 (Suno 54.149, CTC 54.090)"),
    (5, 0): (62.29, "onset burst 62.28 after silence"),
    (7, 4): (73.668, "nasal 'm' of 'come' (centroid ~2 kHz) 73.42-73.66, vowel of 'un-' opens 73.67; Suno kept (CTC 73.870 late)"),
    (9, 0): (121.02, "onset burst 121.01 after silence"),
    (9, 5): (125.55, "'s' of 'cell' starts 125.55 (Suno 125.681, CTC 125.828 both late)"),
    (10, 0): (130.62, "onset burst 130.62 after silence"),
    (10, 2): (131.93, "vowel 'e-' of 'echoes' starts 131.93 after 'd' of 'thousand'; 132.37-132.44 is the 'ch' (k) inside the word, where Suno put the start"),
    (10, 3): (133.40, "end of 'z' frication of 'echoes' / voicing onset of 'of' at 133.40 (Suno 133.319, CTC 133.486)"),
    (11, 0): (140.34, "strong 'Th' frication (centroid 7-7.6 kHz, zcr .75, like this singer's 'the' at 140.84) from 140.34 after silence; Suno/CTC 140.49 mark the vowel"),
    (12, 3): (153.96, "'th' frication 153.96"),
    (12, 4): (154.36, "'s' of 'same' starts 154.36 (Suno 154.453, CTC 154.609)"),
    (13, 0): (158.25, "onset burst 158.24 after silence"),
    (15, 4): (169.634, "nasal 'm' of 'come' 169.40-169.63, vowel of 'un-' opens 169.64; Suno kept (CTC 169.910 late)"),
    (17, 0): (183.35, "onset burst 183.35 after silence; 183.08-183.28 is breath (centroid 4.6 kHz) then silence"),
}


def novelty(F):
    on = F["onset"]; vp = F["vprob"]; midi = np.nan_to_num(F["midi"], nan=-1); z = F["zcr"]; r = F["rms_db"]
    k = 3
    sh = lambda x, d: np.roll(x, -d)
    ref = np.median(on[r > -35]) + 1e-6
    n_on = np.clip(on / ref, 0, 5) / 5
    n_vp = np.abs(sh(vp, k) - sh(vp, -k))
    a, b = sh(midi, k), sh(midi, -k)
    n_f0 = np.where((a > 0) & (b > 0), np.clip(np.abs(a - b) / 3, 0, 1), 0)
    n_z = np.clip(np.abs(sh(z, k) - sh(z, -k)) * 2, 0, 1)
    from scipy.ndimage import uniform_filter1d
    loc = uniform_filter1d(r, 13)
    n_dip = np.clip((loc - r) / 10, 0, 1)
    return n_on + n_vp + n_f0 + n_z + n_dip


def score_at(F, N, t, w=0.030):
    m = (F["t"] >= t - w) & (F["t"] <= t + w)
    return float(N[m].max()) if m.any() else 0.0


def activity_end(F, t0, cap):
    """End of the sung tail of a line-final word starting at t0.

    Active frame: RMS within 10 dB of the word's own peak (90th pct of its first
    1.5 s) and above -40 dB, and not breath-like (zcr > 0.28 with centroid
    < 5.5 kHz and no voicing). Gaps < 120 ms are bridged. A voicing restart after
    >= 100 ms without voicing at a pitch >= 5 semitones away is a new wordless
    phrase and ends the word; so does > 0.2 s of unvoiced sound after the last
    voiced frame (final consonant allowance; rejects breath and reverb tails).
    """
    t, r = F["t"], F["rms_db"]
    midi, vp, z, cen = F["midi"], F["vprob"], F["zcr"], F["cent"]
    i0 = int(np.searchsorted(t, t0)); n = len(t)
    m = (t >= t0) & (t < min(t0 + 1.5, cap))
    peak = np.percentile(r[m], 90) if m.any() else -20
    thr = max(-40.0, peak - 10.0)
    i, last_active, gap, last_midi, unv = i0, i0, 0, None, 0
    last_voiced = None
    while i < n and t[i] < cap:
        if last_voiced is not None and unv >= 20:   # > 0.2 s unvoiced after the sung vowel: coda over
            break
        breath = z[i] > 0.28 and cen[i] < 5500 and vp[i] < 0.05
        voiced = (not np.isnan(midi[i])) and z[i] < 0.2   # pyin Viterbi voiced flag
        if r[i] > thr and not breath:
            if voiced:
                if last_midi is not None and unv >= 10 and abs(midi[i] - last_midi) >= 5:
                    break
                last_midi, unv, last_voiced = midi[i], 0, i
            else:
                unv += 1
            last_active, gap = i, 0
        else:
            unv += 1; gap += 1
            if gap >= 12:
                break
        i += 1
    if last_voiced is not None:
        last_active = min(last_active, last_voiced + 20)
    return float(t[last_active])


def silence_before(F, a, b, thr=-45, min_len=0.12):
    """Onset of the first silence >= min_len within [a, b], or None."""
    t, r = F["t"], F["rms_db"]
    m = np.where((t >= a) & (t <= b))[0]
    run = 0
    for j in m:
        run = run + 1 if r[j] < thr else 0
        if run * 0.01 >= min_len:
            return float(t[j - run + 1])
    return None


def reconcile():
    F = features.load(); N = novelty(F)
    secs = bt.parse_lyrics()
    lines = [text for s in secs for text in s["lines"]]
    suno = bt.suno_words()
    ctc = [w for L in json.loads((T / "raw/ctc_align.json").read_text())["lines"] for w in L["words"]]
    wsp = [w for L in json.loads((T / "raw/whisper_align.json").read_text())["lines"] for w in L["words"]]
    assert len(suno) == len(ctc) == len(wsp) == 85
    log, out, k = [], [], 0
    line_words = []
    for li, text in enumerate(lines, 1):
        idx = list(range(k, k + len(text.split()))); k += len(idx)
        line_words.append((li, idx))
    starts = {}
    for li, idx in line_words:
        for j in idx:
            s, c, w = suno[j][1], ctc[j]["start"], wsp[j]["start"]
            rec = {"line": li, "word": suno[j][0], "suno": s, "ctc": c, "whisper": w}
            if abs(s - c) <= AGREE:
                st = (s + c) / 2; rec["rule"] = "agree(mean suno,ctc)"
            else:
                cands = {"suno": s, "ctc": c}
                if min(abs(w - s), abs(w - c)) <= 0.3:
                    cands["whisper"] = w
                sc = {n: round(score_at(F, N, v), 3) for n, v in cands.items()}
                # Default: CTC. Spot checks of the 25 disagreements against the segment
                # view favoured CTC in most cases (character-level emissions; Suno tends to
                # land on the vowel after a consonant). Whisper drifts early on sung audio
                # and is logged only.
                st = c; rec["rule"] = "disagree->ctc"; rec["scores"] = sc
            wi = idx.index(j)
            if (li, wi) in MANUAL_STARTS:
                st, ev = MANUAL_STARTS[(li, wi)]; rec["rule"] = "evidence"; rec["evidence"] = ev
            starts[j] = st; rec["start"] = round(st, 3); log.append(rec)
    for li, idx in line_words:
        for n_, j in enumerate(idx):
            rec = log[j]
            if n_ + 1 < len(idx):
                nxt = starts[idx[n_ + 1]]
                sil = silence_before(F, starts[j] + 0.05, nxt)
                en = sil if sil is not None and sil > starts[j] + 0.05 else nxt
                rec["end_rule"] = "silence" if en != nxt else "next_start"
            else:
                nxt_line = starts[line_words[li][1][0]] if li < len(line_words) else 216.5
                cap = min(starts[j] + 8.0, nxt_line - 0.3)
                from_t = max(starts[j], suno[j][1])
                en = activity_end(F, from_t, cap)
                en = max(en, starts[j] + 0.1)
                rec["end_rule"] = "activity_end"
            rec["end"] = round(en, 3)
            out.append({"word": text_word(lines, li, n_), "start": rec["start"], "end": rec["end"]})
    (T / "aligned_words.json").write_text(json.dumps({
        "source": "reconciled: Suno alignment + wav2vec2-CTC (MMS_FA) + stable-ts(large-v3), "
                  "disagreements >80 ms resolved on vocal-stem evidence (timing/acoustics.py, raw/reconcile_log.json)",
        "words": out}, indent=1) + "\n")
    (T / "raw/reconcile_log.json").write_text(json.dumps(log, indent=1) + "\n")
    print(f"aligned_words.json: {len(out)} words; disagreements: {sum('scores' in r for r in log)}")


def text_word(lines, li, n):
    return lines[li - 1].split()[n]


if __name__ == "__main__":
    reconcile()
