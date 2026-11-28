"""Wind: closed-form grain trajectories (no stepped simulation).

Every airborne grain's position is a pure function of (grain id, t, params):

  released grain (scatter):  p(t) = p_release + dir * k_i * S * (Wc(t) - Wc(tau_i))
                                    + lift_i * (1 - exp(-s / 0.8)) * up
                                    + A * ramp(s) * curl(psi)(p_base, t)
      tau_i  = release time (inverse of the monotone scatter track at the grain's threshold)
      Wc     = cumulative integral of the eased, gusty wind strength (monotone, precomputed)
      s      = t - tau_i
      psi    = a fixed, seeded sum of sinusoids; its curl is analytic (divergence-free wobble)
  arriving grain (mandala 2): p(t) = target - dir * D_i * u^1.7 + perp * h_i * sin(pi u) + ...
      u = (t_arrive_i - t) / T_i in (0, 1]; x increases monotonically in t (forward only).

Gusts are a seeded schedule baked into the wind and scatter tracks (engine/clock.py), so releases
cluster in gusts. Motion blur integrates a few sub-frame samples of the same closed form.
"""
from __future__ import annotations

import math

import numpy as np

from engine.config import hex_rgb
from engine.raster import splat
from modules.mandala.build import system as mandala_system


class Curl:
    def __init__(self, seed, octaves=3):
        rng = np.random.default_rng(seed)
        self.k = []
        for o in range(octaves):
            for _ in range(3):
                ang = rng.uniform(0, 2 * math.pi)
                f = (2.5 * 2 ** o) * rng.uniform(0.8, 1.25)
                self.k.append((f * math.cos(ang), f * math.sin(ang), rng.uniform(0.2, 0.6) * (o + 1),
                               rng.uniform(0, 2 * math.pi), 1.0 / (2 ** o) / f))

    def __call__(self, x, y, t):
        vx = np.zeros_like(x)
        vy = np.zeros_like(y)
        for kx, ky, w, ph, a in self.k:
            c = a * np.cos(kx * x + ky * y + w * t + ph)
            vx += c * ky
            vy -= c * kx
        return vx, vy


_CURL = {}


def curl_for(seed):
    if seed not in _CURL:
        _CURL[seed] = Curl(seed)
    return _CURL[seed]


def _band_dim(ctx, py, cfg):
    d = float(cfg.get("lyric_band_dim", 0.0))
    if d <= 0:
        return 1.0
    y0, y1 = cfg.get("lyric_band", [0.64, 0.95])
    yy = py / ctx.H
    inside = np.clip(np.minimum((yy - y0) / 0.04, (y1 - yy) / 0.04), 0, 1)
    return 1.0 - d * inside


