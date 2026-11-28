#!/usr/bin/env python3
"""Acoustic features of the isolated vocal stem (10 ms hop), cached to
timing/raw/vocal_features.npz: rms_db, onset strength (spectral flux),
pyin f0 (MIDI) + voiced prob, and spectral centroid / zcr (consonant cues).
Run: python timing/features.py
"""
from pathlib import Path
import numpy as np, soundfile as sf, librosa
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "timing/raw/vocal_features.npz"
SR, HOP = 22050, 220  # ~9.98 ms

def compute():
    y, sr = sf.read(ROOT / "inputs/stems/vocals.wav", dtype="float32", always_2d=True)
    y = librosa.resample(y.mean(1), orig_sr=sr, target_sr=SR)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=HOP, center=True)[0]
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP, n_fft=1024)
    f0, vflag, vprob = librosa.pyin(y, fmin=70, fmax=900, sr=SR, frame_length=2048, hop_length=HOP)
    cent = librosa.feature.spectral_centroid(y=y, sr=SR, n_fft=1024, hop_length=HOP)[0]
    zcr = librosa.feature.zero_crossing_rate(y, frame_length=1024, hop_length=HOP)[0]
    n = min(map(len, (rms, onset, f0, cent, zcr)))
    np.savez_compressed(OUT, t=np.arange(n) * HOP / SR, rms_db=20*np.log10(rms[:n]+1e-6), onset=onset[:n],
                        midi=librosa.hz_to_midi(f0[:n]), vprob=vprob[:n], cent=cent[:n], zcr=zcr[:n])

def load():
    if not OUT.exists():
        compute()
    return dict(np.load(OUT))

if __name__ == "__main__":
    compute(); print("wrote", OUT)
