"""Braided river drawn in light, like a survey chart. Forward only.

River progress q(t) is a monotone eased track (gap 0 -> 0.4, outro 0.4 -> 1.0, reaching 1.0 at the
outro's second line, then holding). Channel j is *born* at q = b_j, its head runs downstream
(left -> right) over the next `draw_q` of progress, it stays active for `life_q`, then runs dry: it
dims to a faint residual line (the record) and is never re-activated. Each channel has its own seeded
course, so the flow always takes a new path, never an old one.

Flow motes move downstream along active channels with a river-clock tau(t) = integral of flow
speed (monotone); the speed eases to ~0 from `hold_still_from` (the near-silent "Never travels back").
In the ending, channels fade one by one, oldest first, as the `light` track runs 1 -> 0.
"""
from __future__ import annotations

import math

import numpy as np

from engine.config import hex_rgb
from engine.clock import GRID_HZ
from engine.raster import emission_layer
from modules.light.traces import draw_lines

_CACHE = {}


def _setup(p, clock):
    key = id(p)
    if key in _CACHE:
        return _CACHE[key]
    cfg = p.module_cfg("river")
    seed = int(p.cfg.get("seed", 0)) + 77
    rng = np.random.default_rng(seed)
    n = int(cfg.get("n_channels", 9))
    ch = []
    for j in range(n):
        f = rng.uniform(1.2, 3.6, 4)
        ph = rng.uniform(0, 2 * math.pi, 4)
        a = rng.uniform(0.02, 0.07, 4) / np.arange(1, 5) ** 0.6
        ch.append(dict(f=f, ph=ph, a=a, bw=rng.uniform(0.005, 0.014), bph=rng.uniform(0, 6.28),
                       motes=rng.uniform(0, 1, int(cfg.get("motes_per_channel", 7)))))
    # river clock: flow speed 1, easing to `still_speed` from hold_still_from
    speed = np.ones(clock.n)
    for s in p.sections:
        if "hold_still_from" in s:
            th = p.resolve_time(s["hold_still_from"], s)
            x = np.clip((clock.grid - th + 0.6) / 1.2, 0, 1)
            speed = 1.0 - (1.0 - float(cfg.get("still_speed", 0.06))) * x * x * (3 - 2 * x)
    for s in p.sections:
        if "flow_resume_at" in s:  # the surge: motes flow again (still forward)
            tr = p.resolve_time(s["flow_resume_at"], s)
            x = np.clip((clock.grid - tr) / 1.5, 0, 1)
            speed = speed + (float(cfg.get("resume_speed", 0.6)) - speed) * x * x * (3 - 2 * x) * (clock.grid >= tr)
    tau = np.concatenate([[0.0], np.cumsum(speed[:-1] / GRID_HZ)])
    _CACHE[key] = dict(ch=ch, tau=tau, n=n)
    return _CACHE[key]


def render(ctx):
    p, clock = ctx.project, ctx.clock
    cfg = p.module_cfg("river")
    S = _setup(p, clock)
    t = ctx.t
    q = clock.get("river", t)
    light = clock.get("light", t)
    if q <= 1e-4:
        return np.zeros((ctx.H, ctx.W, 4), np.float32)
    pale = hex_rgb(p.palette["light"]["pale_gold"])
    cool = hex_rgb(p.palette["light"]["cool_white"])
    n = S["n"]
    draw_q = float(cfg.get("draw_q", 0.14))
    life_q = float(cfg.get("life_q", 0.34))
    dry_q = float(cfg.get("dry_q", 0.10))
    residual = float(cfg.get("residual", 0.16))
    yc = float(cfg.get("center_y", -0.11))
    amp = float(cfg.get("amplitude", 1.0))
    x0, x1 = -ctx.half_w_u - 0.04, ctx.half_w_u + 0.04
    xs = np.linspace(x0, x1, int(220 * ctx.W / ctx.H) + 2)
    valley = yc + 0.045 * np.sin(1.1 * xs + 0.7) + 0.02 * np.sin(2.7 * xs + 2.0)
    tau = float(np.interp(t, clock.grid, S["tau"]))
    groups = []
    motes = []
    ending_e = 1.0 - light  # 0 -> 1 across the ending
    for j, c in enumerate(S["ch"]):
        b = 0.015 + j * (0.86 / max(1, n - 1)) * 0.95
        if q <= b:
            continue
        head = float(np.clip((q - b) / draw_q, 0, 1))
        head = head * head * (3 - 2 * head)
        dry = float(np.clip((q - b - life_q) / dry_q, 0, 1))
        bright = 1.0 - (1.0 - residual) * dry
        # ending: oldest first
        fade_j = float(np.clip((ending_e * (n + 1.5) - j) / 1.5, 0, 1))
        bright *= (1.0 - fade_j)
        if bright <= 1e-3:
            continue
        y = valley + amp * sum(c["a"][k] * np.sin(c["f"][k] * xs + c["ph"][k]) for k in range(4))
        m = max(2, int(round(len(xs) * head)))
        X, Y = xs[:m], y[:m]
        px, py = ctx.u_to_px(X, Y)
        groups.append((pale, float(cfg.get("line_alpha", 0.6)) * bright, [np.stack([px, py], 1)]))
        if dry < 1.0:
            bw = c["bw"] * (0.7 + 0.5 * np.sin(2.1 * X + c["bph"]) ** 2) * (1 - dry)
            for sgn in (-1, 1):
                bx, by = ctx.u_to_px(X, Y + sgn * bw)
                groups.append((cool, float(cfg.get("bank_alpha", 0.2)) * bright, [np.stack([bx, by], 1)]))
            # flow motes along the drawn part of active channels
            for mph in c["motes"]:
                fx = (mph + 0.045 * tau) % 1.0
                if fx * (len(xs) - 1) >= m - 1:
                    continue
                xm = x0 + fx * (x1 - x0)
                ym = float(np.interp(xm, X, Y))
                pxm, pym = ctx.u_to_px(np.array([xm - 0.012, xm]), np.array([ym, ym]))
                motes.append(np.stack([pxm, pym], 1))
        if motes and dry < 1.0:
            groups.append((pale, 0.9 * bright * (1 - dry), motes))
            motes = []
    # survey-plate graticule: faint ticks that appear with the river
    tick_a = float(cfg.get("tick_alpha", 0.045)) * min(1.0, q / 0.15) * light
    if tick_a > 1e-3:
        ticks = []
        sp = 0.14
        for gx in np.arange(-math.floor(ctx.half_w_u / sp) * sp, ctx.half_w_u, sp):
            for gy in np.arange(-math.floor((ctx.half_h_u - 0.10) / sp) * sp, float(cfg.get("ticks_max_y", 0.12)), sp):
                cx, cy = ctx.u_to_px(np.array([gx]), np.array([gy]))
                d = 0.006 * ctx.u
                ticks.append(np.array([[cx[0] - d, cy[0]], [cx[0] + d, cy[0]]]))
                ticks.append(np.array([[cx[0], cy[0] - d], [cx[0], cy[0] + d]]))
        groups.insert(0, (cool, tick_a, ticks))
    img = draw_lines(ctx, groups, width_px=float(cfg.get("width_px", 1.25)),
                     glow_sigma=float(cfg.get("glow_sigma", 5.0)), glow_strength=float(cfg.get("glow", 0.8)))
    return emission_layer(img)
