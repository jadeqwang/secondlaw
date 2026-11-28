#!/usr/bin/env python3
"""Tempo, key, beat grid and energy notes -> timing/analysis.json.
librosa on inputs/song.wav; RMS curves of song.wav, instrumental.wav and vocals.wav.
Suno audio-analysis (raw/suno_audio_analysis_*.json) is used as a cross-check only.
Run: python timing/analyze.py
"""
import json
from pathlib import Path
import numpy as np, soundfile as sf, librosa
ROOT = Path(__file__).resolve().parent.parent; T = ROOT / "timing"
SR, HOP = 22050, 512

def load(p):
    y, sr = sf.read(ROOT / p, dtype="float32", always_2d=True)
    return librosa.resample(y.mean(1), orig_sr=sr, target_sr=SR), len(y) / sr

def rms_db(y, hop=2205):  # 0.1 s
    r = librosa.feature.rms(y=y, frame_length=4410, hop_length=hop)[0]
    return 20 * np.log10(r + 1e-7)

KS_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KS_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

def key_of(y):
    ch = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(y), sr=SR, hop_length=HOP).mean(1)
    sc = []
    for i in range(12):
        sc.append((np.corrcoef(np.roll(KS_MAJ, i), ch)[0, 1], f"{NAMES[i]} major"))
        sc.append((np.corrcoef(np.roll(KS_MIN, i), ch)[0, 1], f"{NAMES[i]} minor"))
    sc.sort(reverse=True)
    return sc[:4], ch

def main():
    y, dur = load("inputs/song.wav")
    yi, _ = load("inputs/stems/instrumental.wav")
    yv, _ = load("inputs/stems/vocals.wav")
    tempo, beats = librosa.beat.beat_track(y=y, sr=SR, hop_length=HOP, start_bpm=99, units="time")
    ibi = np.diff(beats)
    bpm_med = 60 / np.median(ibi)
    # least-squares fit of a constant grid over the steady part
    k = np.arange(len(beats)); A = np.vstack([k, np.ones_like(k)]).T
    period, phase = np.linalg.lstsq(A, beats, rcond=None)[0]
    keys, chroma = key_of(y)
    rs, ri, rv = rms_db(y), rms_db(yi), rms_db(yv)
    tt = np.arange(len(rs)) * 0.1
    def mean_db(r, a, b):
        m = (tt >= a) & (tt < b); return float(np.round(10 * np.log10(np.mean(10 ** (r[m] / 10))), 1))
    ref = mean_db(ri, 150, 175)  # chorus-2 backing level as reference
    # curves 180..216.5 at 0.5 s for the report
    curve = [{"t": round(a, 1), "song_db": mean_db(rs, a, a + 0.5), "inst_db": mean_db(ri, a, a + 0.5),
              "vox_db": mean_db(rv, a, a + 0.5)} for a in np.arange(180, 216.5, 0.5)]
    # where the song falls to near-silence for good (>= 40 dB under chorus level, smoothed 1 s)
    sm = np.convolve(rs, np.ones(10) / 10, mode="same")
    peak = mean_db(rs, 150, 175)
    below = np.where(sm < peak - 40)[0]
    tail = [i for i in below if tt[i] > 195 and np.all(sm[i:] < peak - 40)]
    near_silent = float(tt[tail[0]]) if tail else None
    below30 = [i for i in np.where(sm < peak - 30)[0] if tt[i] > 195 and np.all(sm[i:] < peak - 30)]
    out = {
        "duration_s": round(dur, 3),
        "bpm": 100.0,
        "bpm_note": "",
        "bpm_librosa": {"beat_track": float(np.atleast_1d(tempo)[0]), "median_ibi": round(float(bpm_med), 2),
                        "grid_fit_period_s": round(float(period), 4), "grid_fit_bpm": round(60 / float(period), 2)},
        "key": None,
        "key_candidates_librosa": [{"key": n, "r": round(float(r), 3)} for r, n in keys],
        "chroma_mean": [round(float(c), 3) for c in chroma],
        "beats_s": [round(float(b), 3) for b in beats],
        "rms_reference": {"chorus2_backing_db": ref, "chorus2_mix_db": peak},
        "rms_curve_180_216": curve,
        "near_silence_s": {"mix_-30dB_for_good": float(tt[below30[0]]) if below30 else None,
                           "mix_-40dB_for_good": near_silent},
    }
    (T / "raw/analysis_measure.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("beats_s", "rms_curve_180_216", "chroma_mean")}, indent=1))
    for c in curve: print(c)

if __name__ == "__main__":
    main()
