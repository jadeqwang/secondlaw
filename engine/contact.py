"""Legibility contact sheet: a still at every line start -> out/stills/line_XX.png + a labelled grid.

  python -m engine.contact [--config configs/karaoke.yaml] [--offset 0.0]
--offset adds seconds after each line start (e.g. 0.5 to see the sweep under way).
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.config import load_project  # noqa: E402
from engine import compose as C  # noqa: E402
from engine.render import write_png  # noqa: E402

_G = {}


def _init(config):
    p = load_project(config)
    _G["p"], _G["c"] = p, C.Compositor(p)


def _one(job):
    n, t = job
    p, c = _G["p"], _G["c"]
    f = int(round(t * p.fps))
    img = c.frame(f)
    out = ROOT / f"out/stills/line_{n:02d}.png"
    write_png(out, img)
    return n, f, str(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/karaoke.yaml")
    ap.add_argument("--offset", type=float, default=0.0)
    args = ap.parse_args(argv)
    p = load_project(args.config)
    off = float(p.cfg.get("lyric_offset_ms", 0)) / 1000
    jobs = [(L["line"], L["start"] + off + args.offset) for L in p.lines]
    with mp.get_context("fork").Pool(min(len(jobs), 18), initializer=_init, initargs=(args.config,)) as pool:
        res = sorted(pool.map(_one, jobs))
    tiles = []
    for n, f, path in res:
        im = cv2.imread(path)
        im = cv2.resize(im, (640, 360), interpolation=cv2.INTER_AREA)
        cv2.putText(im, f"line {n}  {f / p.fps:7.2f}s", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (90, 200, 255), 1,
                    cv2.LINE_AA)
        tiles.append(im)
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)])
    cv2.imwrite(str(ROOT / "out/stills/contact_sheet.png"), grid)
    print("wrote", ROOT / "out/stills/contact_sheet.png", len(res), "lines")


if __name__ == "__main__":
    main()
