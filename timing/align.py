#!/usr/bin/env python3
"""Forced alignment of the known display lyrics to the isolated vocal stem.

Step 1 (this script, --stage whisper): stable-ts `model.align()` per line, each
line in its own audio window seeded by the Suno line times (window = Suno line
start - 1.2 s .. Suno line end + 1.2 s, clipped halfway into neighbouring
lines). Output: timing/raw/whisper_align.json (raw per-word times).

Step 2 (--stage reconcile, default runs both): compare whisper vs Suno word
boundaries; where they disagree by > 80 ms, pick the candidate with the
stronger acoustic evidence on the vocal stem (see acoustics.py). Writes
timing/aligned_words.json and timing/raw/reconcile_log.json.

Never transcribes: the text is always inputs/lyrics.txt.
Run: python timing/align.py [--stage whisper|reconcile|all] [--model large-v3]
"""
import argparse, json, sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "timing"
sys.path.insert(0, str(T))
import build_timing as bt  # noqa: E402  (parse_lyrics, suno_words, norm)

SR = 16000
PAD = 1.2


def display_lines():
    secs = bt.parse_lyrics()
    return [(s["name"], text) for s in secs for text in s["lines"]]


def suno_lines(lines):
    sw = bt.suno_words()
    out, k = [], 0
    for _, text in lines:
        n = len(text.split())
        ws = sw[k:k + n]; k += n
        for (dw, (w, _, _)) in zip(text.split(), ws):
            assert bt.norm(dw) == bt.norm(w), (dw, w)
        out.append(ws)
    return out


def load_vocals():
    import librosa
    y, sr = sf.read(ROOT / "inputs/stems/vocals.wav", dtype="float32", always_2d=True)
    y = y.mean(1)
    return librosa.resample(y, orig_sr=sr, target_sr=SR).astype(np.float32)


def stage_whisper(model_name):
    import stable_whisper, torch
    lines = display_lines()
    sl = suno_lines(lines)
    y = load_vocals()
    dur = len(y) / SR
    model = stable_whisper.load_model(model_name, device="cuda" if torch.cuda.is_available() else "cpu")
    res = []
    for i, ((sec, text), ws) in enumerate(zip(lines, sl)):
        s0, s1 = ws[0][1], ws[-1][2]
        prev_end = sl[i - 1][-1][2] if i else 0.0
        next_start = sl[i + 1][0][1] if i + 1 < len(sl) else dur
        a = max(s0 - PAD, (prev_end + s0) / 2, 0.0)
        b = min(s1 + PAD, (s1 + next_start) / 2, dur)
        seg = y[int(a * SR):int(b * SR)]
        r = model.align(seg, text, language="en", original_split=False)
        words = [w for s in r.segments for w in s.words]
        got = [(w.word.strip(), a + w.start, a + w.end, getattr(w, "probability", None)) for w in words]
        if len(got) != len(text.split()):
            sys.exit(f"line {i+1}: whisper returned {len(got)} words for {text!r}: {got}")
        res.append({"line": i + 1, "section": sec, "text": text, "window": [round(a, 3), round(b, 3)],
                    "words": [{"word": dw, "start": round(s, 3), "end": round(e, 3),
                               "prob": None if p is None else round(float(p), 3)}
                              for dw, (_, s, e, p) in zip(text.split(), got)]})
        print(f"{i+1:2d} {a:7.2f}-{b:7.2f} " + " ".join(f"{w['word']}@{w['start']:.2f}" for w in res[-1]["words"]))
    (T / "raw").mkdir(exist_ok=True)
    (T / "raw/whisper_align.json").write_text(json.dumps(
        {"model": model_name, "method": "stable-ts model.align per line, Suno-seeded windows",
         "lines": res}, indent=1) + "\n")


def stage_reconcile():
    import acoustics
    acoustics.reconcile()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=["whisper", "reconcile", "all"])
    ap.add_argument("--model", default="large-v3")
    a = ap.parse_args()
    if a.stage in ("whisper", "all"):
        stage_whisper(a.model)
    if a.stage in ("reconcile", "all"):
        stage_reconcile()
