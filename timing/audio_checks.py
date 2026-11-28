#!/usr/bin/env python3
"""Cut listening snippets to review/audio_checks/ so the artist can confirm the
timing decisions by ear. Clicks: 1.5 kHz 15 ms blips at word starts (higher
2.5 kHz blip on line starts). Run: python timing/audio_checks.py
"""
import json, subprocess, sys
from pathlib import Path
import numpy as np, soundfile as sf
ROOT = Path(__file__).resolve().parent.parent; T = ROOT / "timing"
OUT = ROOT / "review/audio_checks"; OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(T)); import build_timing as bt
voc, SR = sf.read(ROOT / "inputs/stems/vocals.wav", dtype="float32", always_2d=True)
mix, _ = sf.read(ROOT / "inputs/song.wav", dtype="float32", always_2d=True)
D = json.loads((T / "lyrics_words.json").read_text())
SUNO = bt.suno_words()

def seg(x, a, b, fade=0.02):
    y = x[int(a * SR):int(b * SR)].copy()
    n = int(fade * SR); ramp = np.linspace(0, 1, n)[:, None]
    y[:n] *= ramp; y[-n:] *= ramp[::-1]
    return y

def click(n, times, a, freq=1500, amp=0.35):
    c = np.zeros(n, np.float32); L = int(0.015 * SR); tt = np.arange(L) / SR
    blip = (amp * np.sin(2 * np.pi * freq * tt) * np.exp(-tt / 0.004)).astype(np.float32)
    for t, f in times:
        i = int((t - a) * SR)
        if 0 <= i < n - L:
            b = blip if f == freq else (amp * np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.004)).astype(np.float32)
            c[i:i + L] += b
    return c

def write(name, y):
    sf.write(OUT / name, y, SR, subtype="PCM_16")

def with_clicks(x, a, b, starts, line_starts=()):
    y = seg(x, a, b)
    ts = [(t, 1500) for t in starts if t not in line_starts] + [(t, 2500) for t in line_starts]
    c = click(len(y), ts, a)
    return np.clip(y + c[:, None], -1, 1)

def words(line):
    return D["lines"][line - 1]["words"]

def suno_line(line):
    k = sum(len(L["words"]) for L in D["lines"][:line - 1]); n = len(words(line))
    return SUNO[k:k + n]

def do_line(tag, line, a, b):
    ws = words(line)
    write(f"{tag}_vocal.wav", seg(voc, a, b))
    write(f"{tag}_mix.wav", seg(mix, a, b))
    write(f"{tag}_vocal_clicks_new.wav", with_clicks(voc, a, b, [w["start"] for w in ws]))
    write(f"{tag}_vocal_clicks_suno.wav", with_clicks(voc, a, b, [s for _, s, _ in suno_line(line)]))
    for i, w in enumerate(ws):
        write(f"{tag}_w{i}_{w['word'].replace(chr(39), '')}.wav", seg(voc, w["start"], w["end"] + 0.03, 0.01))

do_line("line11", 11, 139.9, 148.6)
do_line("line08_dont_ch1", 8, 77.9, 81.0)
do_line("line16_dont_ch2", 16, 173.9, 177.0)
write("outro_and_check_vocal.wav", seg(voc, 186.5, 192.5))
write("outro_and_check_mix.wav", seg(mix, 186.5, 192.5))
# whole song: mix with clicks at every word start (line starts higher pitch) -> mp3
allw = [w["start"] for w in D["words"]]; ls = [L["start"] for L in D["lines"]]
y = with_clicks(mix * 0.7, 0, len(mix) / SR, allw, ls)
tmp = OUT / "_full.wav"; sf.write(tmp, y, SR, subtype="PCM_16")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-b:a", "192k", str(OUT / "full_song_word_clicks.mp3")], check=True)
tmp.unlink()
y = with_clicks(voc, 0, len(voc) / SR, allw, ls)
sf.write(tmp, y, SR, subtype="PCM_16")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-b:a", "192k", str(OUT / "full_vocal_word_clicks.mp3")], check=True)
tmp.unlink()
print("\n".join(sorted(p.name for p in OUT.iterdir())))
