"""Karaoke lyrics layer.

Everything is a pure function of the lyric clock tl = t - lyric_offset_ms / 1000, the timing files
and config, so the layer can be re-rendered alone (the offset never touches the background layers).

Behaviour (brief, "Karaoke behavior"):
  * two lines, lower-middle third: current line on top, next line below at 55% opacity
  * unsung: cool white #E8F1FF at 80%; sung: pale gold #F3E3B0 + faint glow, swept left -> right
    through each word, interpolated over that word's start..end (held notes fill slowly)
  * lead-in: a line is visible >= 1.5 s before its first word (as the "next" line, or for the first
    line after a break from the countdown start), or from the previous line's end if sooner
  * countdown: 4 dots from sections.yaml `countdowns`, going out one per beat, the last on the
    first word's downbeat; each leaves a faint light ring
  * line exit: the finished line comes loose as pigment grains (per-pixel dissolve + a quick drift,
    ~0.6 s) and leaves a faint light-trace of its glyph outlines (~1 s), rising out of the way
  * section label: small caps top-left, ~40% opacity, 2 s at each section start
  * instrumental: centred label + a progress line that fills until the next countdown starts
  * soft dark halo behind text; everything inside the 90% title-safe area
"""
from __future__ import annotations

import math

import cv2
import numpy as np
import skia
import uharfbuzz as hb

from engine.config import hex_rgb
from engine.raster import splat


def ss(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class Shaper:
    def __init__(self, path):
        blob = hb.Blob.from_file_path(str(path))
        self.face = hb.Face(blob)
        self.hbfont = hb.Font(self.face)
        self.upem = self.face.upem
        self.tf = skia.Typeface.MakeFromFile(str(path))
        self._cache = {}

    def shape(self, text, size, tracking=0.0):
        key = (text, round(size, 3), tracking)
        if key in self._cache:
            return self._cache[key]
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hbfont, buf, {"kern": True, "liga": True})
        sc = size / self.upem
        x = 0.0
        gl, pos, clus, adv = [], [], [], []
        for info, gp in zip(buf.glyph_infos, buf.glyph_positions):
            gl.append(info.codepoint)
            pos.append((x + gp.x_offset * sc, -gp.y_offset * sc))
            clus.append(info.cluster)
            a = gp.x_advance * sc + tracking * size
            adv.append(a)
            x += a
        font = skia.Font(self.tf, size)
        font.setSubpixel(True)
        font.setEdging(skia.Font.Edging.kAntiAlias)
        font.setHinting(skia.FontHinting.kNone)
        res = dict(glyphs=gl, pos=np.array(pos, float), cluster=np.array(clus), adv=np.array(adv),
                   width=x - tracking * size, font=font, text=text)
        self._cache[key] = res
        return res

    def blob(self, sh, x0, y0):
        b = skia.TextBlobBuilder()
        b.allocRunPos(sh["font"], sh["glyphs"], [skia.Point(float(x0 + px), float(y0 + py)) for px, py in sh["pos"]])
        return b.make()

    def word_spans(self, sh):
        """[(left, right)] x-extent of each whitespace-separated word, from glyph clusters."""
        text = sh["text"]
        spans, i = [], 0
        for w in text.split(" "):
            if not w:
                i += 1
                continue
            a, b = i, i + len(w)
            sel = np.nonzero((sh["cluster"] >= a) & (sh["cluster"] < b))[0]
            left = sh["pos"][sel[0], 0]
            right = sh["pos"][sel[-1], 0] + sh["adv"][sel[-1]]
            spans.append((float(left), float(right)))
            i = b + 1
        return spans


