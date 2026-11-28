"""Mandala build: reveal by progress (ring by ring, centre outward), placement, camera, release.

`MandalaSystem` holds everything the mandala, particle and light modules share. All per-grain
times are pure functions of (geometry seed, timing tracks): arrival time = when the eased
progress track first reaches the grain's reveal threshold; release time = when the scatter
track first reaches the grain's release threshold. Both tracks are monotone, so a grain arrives
once and leaves once: nothing ever returns (forward-only).

The mandala layer shows grains that have arrived and not been released. Before wind scatter it is
exactly n-fold symmetric: reveal thresholds, colours, shades, the settle offset and the ripple
depend only on the grain's sector-local index and radius, never on its sector.
"""
from __future__ import annotations

import math

import numpy as np

from engine.config import hex_rgb
from engine.raster import splat
from . import geometry as G


def pigment_table(palette):
    P = palette["pigment"]
    lapis, cinn, mal, ochre = (np.array(hex_rgb(P[k])) for k in ("lapis", "cinnabar", "malachite", "ochre"))
    gold = np.array(hex_rgb(palette["accent"]["gold_leaf"]))
    pale = np.array(hex_rgb(palette["light"]["pale_gold"]))
    ground = np.array(hex_rgb(palette["ground"]["warm_black"]))
    sand = ochre * 0.45 + pale * 0.55
    deep_lapis = lapis * 0.55 + ground * 0.45
    deep_mal = mal * 0.55 + ground * 0.45
    return np.stack([lapis, cinn, mal, ochre, gold, sand, deep_lapis, deep_mal]).astype(np.float32)


