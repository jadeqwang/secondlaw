#!/usr/bin/env python3
"""Sanity checks on timing/lyrics_words.json against the vocal stem:
monotone times, no zero/negative-length words, and each line start vs the
acoustic vocal attack (largest 30 ms RMS rise near the start; weak rises are
flagged as legato entries). Run: python timing/check_timing.py
"""
import json, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent; T = ROOT / "timing"
sys.path.insert(0, str(T)); import features
F = features.load(); t, r = F["t"], F["rms_db"]
d = json.loads((T / "lyrics_words.json").read_text())
bad = 0; prev = -1
for w in d["words"]:
    if not w["end"] > w["start"]: print("ZERO/NEG", w); bad += 1
    if w["start"] < prev - 1e-6: print("NON-MONOTONE", w); bad += 1
    if w["end"] - w["start"] < 0.06: print("SHORT(<60ms)", w)
    prev = w["end"]
def onset(s):
    """Vocal attack nearest the line start: the frame in [s-0.25, s+0.15] with the
    largest 30 ms RMS rise (dB). Returns (time, rise_db); rise < 6 dB = legato entry."""
    m = np.where((t >= s - 0.25) & (t <= s + 0.15))[0]
    rise = r[m + 3] - r[m - 3]
    k = int(np.argmax(rise))
    return float(t[m[k]] - 0.01), float(rise[k])   # attack begins ~1 frame before the steepest point
worst = 0
for L in d["lines"]:
    o, rise = onset(L["start"])
    tag = "" if rise >= 6 else "  (legato entry, weak attack)"
    if rise >= 6: worst = max(worst, abs(o - L["start"]))
    print(f"line {L['line']:2d} start {L['start']:8.3f}  attack {o:8.3f} (+{rise:4.1f} dB)  d={1000*(L['start']-o):+5.0f} ms  {L['text']}{tag}")
print(f"errors: {bad}; worst line-onset offset {1000*worst:.0f} ms")
