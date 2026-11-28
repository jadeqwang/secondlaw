"""Pigment ground: warm black with a very faint, static mineral mottle and sparse dust.

Static by design (no motion, so nothing can ever move backwards) and quiet enough that it never
competes with the lyrics. Cached per (W, H, seed).
"""
from __future__ import annotations

import cv2
import numpy as np

from engine.config import hex_rgb

_CACHE = {}


def render(ctx):
    p = ctx.project
    cfg = p.module_cfg("background")
    seed = int(p.cfg.get("seed", 0))
    key = (ctx.W, ctx.H, seed, tuple(sorted((k, str(v)) for k, v in cfg.items())))
    if key not in _CACHE:
        rng = np.random.default_rng(seed + 404)
        H, W = ctx.H, ctx.W
        ground = np.array(hex_rgb(p.palette["ground"]["warm_black"]), np.float32)
        lapis = np.array(hex_rgb(p.palette["pigment"]["lapis"]), np.float32)
        ochre = np.array(hex_rgb(p.palette["pigment"]["ochre"]), np.float32)
        img = np.empty((H, W, 3), np.float32)
        img[:] = ground
        mott = float(cfg.get("mottle", 0.012))
        for scale, amp in ((90, 1.0), (24, 0.5)):
            gh, gw = max(2, int(H / scale)), max(2, int(W / scale))
            n1 = cv2.resize(rng.standard_normal((gh, gw)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
            n2 = cv2.resize(rng.standard_normal((gh, gw)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
            img += (mott * amp) * (np.clip(n1, 0, None)[..., None] * (lapis - ground) * 0.6
                                   + np.clip(n2, 0, None)[..., None] * (ochre - ground) * 0.6)
        dust = float(cfg.get("dust", 0.0025))
        nd = int(H * W * dust)
        ys = rng.integers(0, H, nd)
        xs = rng.integers(0, W, nd)
        cols = np.stack([lapis, ochre, np.array(hex_rgb(p.palette["pigment"]["cinnabar"]), np.float32),
                         np.array(hex_rgb(p.palette["pigment"]["malachite"]), np.float32)])[rng.integers(0, 4, nd)]
        a = rng.uniform(0.04, 0.14, nd)[:, None].astype(np.float32)
        img[ys, xs] = img[ys, xs] * (1 - a) + cols * a
        out = np.ones((H, W, 4), np.float32)
        out[..., :3] = np.clip(img, 0, 1)
        _CACHE[key] = out
    return _CACHE[key].copy()
