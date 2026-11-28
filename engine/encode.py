"""Audio mixes and muxing. The picture is encoded once (out/picture.mp4) and muxed three times.

  backing = inputs/stems/instrumental.wav
  guide   = instrumental + vocals at guide_vocal_gain_db (default -12 dB). Clipping guard: the sum is
            measured first; only if its peak exceeds limiter_ceiling_db (-1 dBFS) is ffmpeg's
            lookahead `alimiter` applied, at that ceiling (it acts only on the few peaks over it).
            Otherwise the mix is untouched. The decision and peaks are logged to out/audio/mix_report.json.
  full    = inputs/song.wav
All three are trimmed/padded to the song duration (sections.yaml song.duration_s), 48 kHz, AAC 320k.

  python -m engine.encode            mixes + mux the 3 MP4s from out/picture.mp4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.config import load_project  # noqa: E402


def _db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def mix_audio(p, which, out_dir=None):
    a = p.cfg["audio"]
    out_dir = Path(out_dir or ROOT / "out/audio")
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = p.duration
    out = out_dir / f"{which}.wav"
    report_f = out_dir / "mix_report.json"
    report = json.loads(report_f.read_text()) if report_f.exists() else {}

    def load(path):
        x, sr = sf.read(str(p.path(path)), dtype="float64", always_2d=True)
        n = int(round(dur * sr))
        if x.shape[0] < n:
            x = np.concatenate([x, np.zeros((n - x.shape[0], x.shape[1]))])
        return x[:n], sr

    if which in ("backing", "full"):
        x, sr = load(a["backing"] if which == "backing" else a["full"])
        sf.write(str(out), x, sr, subtype="PCM_24")
        report[which] = {"source": a[which if which == "full" else "backing"], "peak_dbfs": round(_db(np.abs(x).max()), 2)}
    elif which == "guide":
        inst, sr = load(a["backing"])
        voc, sr2 = load(a["vocals"])
        assert sr == sr2, "stem sample rates differ"
        g = 10 ** (float(a.get("guide_vocal_gain_db", -12.0)) / 20)
        mix = inst + g * voc
        peak = np.abs(mix).max()
        ceil_db = float(a.get("limiter_ceiling_db", -1.0))
        ceil = 10 ** (ceil_db / 20)
        info = {"vocal_gain_db": a.get("guide_vocal_gain_db", -12.0), "sum_peak_dbfs": round(_db(peak), 2),
                "samples_over_ceiling": int((np.abs(mix) > ceil).sum()), "ceiling_dbfs": ceil_db}
        raw = out_dir / "guide_sum.wav"
        sf.write(str(raw), mix.astype(np.float32), sr, subtype="FLOAT")
        if peak > ceil:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af",
                            f"alimiter=limit={ceil:.4f}:attack=5:release=50:level=disabled",
                            "-c:a", "pcm_s24le", str(out)], check=True)
            y, _ = sf.read(str(out), dtype="float64")
            info.update(limiter="alimiter (lookahead), applied", out_peak_dbfs=round(_db(np.abs(y).max()), 2),
                        max_gain_reduction_db=round(_db(peak) - ceil_db, 2))
        else:
            sf.write(str(out), mix, sr, subtype="PCM_24")
            info.update(limiter="not needed (sum below ceiling)", out_peak_dbfs=round(_db(peak), 2))
        raw.unlink()
        report["guide"] = info
    else:
        raise ValueError(which)
    report_f.write_text(json.dumps(report, indent=1))
    return out


def mux(picture, audio, out, p, bitrate=None):
    bitrate = bitrate or p.cfg.get("encode", {}).get("audio_bitrate", "320k")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(picture), "-i", str(audio),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", bitrate,
                    "-ar", "48000", "-movflags", "+faststart", str(out)], check=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/karaoke.yaml")
    ap.add_argument("--picture", default="out/picture.mp4")
    args = ap.parse_args(argv)
    p = load_project(args.config)
    pic = ROOT / args.picture
    outs = p.cfg["encode"]["outputs"]
    for which in ("backing", "guide", "full"):
        wav = mix_audio(p, which)
        o = mux(pic, wav, ROOT / outs[which], p)
        print("wrote", o)
    print((ROOT / "out/audio/mix_report.json").read_text())


if __name__ == "__main__":
    main()