class MandalaSystem:
    def __init__(self, project, clock):
        self.p = project
        self.clock = clock
        mc = project.module_cfg("mandala")
        self.n = int(mc.get("symmetry", 8))
        self.spacing = float(mc.get("grain_spacing", 0.0042))
        self.center = np.array(mc.get("center", [0.0, -0.135]), float)   # u units from frame centre
        self.radius = float(mc.get("radius", 0.30))                       # u units
        self.scales = list(mc.get("scales", [1.0, 0.86]))
        self.base_angle = math.radians(float(mc.get("base_angle_deg", 22.5)))
        self.arrive_on_wind = list(mc.get("arrive_on_wind", [False, True]))
        self.settle_px = float(mc.get("settle", 0.012))
        self.settle_s = float(mc.get("settle_seconds", 0.35))
        self.gain = float(mc.get("coverage_gain", 2.0))
        seed = int(project.cfg.get("seed", 0))
        self.pal = pigment_table(project.palette)
        self.m = []
        for i, ms in enumerate(clock.mandala_seeds):
            geo = G.mandala(self.n, int(ms), self.spacing)
            sec = geo.sector
            rng = np.random.default_rng(seed * 31 + int(ms))
            col = self.pal[sec.color] * sec.shade[:, None]
            col = col * (1.0 + rng.normal(0, 0.035, col.shape))  # mineral hue jitter
            col = np.clip(col, 0, 1).astype(np.float32)
            colors = np.tile(col, (self.n, 1))
            reveal = geo.per_grain(sec.reveal)
            rho = geo.per_grain(sec.rho)
            ring = geo.per_grain(sec.ring)
            # release thresholds (wind scatter is allowed to break symmetry)
            th = np.arctan2(geo.y, geo.x)
            key = (0.62 * rho + 0.16 * (0.5 - 0.5 * np.cos(th + self.base_angle))
                   + 0.08 * np.sin(3 * th + rng.uniform(0, 6.28)) + 0.14 * rng.uniform(0, 1, geo.N))
            order = np.argsort(-key, kind="stable")
            rel = np.empty(geo.N)
            rel[order] = (np.arange(geo.N) + 0.5) / geo.N
            t_arr_sec = clock.inverse(f"m{i}_progress", sec.reveal)
            t_arrive = np.tile(t_arr_sec, self.n)
            t_release = clock.inverse(f"m{i}_scatter", rel)
            # ripple events (time-free markers in sections: ripple_at)
            ripples = []
            for s in project.sections:
                if "ripple_at" in s and s.get("mandala_seed", ms) == ms:
                    ripples.append(project.resolve_time(s["ripple_at"], s))
            self.m.append(dict(geo=geo, colors=colors, rho=rho, ring=ring, reveal=reveal, rel=rel,
                               t_arrive=t_arrive, t_release=t_release, ripples=ripples,
                               scale=float(self.scales[min(i, len(self.scales) - 1)]),
                               rng_flight=np.random.default_rng(seed * 977 + int(ms)).uniform(0, 1, (geo.N, 6))))

    # ---------------------------------------------------------------- camera
    def angle(self, t):
        return self.base_angle + math.radians(self.clock.get("rot_angle", t))

    def angles(self, ts):
        return self.base_angle + np.radians(self.clock.get_many("rot_angle", ts))

    def to_u(self, i, x, y, t=None, ang=None, zoom=None):
        """Mandala-local (rho units) -> frame u-coords (origin at frame centre, y down)."""
        md = self.m[i]
        if ang is None:
            ang = self.angle(t)
        if zoom is None:
            zoom = self.clock.get("zoom", t)
        k = self.radius * md["scale"] * zoom
        c, s = np.cos(ang), np.sin(ang)
        return self.center[0] + k * (c * x - s * y), self.center[1] + k * (s * x + c * y)

    # ---------------------------------------------------------------- settled grains
    def settled(self, i, t, intensity=1.0, symmetric_only=False):
        """Grains resting in mandala i at time t: (x_local, y_local, colours, weight, mask).

        symmetric_only=True ignores release (wind), for the symmetry test.
        """
        md = self.m[i]
        age = t - md["t_arrive"]
        mask = age >= 0
        if not symmetric_only:
            mask &= t < md["t_release"]
        idx = np.nonzero(mask)[0]
        geo = md["geo"]
        x, y = geo.x[idx], geo.y[idx]
        rho = md["rho"][idx]
        col = md["colors"][idx]
        w = np.ones(idx.size, np.float32)
        if not self.arrive_on_wind[min(i, len(self.arrive_on_wind) - 1)]:
            e = np.clip(age[idx] / self.settle_s, 0, 1)
            w = (e * e * (3 - 2 * e)).astype(np.float32)
            f = 1.0 + self.settle_px * (1 - e) ** 2 / np.maximum(rho, 0.05)
            x, y = x * f, y * f
        # ripple: a brightness wave through the grains + a tiny permanent outward loosening
        bright = np.ones(idx.size, np.float32)
        for tr in md["ripples"]:
            dt = t - tr
            if dt <= 0:
                continue
            front = dt * 0.45
            amp = intensity
            bright += (0.55 * amp * np.exp(-((rho - front) / 0.05) ** 2) * math.exp(-dt / 4.0)).astype(np.float32)
            loosen = 0.0035 * amp * np.clip((front - rho) / 0.15, 0, 1)
            f = 1.0 + loosen / np.maximum(rho, 0.05)
            x, y = x * f, y * f
        col = np.clip(col * bright[:, None], 0, 1)
        return x, y, col, w, idx

    def render_settled(self, ctx, i):
        x, y, col, w, idx = self.settled(i, ctx.t, ctx.intensity)
        xu, yu = self.to_u(i, x, y, ctx.t)
        px, py = ctx.u_to_px(xu, yu)
        return splat(ctx.H, ctx.W, px, py, col, w, gain=self.gain, blur_px=ctx.grain_blur)


_SYSTEMS = {}


def system(project, clock):
    key = id(project)
    if key not in _SYSTEMS:
        _SYSTEMS[key] = MandalaSystem(project, clock)
    return _SYSTEMS[key]


def render(ctx):
    sysm = system(ctx.project, ctx.clock)
    out = None
    for i in range(len(sysm.m)):
        lay = sysm.render_settled(ctx, i)
        if out is None:
            out = lay
        else:
            out = lay + out * (1 - lay[..., 3:4])
    return out
