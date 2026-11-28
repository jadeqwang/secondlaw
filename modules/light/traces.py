"""Light traces: thin glowing outlines (pale gold / cool white), drawn with skia.

`draw_lines` is the generic part (any polylines -> emission RGB with a small, soft glow; no flares).
`render` draws the mandala record:
  * mandala 1's full outline: draws itself on in the intro like a blueprint (each ring trimmed
    by a monotone fraction, centre outward), then stays for the rest of the song: the hologram.
  * residual traces: as a ring's pigment scatters, its outline brightens in proportion to the
    fraction of that ring already released (monotone: released grains never return), so a faint
    light-trace of every scattered shape stays behind. Mandala 2's outline exists only as residue.
"""
from __future__ import annotations

import numpy as np
import skia

from engine.config import hex_rgb
from engine.raster import SkCanvas, glow, emission_layer
from modules.mandala.build import system as mandala_system
from modules.mandala import geometry as G


def draw_lines(ctx, groups, width_px=1.15, glow_sigma=5.0, glow_strength=0.9, closed=False):
    """groups: list of (rgb tuple, alpha 0..1, [polylines in px coords]). Returns emission RGB."""
    cv = SkCanvas(ctx.H, ctx.W)
    c = cv.canvas
    any_drawn = False
    for rgb, alpha, polys in groups:
        if alpha <= 1e-3 or not polys:
            continue
        paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style,
                           StrokeWidth=float(width_px * ctx.px_scale),
                           Color4f=skia.Color4f(float(rgb[0]), float(rgb[1]), float(rgb[2]), float(min(1.0, alpha))))
        paint.setStrokeCap(skia.Paint.kRound_Cap)
        paint.setStrokeJoin(skia.Paint.kRound_Join)
        path = skia.Path()
        for pl in polys:
            if len(pl) >= 2:
                path.addPoly([skia.Point(float(x), float(y)) for x, y in pl], closed)
        c.drawPath(path, paint)
        any_drawn = True
    if not any_drawn:
        return np.zeros((ctx.H, ctx.W, 3), np.float32)
    img = cv.float()[..., :3]
    if glow_strength > 0:
        img = img + glow(img, glow_sigma * ctx.px_scale, glow_strength, downsample=max(2, int(4 * ctx.px_scale)))
    return img


_PREP = {}


def _prep(sysm):
    key = id(sysm)
    if key not in _PREP:
        per = []
        for i, md in enumerate(sysm.m):
            geo = md["geo"]
            ring = md["ring"]
            nring = len(G.FAMILY)
            counts = np.bincount(ring, minlength=nring).astype(float)
            order = np.argsort(md["t_release"], kind="stable")
            tr_sorted = md["t_release"][order]
            ring_sorted = ring[order]
            items = []
            for ri, k, pl in geo.outlines:
                r = np.hypot(pl[:, 0], pl[:, 1])
                is_arc = float(np.ptp(r)) < 1e-9
                items.append((ri, k, pl, is_arc))
            per.append(dict(counts=counts, tr_sorted=tr_sorted, ring_sorted=ring_sorted, items=items))
        _PREP[key] = per
    return _PREP[key]


def released_fraction(prep, t, nring):
    n = np.searchsorted(prep["tr_sorted"], t, side="right")
    rel = np.bincount(prep["ring_sorted"][:n], minlength=nring).astype(float)
    return rel / np.maximum(prep["counts"], 1)


def render(ctx):
    p, clock = ctx.project, ctx.clock
    cfg = p.module_cfg("light")
    sysm = mandala_system(p, clock)
    prep = _prep(sysm)
    t = ctx.t
    pale = hex_rgb(p.palette["light"]["pale_gold"])
    cool = hex_rgb(p.palette["light"]["cool_white"])
    # as the river draws itself, the mandala's record yields to it
    base = clock.get("light_trace", t) * clock.get("light", t) * (1 - float(cfg.get("river_yield", 0.6)) * clock.get("river", t))
    nring = len(G.FAMILY)
    gain = float(cfg.get("gain", 1.0))
    residual = float(cfg.get("residual_boost", 0.45))
    # intro draw-on window
    dsec = cfg.get("draw_on_section", "intro")
    q = 1.0
    try:
        s = p.section(dsec)
        win = (s.get("windows") or {}).get("light_trace_strength", ["start", "end"])
        t0, t1 = p.resolve_time(win[0], s), p.resolve_time(win[1], s)
        q = float(np.clip((t - t0) / max(1e-3, (t1 - t0) * 0.9), 0, 1))
    except KeyError:
        pass
    groups = []
    ang = sysm.angle(t)
    zoom = clock.get("zoom", t)
    # presence of the later mandalas (arrived, not yet released) dims the first trace inside them
    presence = 0.0
    for md in sysm.m[1:]:
        arrived = float(np.mean(md["t_arrive"] <= t))
        released = float(np.mean(md["t_release"] <= t))
        presence = max(presence, arrived - released)
    for i, md in enumerate(sysm.m):
        rf = released_fraction(prep[i], t, nring)
        if i == 0:
            # the hologram: base strength, brighter where pigment has scattered from it
            strength = base * (float(cfg.get("covered", 0.55)) + residual * rf)
            inner = np.array([f[2] for f in G.FAMILY]) <= max(sysm.scales[1:] or [0]) + 1e-6
            strength = np.where(inner, strength * (1 - float(cfg.get("inner_dim", 0.65)) * presence), strength)
        else:
            # later mandalas leave only a residue of what has scattered
            strength = float(cfg.get("residual_gain_2", 0.5)) * base * rf
        by_ring = {}
        for ri, k, pl, is_arc in prep[i]["items"]:
            a = float(strength[ri]) * gain
            if a * float(cfg.get("motif_gain", 0.6)) <= 1e-3:
                continue
            if i == 0 and q < 1.0:
                # ring ri starts drawing when q reaches 0.9*ri/nring and takes 0.4 of the window
                f = float(np.clip((q * 1.3 - 0.9 * ri / nring) / 0.4, 0, 1))
                if f <= 0:
                    continue
                m = max(2, int(round(len(pl) * f)))
                pl = pl[:m]
            xu, yu = sysm.to_u(i, pl[:, 0], pl[:, 1], ang=ang, zoom=zoom)
            px, py = ctx.u_to_px(xu, yu)
            col = pale if is_arc else cool
            if not is_arc:
                a *= float(cfg.get("motif_gain", 0.6))
            by_ring.setdefault((round(a, 3), col), []).append(np.stack([px, py], 1))
        for (a, col), polys in by_ring.items():
            groups.append((col, a, polys))
    if not groups:
        return np.zeros((ctx.H, ctx.W, 4), np.float32)
    img = draw_lines(ctx, groups, width_px=float(cfg.get("width_px", 1.1)),
                     glow_sigma=float(cfg.get("glow_sigma", 5.0)), glow_strength=float(cfg.get("glow", 0.8)))
    return emission_layer(img)