class Lyrics:
    def __init__(self, project):
        self.p = project
        c = project.module_cfg("lyrics")
        self.c = c
        self.shaper = Shaper(project.path(c.get("font", "style/fonts/SourceSerif4-Semibold.otf")))
        self.offset = float(project.cfg.get("lyric_offset_ms", 0)) / 1000.0
        pal = project.palette
        self.cool = np.array(hex_rgb(pal["lyrics"]["unsung"]), np.float32)
        self.gold = np.array(hex_rgb(pal["lyrics"]["sung"]), np.float32)
        self.ground = np.array(hex_rgb(pal["ground"]["warm_black"]), np.float32)
        self.unsung_op = float(pal["lyrics"].get("unsung_opacity", 0.8))
        self.next_op = float(pal["lyrics"].get("next_line_opacity", 0.55))
        self.label_op = float(pal["lyrics"].get("label_opacity", 0.4))
        self.lines = project.lines
        self.cd = {int(cd["before_line"]): cd for cd in project.sections_doc.get("countdowns") or []}
        self._schedule()
        self._line_cache = {}

    # ------------------------------------------------------------ schedule
    def _schedule(self):
        c = self.c
        gap_break = float(c.get("group_break_s", 6.0))
        lead = float(c.get("lead_in_s", 1.5))
        S = []
        for i, L in enumerate(self.lines):
            prev = self.lines[i - 1] if i else None
            first = (prev is None) or (L["line"] in self.cd) or (L["start"] - prev["end"] > gap_break)
            if first:
                if L["line"] in self.cd:
                    appear = float(self.cd[L["line"]]["start"]) - 0.35
                else:
                    appear = L["start"] - max(lead + 0.5, 2.0)
                if prev is not None:
                    appear = max(appear, prev["end"] + 1.2)
                appear = min(appear, L["start"] - lead)
                promote = appear
            else:
                # promote just after the previous line ends; the scroll must finish before the
                # first word, so short gaps get a quicker scroll (never slower than slide_s)
                avail = L["start"] - prev["end"]
                promote = prev["end"] + min(0.12, 0.2 * max(avail, 0.0))
                slide_i = float(np.clip(L["start"] - promote - 0.06, 0.16, float(c.get("slide_s", 0.45))))
            S.append(dict(first=first, appear=appear if first else None, promote=promote,
                          slide=float(c.get("slide_s", 0.45)) if first else slide_i))
        for i, s in enumerate(S):
            nxt = S[i + 1] if i + 1 < len(S) else None
            if nxt is not None and not nxt["first"]:
                s["exit"] = nxt["promote"]
                s["exit_slide"] = nxt["slide"]
                nxt["as_next_from"] = s["promote"]
            else:
                s["exit"] = self.lines[i]["end"] + float(c.get("last_line_linger_s", 0.6))
        self.S = S

    # ------------------------------------------------------------ geometry
    def metrics(self, ctx):
        c = self.c
        cap = float(c.get("cap_px", 74)) * ctx.px_scale
        capr = self.shaper.tf.getUnitsPerEm()
        font = skia.Font(self.shaper.tf, 100)
        cap_ratio = font.getMetrics().fCapHeight / 100.0
        size = cap / cap_ratio
        safe_w = ctx.W * float(c.get("safe", 0.9)) * 0.97
        widest = max(self.shaper.shape(L["text"], size)["width"] for L in self.lines)
        if widest > safe_w:  # one global size for the whole song (resolution/aspect independence)
            size *= safe_w / widest
            cap = size * cap_ratio
        top = float(c.get("top_line_y", 0.705)) * ctx.H
        gap = float(c.get("line_gap_caps", 1.75)) * cap
        _ = capr
        return dict(cap=cap, size=size, y_top=top + cap / 2, y_bot=top + cap / 2 + gap)

    def lyric_time(self, t):
        return t - self.offset

    # ------------------------------------------------------------ drawing helpers
    def _line_raster(self, li, size, frac_y):
        """Alpha mask of line li's glyphs (bbox canvas), baseline at y=pad+asc+frac_y."""
        key = (li, round(size, 3), round(frac_y, 3))
        if key in self._line_cache:
            return self._line_cache[key]
        sh = self.shaper.shape(self.lines[li]["text"], size)
        pad = int(size * 0.6)
        asc = int(size * 1.0)
        Wb = int(sh["width"]) + 2 * pad
        Hb = asc + int(size * 0.35) + 2 * pad
        buf = np.zeros((Hb, Wb, 4), np.uint8)
        surf = skia.Surface(buf)
        cv = surf.getCanvas()
        paint = skia.Paint(AntiAlias=True, Color=skia.ColorWHITE)
        cv.drawTextBlob(self.shaper.blob(sh, pad, pad + asc + frac_y), 0, 0, paint)
        fill = buf[..., 3].astype(np.float32) / 255.0
        buf2 = np.zeros_like(buf)
        surf2 = skia.Surface(buf2)
        sp = skia.Paint(AntiAlias=True, Color=skia.ColorWHITE, Style=skia.Paint.kStroke_Style,
                        StrokeWidth=max(1.0, size / 110.0))
        surf2.getCanvas().drawTextBlob(self.shaper.blob(sh, pad, pad + asc + frac_y), 0, 0, sp)
        stroke = buf2[..., 3].astype(np.float32) / 255.0
        res = dict(fill=fill, stroke=stroke, pad=pad, asc=asc, sh=sh, spans=self.shaper.word_spans(sh))
        if len(self._line_cache) > 64:
            self._line_cache.clear()
        self._line_cache[key] = res
        return res

    def _dissolve_noise(self, li, shape):
        rng = np.random.default_rng(int(self.p.cfg.get("seed", 0)) * 131 + li)
        h, w = shape
        n = rng.uniform(0, 1, (h // 2 + 2, w // 2 + 2)).astype(np.float32)
        n = cv2.resize(n, (n.shape[1] * 2, n.shape[0] * 2), interpolation=cv2.INTER_NEAREST)[:h, :w]
        return n

    @staticmethod
    def _over(dst, rgb, a, x0, y0):
        """Composite colour `rgb` with alpha map `a` (h,w) over premult dst at (x0, y0)."""
        H, W = dst.shape[:2]
        h, w = a.shape
        xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
        if xb <= xa or yb <= ya:
            return
        aa = a[ya - y0:yb - y0, xa - x0:xb - x0][..., None]
        reg = dst[ya:yb, xa:xb]
        if np.ndim(rgb) == 1:
            src = np.asarray(rgb, np.float32)[None, None, :] * aa
        else:
            src = rgb[ya - y0:yb - y0, xa - x0:xb - x0] * aa
        reg[..., :3] = src + reg[..., :3] * (1 - aa)
        reg[..., 3:4] = aa + reg[..., 3:4] * (1 - aa)

    @staticmethod
    def _add(dst, rgb, a, x0, y0):
        H, W = dst.shape[:2]
        h, w = a.shape
        xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
        if xb <= xa or yb <= ya:
            return
        aa = a[ya - y0:yb - y0, xa - x0:xb - x0][..., None]
        reg = dst[ya:yb, xa:xb]
        reg[..., :3] = np.minimum(1.0, reg[..., :3] + np.asarray(rgb, np.float32) * aa)
        reg[..., 3:4] = np.maximum(reg[..., 3:4], np.minimum(1.0, aa))

    def sweep_x(self, li, tl, spans):
        """Sung boundary (px from line origin)."""
        words = self.lines[li]["words"]
        X = spans[0][0] - 1.0
        for (l, r), w in zip(spans, words):
            if tl < w["start"]:
                break
            f = (tl - w["start"]) / max(1e-3, w["end"] - w["start"])
            X = l + min(1.0, f) * (r - l)
            if f < 1:
                break
        return X

    # ------------------------------------------------------------ one line
    def draw_line(self, out, ctx, M, li, y_base, opacity, tl, exit_s=None, halo=True):
        size, cap = M["size"], M["cap"]
        y0f = y_base
        iy = int(math.floor(y0f))
        R = self._line_raster(li, size, y0f - iy)
        pad, asc, sh = R["pad"], R["asc"], R["sh"]
        x_line = int(round(ctx.W / 2 - sh["width"] / 2))
        ox, oy = x_line - pad, iy - pad - asc
        fill = R["fill"]
        hb_, wb = fill.shape
        dis = None
        if exit_s is not None:
            d = min(1.0, exit_s / float(self.c.get("exit_s", 0.6)))
            noise = self._dissolve_noise(li, fill.shape)
            dis = (noise >= d).astype(np.float32)
            fill = fill * dis
        if halo and opacity > 0:
            hal = cv2.GaussianBlur(R["fill"], (0, 0), 0.30 * cap)
            hal = np.clip(hal * 2.2, 0, 1) * float(self.c.get("halo_alpha", 0.62)) * opacity
            if exit_s is not None:
                hal *= max(0.0, 1.0 - exit_s / 0.35)
            self._over(out, self.ground * 0.5, hal, ox, oy)
        if opacity <= 0:
            return
        # sweep mask
        xs = np.arange(wb, dtype=np.float32) - pad
        X = self.sweep_x(li, tl, R["spans"]) if exit_s is None else 1e9
        edge = max(1.0, 0.07 * cap)
        sung = np.clip((X - xs) / edge + 0.5, 0, 1)[None, :]
        un_a = fill * (1 - sung) * self.unsung_op * opacity
        su_a = fill * sung * opacity
        self._over(out, self.cool, un_a, ox, oy)
        self._over(out, self.gold, su_a, ox, oy)
        if exit_s is None and X > xs[0]:
            gl = cv2.GaussianBlur(su_a, (0, 0), 0.12 * cap) * float(self.c.get("glow", 0.35))
            self._add(out, self.gold, gl, ox, oy)
            # the light front sweeping through the active word
            words = self.lines[li]["words"]
            active = any(w["start"] <= tl < w["end"] for w in words)
            if active:
                front = np.exp(-((xs - X) / (0.12 * cap)) ** 2)[None, :] * R["fill"] * 0.22 * opacity
                self._add(out, np.array([1.0, 0.97, 0.88], np.float32), front, ox, oy)
        return R, ox, oy

    def exit_effects(self, out, ctx, M, li, y_base, tl, es):
        """Grains drifting off and a fading glyph light-trace for an exiting line."""
        size = M["size"]
        iy = int(math.floor(y_base))
        R = self._line_raster(li, size, y_base - iy)
        pad, asc, sh = R["pad"], R["asc"], R["sh"]
        ox = int(round(ctx.W / 2 - sh["width"] / 2)) - pad
        oy = iy - pad - asc
        T = float(self.c.get("exit_s", 0.6))
        # trace (~1 s)
        tr_a = float(self.c.get("trace_alpha", 0.28)) * max(0.0, 1.0 - es / float(self.c.get("trace_s", 1.0)))
        if tr_a > 0:
            self._add(out, self.gold, R["stroke"] * tr_a, ox, oy)
        # grains: pixels released as the dissolve front passes them, drifting right/up, fading
        if es < T + 0.6:
            key = ("grains", li, round(size, 2))
            if key not in self._line_cache:
                rng = np.random.default_rng(int(self.p.cfg.get("seed", 0)) * 733 + li)
                f0 = self._line_raster(li, size, 0.0)
                ys, xs = np.nonzero(f0["fill"] > 0.5)
                k = rng.choice(xs.size, size=min(xs.size, int(self.c.get("exit_grains", 2600))), replace=False)
                noise = self._dissolve_noise(li, f0["fill"].shape)
                self._line_cache[key] = (xs[k].astype(np.float32), ys[k].astype(np.float32),
                                         noise[ys[k], xs[k]], rng.uniform(0, 1, (k.size, 3)))
            gx, gy, gn, gr = self._line_cache[key]
            s = es - gn * T
            ok = s >= 0
            s = s[ok]
            cap = M["cap"]
            vx = (0.25 + 0.6 * gr[ok, 0]) * cap * 1.6
            vy = -(0.15 + 0.5 * gr[ok, 1]) * cap * 1.0
            px = ox + gx[ok] + vx * s + 0.08 * cap * np.sin(6 * s + 6.28 * gr[ok, 2])
            py = oy + gy[ok] + (y_base - iy) + vy * s
            w = np.clip(1 - s / 0.6, 0, 1) ** 1.5 * 0.7
            col = np.tile(self.gold, (px.size, 1))
            lay = splat(ctx.H, ctx.W, px, py, col, w.astype(np.float32), gain=2.0)
            out[...] = lay + out * (1 - lay[..., 3:4])

    def small_caps(self, out, ctx, text, cx, cy, cap_px, opacity, rgb, align="left", tracking=0.14):
        size_ratio = skia.Font(self.shaper.tf, 100).getMetrics().fCapHeight / 100.0
        size = cap_px / size_ratio
        sh = self.shaper.shape(text.upper(), size, tracking)
        pad = int(size * 0.5)
        Wb, Hb = int(sh["width"]) + 2 * pad, int(size * 1.6) + 2 * pad
        buf = np.zeros((Hb, Wb, 4), np.uint8)
        surf = skia.Surface(buf)
        iy = int(math.floor(cy + cap_px / 2))
        base = pad + int(size)
        surf.getCanvas().drawTextBlob(self.shaper.blob(sh, pad, base + (cy + cap_px / 2 - iy)), 0, 0,
                                      skia.Paint(AntiAlias=True, Color=skia.ColorWHITE))
        a = buf[..., 3].astype(np.float32) / 255.0
        x0 = int(round(cx - (sh["width"] / 2 if align == "center" else 0))) - pad
        y0 = iy - base
        hal = np.clip(cv2.GaussianBlur(a, (0, 0), 0.5 * cap_px) * 2, 0, 1) * 0.45 * min(1.0, opacity * 2)
        self._over(out, self.ground * 0.5, hal, x0, y0)
        self._over(out, rgb, a * opacity, x0, y0)
        return sh["width"]

    # ------------------------------------------------------------ frame
    def render(self, ctx):
        out = np.zeros((ctx.H, ctx.W, 4), np.float32)
        tl = self.lyric_time(ctx.t)
        M = self.metrics(ctx)
        c = self.c
        cap = M["cap"]
        slide = float(c.get("slide_s", 0.45))
        rise = float(c.get("exit_rise_caps", 0.75)) * cap
        exit_T = max(float(c.get("exit_s", 0.6)) + 0.6, float(c.get("trace_s", 1.0)))
        draws = []  # (li, y, opacity, exit_s)
        any_vis = 0.0
        for li, s in enumerate(self.S):
            L = self.lines[li]
            if s["first"]:
                if tl < s["appear"]:
                    continue
                op_top = ss((tl - s["appear"]) / 0.4)
                y = M["y_top"]
            else:
                a0 = s.get("as_next_from")
                if tl < a0:
                    continue
                if tl < s["promote"]:
                    # in the "next" slot: fade/rise in after the previous line was promoted
                    k = ss((tl - a0 - 0.15) / 0.45)
                    y = M["y_bot"] + (1 - k) * 0.25 * cap
                    draws.append((li, y, self.next_op * k, None))
                    any_vis = max(any_vis, k)
                    continue
                k = ss((tl - s["promote"]) / s["slide"])
                y = M["y_bot"] + (M["y_top"] - M["y_bot"]) * k
                op_top = self.next_op + (1 - self.next_op) * k
            if tl < s["exit"]:
                draws.append((li, y, op_top, None))
                any_vis = max(any_vis, op_top)
            elif tl < s["exit"] + exit_T:
                es = tl - s["exit"]
                # scroll up in lockstep with the incoming line (never overlapping it), then drift
                y = (M["y_top"] - (M["y_bot"] - M["y_top"]) * ss(es / s.get("exit_slide", slide))
                     - 0.25 * rise * ss(es / 1.2))
                draws.append((li, y, 1.0, es))
        # band halo: a soft darkening across the lyric band whenever lyrics are on screen
        if any_vis > 0:
            band = self._band(ctx, M) * float(c.get("band_alpha", 0.30)) * any_vis
            self._over(out, self.ground * 0.5, band, 0, 0)
        for li, y, op, es in draws:
            if es is not None:
                if es < float(c.get("exit_s", 0.6)):
                    self.draw_line(out, ctx, M, li, y, 1.0, tl, exit_s=es, halo=False)
                self.exit_effects(out, ctx, M, li, y, tl, es)
        for li, y, op, es in draws:
            if es is None:
                self.draw_line(out, ctx, M, li, y, op, tl)
        self.countdown(out, ctx, M, tl)
        self.labels(out, ctx, M, tl)
        return out

    _band_cache = {}

    def _band(self, ctx, M):
        key = (ctx.W, ctx.H, round(M["y_top"], 2))
        if key not in self._band_cache:
            yy, xx = np.mgrid[0:ctx.H, 0:ctx.W].astype(np.float32)
            cy = (M["y_top"] + M["y_bot"]) / 2 - M["cap"] * 0.4
            ry = (M["y_bot"] - M["y_top"]) * 1.25 + M["cap"]
            rx = ctx.W * 0.55
            d = ((xx - ctx.W / 2) / rx) ** 2 + ((yy - cy) / ry) ** 2
            self._band_cache[key] = np.exp(-d * 1.6).astype(np.float32)
        return self._band_cache[key]

    def countdown(self, out, ctx, M, tl):
        cap = M["cap"]
        for line_no, cd in self.cd.items():
            dots = [float(d) for d in cd["dots"]]
            end = float(cd["end"])
            shift = end - dots[-1]                # one beat: dot k goes out a beat after its tick
            outs = [d + shift for d in dots]
            t_in = dots[0] - 0.35
            if not (t_in <= tl < outs[-1] + 0.6):
                continue
            fade_in = ss((tl - t_in) / 0.35)
            r = 0.10 * cap
            spacing = 0.62 * cap
            cy = M["y_top"] - cap - 0.95 * cap
            cx0 = ctx.W / 2 - 1.5 * spacing
            size = int(4 * r + 8)
            for k, to in enumerate(outs):
                cx = cx0 + k * spacing
                on = 1.0 - ss((tl - to) / 0.12)
                ring = max(0.0, 1.0 - max(0.0, tl - to) / 0.6) if tl >= to else 0.0
                buf = np.zeros((size * 2, size * 2, 4), np.uint8)
                surf = skia.Surface(buf)
                cvs = surf.getCanvas()
                fx, fy = cx - math.floor(cx), cy - math.floor(cy)
                if on > 0:
                    cvs.drawCircle(size + fx, size + fy, r, skia.Paint(AntiAlias=True, Color=skia.ColorWHITE))
                fa = buf[..., 3].astype(np.float32) / 255.0 * on * fade_in * 0.9
                buf[:] = 0
                if ring > 0:
                    cvs.drawCircle(size + fx, size + fy, r * 1.25,
                                   skia.Paint(AntiAlias=True, Color=skia.ColorWHITE, Style=skia.Paint.kStroke_Style,
                                              StrokeWidth=max(1.0, 0.012 * cap)))
                ra = buf[..., 3].astype(np.float32) / 255.0 * ring * 0.35
                x0, y0 = int(math.floor(cx)) - size, int(math.floor(cy)) - size
                if fa.any():
                    self._over(out, self.ground * 0.5, np.clip(cv2.GaussianBlur(fa, (0, 0), r) * 1.5, 0, 1) * 0.5, x0, y0)
                    self._over(out, self.gold, fa, x0, y0)
                if ra.any():
                    self._add(out, self.gold, ra, x0, y0)

    def labels(self, out, ctx, M, tl):
        c = self.c
        cap_l = float(c.get("label_cap_px", 22)) * ctx.px_scale
        safe = (1 - float(c.get("safe", 0.9))) / 2
        lx, ly = ctx.W * safe + 4 * ctx.px_scale, ctx.H * safe + cap_l
        inst = set(c.get("instrumental_sections", ["instrumental"]))
        hold = float(c.get("label_s", 2.0))
        for s in self.p.sections:
            if not s.get("label") or s["name"] in inst:
                continue
            t0 = float(s["start"])
            if t0 - 0.0 <= tl < t0 + hold + 0.6:
                op = ss((tl - t0) / 0.4) * (1 - ss((tl - t0 - hold) / 0.6)) * self.label_op
                self.small_caps(out, ctx, s["label"], lx, ly, cap_l, op, self.cool)
        # instrumental: centred label + progress line until the next countdown starts
        for s in self.p.sections:
            if s["name"] not in inst:
                continue
            t0 = float(s["start"]) + float(c.get("instrumental_delay_s", 1.2))
            nxt = [float(cd["start"]) for cd in self.p.sections_doc.get("countdowns") or [] if float(cd["start"]) >= s["start"]]
            t1 = min(nxt) if nxt else float(s["end"])
            if not (t0 <= tl < t1 + 0.6):
                continue
            op = ss((tl - t0) / 0.8) * (1 - ss((tl - t1) / 0.6))
            frac = float(np.clip((tl - t0) / max(1e-3, t1 - t0), 0, 1))
            cy = M["y_top"] - M["cap"] * 0.3
            capi = float(c.get("instrumental_cap_px", 30)) * ctx.px_scale
            self.small_caps(out, ctx, "instrumental", ctx.W / 2, cy, capi, 0.55 * op, self.cool,
                            align="center", tracking=0.22)
            lw = ctx.W * 0.26
            y = int(round(cy + capi * 1.6))
            x0 = int(round(ctx.W / 2 - lw / 2))
            th = max(1, int(round(2 * ctx.px_scale)))
            track = np.full((th, int(lw)), 0.16 * op, np.float32)
            self._over(out, self.cool, track, x0, y)
            fw = int(lw * frac)
            if fw > 0:
                fill = np.full((th, fw), 0.8 * op, np.float32)
                self._over(out, self.gold, fill, x0, y)
                g = np.zeros((th + 16, fw + 16), np.float32)
                g[8:8 + th, 8:8 + fw] = 0.5 * op
                self._add(out, self.gold, cv2.GaussianBlur(g, (0, 0), 3 * ctx.px_scale), x0 - 8, y - 8)


_INST = {}


def render(ctx):
    key = id(ctx.project)
    if key not in _INST:
        _INST[key] = Lyrics(ctx.project)
    return _INST[key].render(ctx)
