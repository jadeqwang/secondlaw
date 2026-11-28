"""Small deterministic raster helpers (numpy + OpenCV + skia)."""
from __future__ import annotations

import cv2
import numpy as np
import skia

cv2.setNumThreads(1)  # deterministic & we parallelise across frames instead


def empty(H, W):
    return np.zeros((H, W, 4), np.float32)


def splat(H, W, px, py, rgb, weight, gain=2.2, blur_px=0.0):
    """Bilinear splat of grains into a premultiplied RGBA float32 layer.

    Coverage accumulates per pixel; alpha = 1 - exp(-gain * coverage) (dense grains saturate,
    sparse ones stay granular); colour is the coverage-weighted mean of grain colours.
    """
    out = np.zeros((H, W, 4), np.float32)
    if px.size == 0:
        return out
    x0 = np.floor(px).astype(np.int64)
    y0 = np.floor(py).astype(np.int64)
    fx = (px - x0).astype(np.float32)
    fy = (py - y0).astype(np.float32)
    idx, wts, src = [], [], []
    for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xx, yy = x0 + dx, y0 + dy
        ok = (xx >= 0) & (xx < W) & (yy >= 0) & (yy < H)
        idx.append((yy * W + xx)[ok])
        wts.append((w * weight)[ok])
        src.append(np.nonzero(ok)[0])
    idx = np.concatenate(idx)
    wts = np.concatenate(wts).astype(np.float64)
    src = np.concatenate(src)
    if idx.size == 0:
        return out
    cov = np.bincount(idx, weights=wts, minlength=H * W).reshape(H, W)
    acc = [np.bincount(idx, weights=wts * rgb[src, c], minlength=H * W).reshape(H, W) for c in range(3)]
    cov = cov.astype(np.float32)
    acc = np.stack(acc, -1).astype(np.float32)
    if blur_px > 0.05:
        cov = cv2.GaussianBlur(cov, (0, 0), blur_px)
        acc = cv2.GaussianBlur(acc, (0, 0), blur_px)
    alpha = 1.0 - np.exp(-gain * cov)
    col = acc / np.maximum(cov, 1e-6)[..., None]
    out[..., :3] = col * alpha[..., None]
    out[..., 3] = alpha
    return out


def glow(rgb_premult, sigma_px, strength, downsample=4):
    """Cheap soft glow: blur at reduced resolution, upsample. Returns RGB float32."""
    H, W = rgb_premult.shape[:2]
    ds = max(1, int(downsample))
    small = cv2.resize(rgb_premult, (max(1, W // ds), max(1, H // ds)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), max(0.5, sigma_px / ds))
    big = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
    return big * strength


class SkCanvas:
    """Skia raster canvas over a numpy RGBA8 buffer (premultiplied)."""

    def __init__(self, H, W):
        self.buf = np.zeros((H, W, 4), np.uint8)
        self.surface = skia.Surface(self.buf)  # RGBA8888, premultiplied, backed by self.buf
        self.canvas = self.surface.getCanvas()

    def float(self):
        return self.buf.astype(np.float32) / 255.0


def polyline_path(arrs, closed=False):
    path = skia.Path()
    for a in arrs:
        if len(a) < 2:
            continue
        path.addPoly([skia.Point(float(x), float(y)) for x, y in a], closed)
    return path


def emission_layer(rgb):
    """RGB emission -> premultiplied RGBA with alpha = max channel (for screen/add blending)."""
    a = np.clip(rgb.max(-1), 0.0, 1.0)
    out = np.empty(rgb.shape[:2] + (4,), np.float32)
    out[..., :3] = np.clip(rgb, 0.0, 1.0)
    out[..., 3] = a
    return out