def render(ctx):
    p, clock = ctx.project, ctx.clock
    cfg = p.module_cfg("particles")
    sysm = mandala_system(p, clock)
    t = ctx.t
    seed = int(p.cfg.get("seed", 0))
    curl = curl_for(seed + 5)
    speed = float(cfg.get("wind_speed", 0.6))          # u per second at wind strength 1
    turb = float(cfg.get("turbulence", 0.035)) * math.sqrt(max(ctx.intensity, 0.0))
    max_flight = float(cfg.get("max_flight", 9.0))
    shutter = float(cfg.get("shutter", 0.5)) / p.fps
    nsub = int(cfg.get("motion_samples", 3))
    ang = math.radians(clock.get("wind_dir", t))
    dvec = np.array([math.cos(ang), math.sin(ang)])
    perp = np.array([-dvec[1], dvec[0]])
    gw = float(cfg.get("grain_weight", 2.5))  # airborne grains are sparse: give each more presence
    xs, ys, cs, ws = [], [], [], []

    for i, md in enumerate(sysm.m):
        geo = md["geo"]
        R = md["rng_flight"]
        # ---- released grains (blown away)
        tau = md["t_release"]
        sel = np.nonzero((tau <= t) & (tau > t - max_flight - shutter))[0]
        if sel.size:
            ta = tau[sel]
            x0, y0 = sysm.to_u(i, geo.x[sel], geo.y[sel], ang=sysm.angles(ta), zoom=clock.get_many("zoom", ta))
            k = 0.6 + 0.8 * R[sel, 0]
            lift = 0.015 + 0.07 * R[sel, 1]
            Wt0 = clock.get_many("wind_cum", ta)
            col = md["colors"][sel]
            for j in range(nsub):
                ts = t - shutter * (j / max(1, nsub - 1) if nsub > 1 else 0.0)
                s = ts - ta
                ok = s >= 0
                drift = speed * k * (clock.get("wind_cum", ts) - Wt0)
                bx = x0 + dvec[0] * drift
                by = y0 + dvec[1] * drift - lift * (1 - np.exp(-s / 0.8))
                ramp = 1 - np.exp(-np.maximum(s, 0) / 1.2)
                vx, vy = curl(bx * 1.0, by * 1.0, ts * 0.5 + R[sel, 2] * 3)
                px_u = bx + turb * ramp * vx
                py_u = by + turb * ramp * vy
                fade = np.exp(-np.maximum(s, 0) / 6.0)
                xs.append(px_u[ok]); ys.append(py_u[ok]); cs.append(col[ok])
                ws.append((gw * fade / nsub)[ok].astype(np.float32))
        # ---- arriving grains (on the wind, settling into this mandala)
        if sysm.arrive_on_wind[min(i, len(sysm.arrive_on_wind) - 1)]:
            ta = md["t_arrive"]
            T = 2.2 + 2.0 * R[:, 3]
            sel = np.nonzero((ta > t) & (ta - T <= t))[0]
            if sel.size:
                tsel = ta[sel]
                tx, ty = sysm.to_u(i, geo.x[sel], geo.y[sel], ang=sysm.angles(tsel), zoom=clock.get_many("zoom", tsel))
                D = tx * dvec[0] + ty * dvec[1] + ctx.half_w_u + 0.06 + 0.3 * R[sel, 4]
                h = (R[sel, 5] - 0.5) * 0.18
                col = md["colors"][sel]
                for j in range(nsub):
                    ts = t - shutter * (j / max(1, nsub - 1) if nsub > 1 else 0.0)
                    uf = np.clip((tsel - ts) / T[sel], 0, 1)
                    e = uf ** 1.7
                    bx = tx - dvec[0] * D * e + perp[0] * h * np.sin(np.pi * uf)
                    by = ty - dvec[1] * D * e + perp[1] * h * np.sin(np.pi * uf)
                    vx, vy = curl(bx, by, ts * 0.5 + R[sel, 2] * 3)
                    bx = bx + turb * uf * vx
                    by = by + turb * uf * vy
                    xs.append(bx); ys.append(by); cs.append(col)
                    ws.append(np.full(sel.size, gw / nsub, np.float32))

    # ---- intro: a single grain falls into light
    fall = None
    for s in p.sections:
        if "grain_fall" in s:
            fall = (p.resolve_time(s["grain_fall"][0], s), p.resolve_time(s["grain_fall"][1], s))
    extra = None
    if fall and fall[0] <= t < fall[1] + 0.2:
        pale = np.array(hex_rgb(p.palette["light"]["pale_gold"]), np.float32)
        gx, gy, gw = [], [], []
        for j in range(8):
            ts = t - j * 0.035
            v = np.clip((ts - fall[0]) / (fall[1] - fall[0]), 0, 1)
            e = 1 - (1 - v) ** 2.2  # decelerating into the centre
            sx, sy = sysm.center[0] + 0.004, -ctx.half_h_u - 0.03
            gx.append(sx + (sysm.center[0] - sx) * e + 0.006 * math.sin(6.0 * v))
            gy.append(sy + (sysm.center[1] - sy) * e)
            gw.append((1.0 if j == 0 else 0.35 * (1 - j / 8)) * min(1.0, (t - fall[0]) / 0.8))
        extra = (np.array(gx), np.array(gy), np.tile(pale, (len(gx), 1)), np.array(gw, np.float32))

    if extra is not None:
        xs.append(extra[0]); ys.append(extra[1]); cs.append(extra[2]); ws.append(extra[3])
    if not xs:
        return np.zeros((ctx.H, ctx.W, 4), np.float32)
    X = np.concatenate(xs); Y = np.concatenate(ys); C = np.concatenate(cs); Wt = np.concatenate(ws)
    px, py = ctx.u_to_px(X, Y)
    keep = (px > -2) & (px < ctx.W + 2) & (py > -2) & (py < ctx.H + 2)
    px, py, C, Wt = px[keep], py[keep], C[keep], Wt[keep]
    Wt = Wt * _band_dim(ctx, py, cfg)
    out = splat(ctx.H, ctx.W, px, py, C, Wt, gain=float(cfg.get("coverage_gain", 2.4)), blur_px=ctx.grain_blur)
    if extra is not None:
        # soft light around the falling grain (small, no flare)
        import cv2
        ex, ey = ctx.u_to_px(extra[0][:1], extra[1][:1])
        dot = np.zeros((ctx.H, ctx.W), np.float32)
        xi, yi = int(round(ex[0])), int(round(ey[0]))
        if 0 <= xi < ctx.W and 0 <= yi < ctx.H:
            dot[yi, xi] = 1.0
            dot = cv2.GaussianBlur(dot, (0, 0), 3.0 * ctx.px_scale)
            dot = dot / max(dot.max(), 1e-6) * 0.35 * float(extra[3][0])
            pale = np.array(hex_rgb(p.palette["light"]["pale_gold"]), np.float32)
            out[..., :3] = out[..., :3] + dot[..., None] * pale * (1 - out[..., 3:4])
            out[..., 3] = out[..., 3] + dot * (1 - out[..., 3])
    return out
