"""Grade: saturation curve, vignette, film grain, footage matching.

Images are float32 RGB in [0, 1] (display-referred sRGB-ish values; the whole engine works there).
Film grain is luminance-only, ~4% sigma at mid-grey (3-5% band), softer in deep blacks so the
warm-black ground stays calm. It is seeded per frame index, so any frame re-renders identically.
"""
from __future__ import annotations

import cv2
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def luminance(rgb):
    return rgb @ LUMA


def saturation_curve(rgb, sat: float, knee: float = 0.55):
    """Scale chroma by `sat`, with a soft knee that compresses high chroma (no neon)."""
    y = luminance(rgb)[..., None]
    c = rgb - y
    mag = np.sqrt((c * c).sum(-1, keepdims=True)) + 1e-6
    # soft-knee compression of chroma magnitude above `knee`
    e = np.maximum(mag - knee, 0.0)
    comp = mag - e + e / (1.0 + e / (1.0 - knee + 1e-6))
    return np.clip(y + c * (comp / mag) * sat, 0.0, 1.0)


_vig_cache = {}


def vignette_mask(W, H, strength=0.22, roundness=1.0):
    key = (W, H, strength, roundness)
    if key not in _vig_cache:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        u = min(W, H)
        dx = (xx - W / 2 + 0.5) / (0.5 * W)
        dy = (yy - H / 2 + 0.5) / (0.5 * H)
        r = np.sqrt(dx * dx * roundness + dy * dy) / np.sqrt(1 + roundness)
        _vig_cache[key] = (1.0 - strength * np.clip((r - 0.35) / 0.65, 0, 1) ** 1.6)[..., None].astype(np.float32)
    return _vig_cache[key]


def film_grain(H, W, frame_index: int, seed: int, sigma=0.04, size_px=1.0):
    rng = np.random.Generator(np.random.PCG64([int(seed) & 0xFFFFFFFF, int(frame_index)]))
    n = rng.standard_normal((H, W), dtype=np.float32)
    if size_px > 1.05:
        s = 0.5 * (size_px - 1.0) + 0.35
        n = cv2.GaussianBlur(n, (0, 0), s)
        n /= max(1e-6, float(np.sqrt(np.mean(n * n))))
    return n * sigma


def apply_grade(rgb, frame_index: int, cfg: dict, fade: float = 1.0):
    """Final grade over the composited frame (float32 RGB [0,1], modified copy returned)."""
    H, W = rgb.shape[:2]
    g = cfg or {}
    out = rgb * vignette_mask(W, H, g.get("vignette", 0.22))
    sigma = float(g.get("grain_sigma", 0.04))
    if sigma > 0:
        u = min(W, H)
        grain = film_grain(H, W, frame_index, int(g.get("grain_seed", 1951)), sigma,
                           size_px=float(g.get("grain_size", 1.0)) * u / 1080.0)
        y = luminance(out)
        amp = (0.35 + 0.65 * np.sqrt(np.clip(y / 0.5, 0, 1)))  # softer in deep blacks
        out = out + (grain * amp)[..., None]
    if fade < 1.0:
        out = out * fade
    return np.clip(out, 0.0, 1.0)


def match_footage(rgb, palette: dict, amount=0.75):
    """Pull external footage toward the locked palette: desaturate, warm-black floor, light tint."""
    from engine.config import hex_rgb
    ground = np.array(hex_rgb(palette["ground"]["warm_black"]), np.float32)
    tint = np.array(hex_rgb(palette["light"]["pale_gold"]), np.float32)
    y = luminance(rgb)[..., None]
    des = y + (rgb - y) * 0.55
    toned = ground + (tint - ground) * y  # duotone warm black -> pale gold
    out = des * (1 - 0.5 * amount) + toned * (0.5 * amount)
    return np.clip(out, 0, 1).astype(np.float32)
