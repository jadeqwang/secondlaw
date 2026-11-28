"""Compositor: reads the layer stack (config, fallback sections.yaml) plus footage hooks and blends.

Layers are premultiplied RGBA float32. Blend modes: normal, screen, add, multiply; per-layer opacity.
`intensity` (config x section track) scales the opacity of layers with intensity_weight > 0
(opacity *= intensity ** intensity_weight), so the karaoke background runs at ~60%.

Frame pipeline (identical for single stills, the layers pass and the composite pass):
    base  = blend(layers below 'lyrics') -> saturation curve -> quantise to uint8   (cacheable)
    final = blend(base, lyrics and anything above) -> grade (vignette, film grain, fade) -> uint8
Splitting at the lyrics layer is what lets lyric_offset_ms be changed without re-rendering the
background: the composite pass reads `base` from the lossless cache and re-renders only the top.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import math
import subprocess

import numpy as np

from engine.clock import Clock
from engine.context import Ctx
from style import grade as GR

MODULES = {
    "background": "modules.background.ground",
    "mandala": "modules.mandala.build",
    "particles": "modules.particles.wind",
    "light": "modules.light.traces",
    "river": "modules.river.channels",
    "lyrics": "modules.lyrics.karaoke",
}
DEFAULT_INTENSITY_WEIGHT = {"background": 0.0, "lyrics": 0.0, "light": 0.5, "river": 0.5}


# ----------------------------------------------------------------------------- blending
def blend(dst, src, mode="normal", opacity=1.0):
    """Premultiplied RGBA blend of src onto dst (float32 HxWx4). Updates dst in place and returns it.

    normal:   out = s + d * (1 - a_s)          (all four channels)
    screen:   out = s + d * (1 - s)            (per channel; alpha gets the normal-over result)
    add:      out = min(1, s + d)
    multiply: out = s*d + s*(1 - a_d) + d*(1 - a_s)
    """
    if opacity <= 0:
        return dst
    s = src if opacity >= 1 else src * np.float32(opacity)
    if mode == "normal":
        dst *= (1.0 - s[..., 3:4])
        dst += s
    elif mode == "screen":
        dst *= (1.0 - s)
        dst += s
    elif mode == "add":
        dst += s
        np.minimum(dst, 1.0, out=dst)
    elif mode == "multiply":
        sa, da = s[..., 3:4], dst[..., 3:4].copy()
        rgb = s[..., :3] * dst[..., :3] + s[..., :3] * (1 - da) + dst[..., :3] * (1 - sa)
        dst[..., 3:4] = sa + da * (1 - sa)
        dst[..., :3] = rgb
    else:
        raise ValueError(f"unknown blend mode {mode!r}")
    return dst


# ----------------------------------------------------------------------------- footage hooks
class Footage:
    """External video or image placed in the stack. Frames are decoded with ffmpeg at time t.

    Source frame index n = floor((t - in) * src_fps) (+ src_start); decoding streams sequential
    frames and re-seeks (accurate -ss) otherwise, so a frame is the same either way.

    Optional placement and masking (all resolution independent, computed once per hook):
      hold_last: true               after the clip's last frame, keep showing that frame until `out`
      scale: 1.2                    zoom after the fit (centre crop)
      offset: [dx, dy]              shift in frame fractions (+x right, +y down); uncovered area is transparent
      mask:
        band: [0.62, 0.97]          horizontal band (fractions of H) where alpha -> band_floor
        band_feather: 0.06          smoothstep ramp outside the band (fraction of H)
        band_floor: 0.0
        radial: {center: [0.5, 0.4], r: [0.3, 0.8], floor: 0.0, invert: false}
                                    centre in frame fractions, radii in u = min(W, H): weight 1 inside r0,
                                    floor beyond r1 (invert: floor inside r0, 1 beyond r1)
      filter: lanczos               ffmpeg scaler for the fit (default bicubic)

    Still images only - slow forward drift so a whole-song plate never looks frozen:
      drift:
        from: "section:intro"       drift times (refs); u = clip((t - from) / (to - from), 0, 1), linear
        to: "fade_black:ending"     (defaults: hook in / out)
        scale: [1.06, 1.16]         zoom at u=0 -> u=1 (about the frame centre; must stay >= 1)
        pan: [[-0.02, 0.0], [0.02, -0.012]]   view-centre offset at u=0 -> u=1 (fractions of the image)
      The image is fitted once (crop to the frame aspect, `filter` upscale) at the largest zoom, then
      each frame is a Lanczos affine resample of it: a pure function of t, monotonic (zoom and pan never
      reverse), and checked at load so the image always covers the frame (edges never show).
    """
    IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".exr"}

    def __init__(self, project, hook, W, H):
        self.p, self.h, self.W, self.H = project, hook, W, H
        self.path = project.path(hook["path"])
        self.t_in = project.resolve_time(hook.get("in", 0.0))
        self.t_out = project.resolve_time(hook["out"]) if "out" in hook else math.inf
        self.src_start = float(hook.get("src_start", 0.0))
        self.fade_in = float(hook.get("fade_in", 0.5))
        self.fade_out = float(hook.get("fade_out", 0.5))
        self.loop = bool(hook.get("loop", False))
        self.hold_last = bool(hook.get("hold_last", False))  # past the clip's end: freeze on its last frame
        self._last = (None, None)  # (n, rgba) of the last decoded frame: a hold re-uses it without re-seeking
        self.is_image = self.path.suffix.lower() in self.IMAGE_EXT
        self._img = None
        self._proc = None
        self._next = None
        self._fps = None
        self._nframes = None
        self.scale = float(hook.get("scale", 1.0))
        dx, dy = hook.get("offset", [0.0, 0.0])
        self.shift = (int(round(float(dx) * W)), int(round(float(dy) * H)))
        self._mask = self._build_mask(hook.get("mask"))
        self.filter = str(hook.get("filter", "bicubic"))
        self.drift = self._build_drift(hook.get("drift"))

    def _build_drift(self, d):
        if not d:
            return None
        assert self.is_image, "drift is only supported for still images"
        t0 = self.p.resolve_time(d["from"]) if "from" in d else self.t_in
        t1 = self.p.resolve_time(d["to"]) if "to" in d else self.t_out
        assert math.isfinite(t1) and t1 > t0, "drift needs a finite `to` after `from`"
        s0, s1 = (float(v) for v in d.get("scale", [1.0, 1.0]))
        (px0, py0), (px1, py1) = d.get("pan", [[0.0, 0.0], [0.0, 0.0]])
        dr = dict(t0=t0, t1=t1, s=(s0, s1), pan=((float(px0), float(py0)), (float(px1), float(py1))))
        # coverage: at zoom s the view half-extent is 1/(2s) of the fitted image; |pan| must fit in the rest
        # (checked at both ends; zoom and pan are linear in u, so the margin is linear too and the ends suffice)
        smax = max(dr["s"])
        for s_, (px, py) in zip(dr["s"], dr["pan"]):
            assert s_ >= 1.0, "drift scale must be >= 1"
            lim = (1.0 - 1.0 / s_) / 2.0  # minus 2 fitted-image px of slack for the resampling kernel
            assert abs(px) <= lim - 2.0 / (self.W * smax) and abs(py) <= lim - 2.0 / (self.H * smax), \
                f"drift pan {px, py} would show edges at scale {s_}"
        return dr

    def _drift_xform(self, t):
        """2x3 inverse affine (output pixel -> fitted-image pixel) at song time t."""
        dr = self.drift
        u = min(1.0, max(0.0, (t - dr["t0"]) / (dr["t1"] - dr["t0"])))
        s = dr["s"][0] + (dr["s"][1] - dr["s"][0]) * u
        px = dr["pan"][0][0] + (dr["pan"][1][0] - dr["pan"][0][0]) * u
        py = dr["pan"][0][1] + (dr["pan"][1][1] - dr["pan"][0][1]) * u
        Wp, Hp = self._img.shape[1], self._img.shape[0]
        kx, ky = Wp / self.W, Hp / self.H
        a, b = kx / s, ky / s
        cx = (0.5 - self.W / 2) * a + Wp / 2 + px * Wp - 0.5
        cy = (0.5 - self.H / 2) * b + Hp / 2 + py * Hp - 0.5
        return np.array([[a, 0.0, cx], [0.0, b, cy]], np.float64)

    def _build_mask(self, m):
        if not m:
            return None
        H, W = self.H, self.W
        y = (np.arange(H, dtype=np.float64) + 0.5) / H
        x = (np.arange(W, dtype=np.float64) + 0.5) / W
        mask = np.ones((H, W), np.float64)

        def smooth(e0, e1, v):
            k = np.clip((v - e0) / max(e1 - e0, 1e-9), 0.0, 1.0)
            return k * k * (3 - 2 * k)

        if m.get("band"):
            y0, y1 = (float(v) for v in m["band"])
            fe = float(m.get("band_feather", 0.05))
            fl = float(m.get("band_floor", 0.0))
            inside = np.minimum(smooth(y0 - fe, y0, y), 1.0 - smooth(y1, y1 + fe, y))  # 1 in band, 0 outside
            mask *= (1.0 - (1.0 - fl) * inside)[:, None]
        r = m.get("radial")
        if r:
            u = min(W, H)
            cx, cy = (float(v) for v in r.get("center", [0.5, 0.5]))
            r0, r1 = (float(v) for v in r["r"])
            fl = float(r.get("floor", 0.0))
            d = np.hypot((x[None, :] - cx) * W, (y[:, None] - cy) * H) / u
            w = smooth(r0, r1, d)  # 0 inside r0 -> 1 beyond r1
            if not r.get("invert", False):
                w = 1.0 - w
            mask *= fl + (1.0 - fl) * w
        return mask.astype(np.float32)[..., None]

    def _place(self, rgba):
        dx, dy = self.shift
        if not (dx or dy):
            return rgba
        H, W = self.H, self.W
        out = np.zeros_like(rgba)
        ys, yd = (slice(0, H - dy), slice(dy, H)) if dy >= 0 else (slice(-dy, H), slice(0, H + dy))
        xs, xd = (slice(0, W - dx), slice(dx, W)) if dx >= 0 else (slice(-dx, W), slice(0, W + dx))
        out[yd, xd] = rgba[ys, xs]
        return out

    def _probe(self):
        if self._fps is None:
            out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                                  "-show_entries", "stream=r_frame_rate,nb_read_packets", "-of", "json",
                                  str(self.path)], capture_output=True, text=True, check=True).stdout
            st = json.loads(out)["streams"][0]
            a, b = st["r_frame_rate"].split("/")
            self._fps = float(a) / float(b)
            self._nframes = int(st.get("nb_read_packets") or 0) or None
        return self._fps

    def _vf(self):
        fit = self.h.get("fit", "cover")
        fl = self.filter
        if self.drift is not None:  # fit once at the largest zoom; per-frame resample in frame()
            smax = max(self.drift["s"])
            sw, sh = (int(math.ceil(v * smax / 2) * 2) for v in (self.W, self.H))
            return (f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags={fl},"
                    f"crop={sw}:{sh},format=rgba")
        if fit == "cover" and self.scale != 1.0:
            sw, sh = (int(math.ceil(v * self.scale / 2) * 2) for v in (self.W, self.H))
            return (f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags={fl},"
                    f"crop={self.W}:{self.H},format=rgba")
        if fit == "contain":
            return (f"scale={self.W}:{self.H}:force_original_aspect_ratio=decrease:flags={fl},"
                    f"pad={self.W}:{self.H}:(ow-iw)/2:(oh-ih)/2:color=black@0,format=rgba")
        return (f"scale={self.W}:{self.H}:force_original_aspect_ratio=increase:flags={fl},"
                f"crop={self.W}:{self.H},format=rgba")

    def _start(self, n):
        self.close()
        fps = self._probe()
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{n / fps:.6f}", "-i", str(self.path), "-vf", self._vf(),
               "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._next = n

    def close(self):
        if self._proc is not None:
            self._proc.stdout.close()
            self._proc.kill()
            self._proc.wait()
            self._proc = None

    def _read(self, n):
        if self._last[0] == n:
            return self._last[1]
        if self._proc is None or n != self._next:
            if self._proc is not None and self._next is not None and 0 < n - self._next < 8:
                while self._next < n:  # skip a few frames forward
                    self._proc.stdout.read(self.W * self.H * 4)
                    self._next += 1
            else:
                self._start(n)
        buf = self._proc.stdout.read(self.W * self.H * 4)
        self._next += 1
        if len(buf) < self.W * self.H * 4:
            return None
        rgba = np.frombuffer(buf, np.uint8).reshape(self.H, self.W, 4)
        self._last = (n, rgba)
        return rgba

    def frame(self, t):
        if not (self.t_in <= t < self.t_out):
            return None
        if self.is_image:
            if self._img is None:
                out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.path), "-vf", self._vf(),
                                      "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                                     capture_output=True, check=True).stdout
                if self.drift is not None:
                    smax = max(self.drift["s"])
                    sh, sw = (int(math.ceil(v * smax / 2) * 2) for v in (self.H, self.W))
                    self._img = np.frombuffer(out, np.uint8).reshape(sh, sw, 4)
                else:
                    self._img = np.frombuffer(out, np.uint8).reshape(self.H, self.W, 4)
            if self.drift is not None:
                import cv2
                rgba = cv2.warpAffine(self._img, self._drift_xform(t), (self.W, self.H),
                                      flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP,
                                      borderMode=cv2.BORDER_REFLECT)
            else:
                rgba = self._img
        else:
            fps = self._probe()
            n = int(math.floor((t - self.t_in + self.src_start) * fps + 1e-6))
            if self.loop and self._nframes:
                n %= self._nframes
            elif self.hold_last and self._nframes:
                n = min(n, self._nframes - 1)
            rgba = self._read(n)
            if rgba is None:
                return None
        f = self._place(rgba).astype(np.float32) / 255.0
        rgb, a = f[..., :3], f[..., 3:4]
        if self._mask is not None:
            a = a * self._mask
        if self.h.get("grade", True):
            rgb = GR.match_footage(rgb, self.p.palette, float(self.h.get("grade_amount", 0.75)))
        env = 1.0
        if self.fade_in > 0:
            env *= min(1.0, (t - self.t_in) / self.fade_in)
        if self.fade_out > 0 and math.isfinite(self.t_out):
            env *= min(1.0, (self.t_out - t) / self.fade_out)
        out = np.empty_like(f)
        out[..., :3] = rgb * a * env
        out[..., 3:4] = a * env
        return out


# ----------------------------------------------------------------------------- compositor
class Compositor:
    def __init__(self, project):
        self.p = project
        self.clock = Clock(project)
        self.stack = project.layer_stack()
        self.W, self.H, self.fps = project.W, project.H, project.fps
        self._mods = {}
        self._footage = {}
        ids = [L["id"] for L in self.stack]
        self.split = ids.index("lyrics") if "lyrics" in ids else len(self.stack)

    def ctx(self, frame):
        t = frame / self.fps
        return Ctx(project=self.p, clock=self.clock, t=t, frame=frame, W=self.W, H=self.H,
                   st=self.clock.state(t))

    def module(self, name):
        if name not in self._mods:
            self._mods[name] = importlib.import_module(MODULES[name])
        return self._mods[name]

    def render_layer(self, L, ctx):
        if L.get("kind") == "footage":
            key = L["id"]
            if key not in self._footage:
                self._footage[key] = Footage(self.p, L, self.W, self.H)
            return self._footage[key].frame(ctx.t)
        return self.module(L["module"]).render(ctx)

    def opacity(self, L, ctx):
        op = float(L.get("opacity", 1.0))
        w = L.get("intensity_weight", DEFAULT_INTENSITY_WEIGHT.get(L.get("module"), 1.0 if L.get("kind") != "footage" else 0.0))
        if w:
            op *= max(0.0, ctx.intensity) ** float(w)
        return op

    def _blend_stack(self, layers, ctx, dst, out_layers=None):
        for L in layers:
            lay = self.render_layer(L, ctx)
            if out_layers is not None:
                out_layers[L["id"]] = lay
            if lay is None:
                continue
            dst = blend(dst, lay, L.get("blend", "normal"), self.opacity(L, ctx))
        return dst

    def base(self, ctx, out_layers=None):
        """Composite of everything below the lyrics -> uint8 RGB (the cacheable part)."""
        dst = np.zeros((self.H, self.W, 4), np.float32)
        dst = self._blend_stack(self.stack[:self.split], ctx, dst, out_layers)
        rgb = dst[..., :3]  # ground is opaque, so this is the flattened image
        sat = ctx.clock.get("saturation", ctx.t)
        rgb = GR.saturation_curve(rgb, sat, float(self.p.cfg.get("grade", {}).get("chroma_knee", 0.55)))
        return quantise(rgb)

    def top(self, ctx, base_u8, out_layers=None):
        dst = np.ones((self.H, self.W, 4), np.float32)
        dst[..., :3] = base_u8.astype(np.float32) / 255.0
        dst = self._blend_stack(self.stack[self.split:], ctx, dst, out_layers)
        rgb = GR.apply_grade(dst[..., :3], ctx.frame, self.p.cfg.get("grade", {}), fade=ctx.clock.get("fade", ctx.t))
        return quantise(rgb)

    def frame(self, frame, out_layers=None):
        ctx = self.ctx(frame)
        return self.top(ctx, self.base(ctx, out_layers), out_layers)

    def close(self):
        for f in self._footage.values():
            if hasattr(f, "close"):
                f.close()


def quantise(rgb):
    return np.clip(np.floor(rgb * 255.0 + 0.5), 0, 255).astype(np.uint8)


def frame_hash(u8):
    return hashlib.sha256(np.ascontiguousarray(u8).tobytes()).hexdigest()


def to_straight_rgba_u8(lay, H, W):
    """Premultiplied float layer -> straight-alpha RGBA uint8 (for PNG / ProRes 4444 export)."""
    if lay is None:
        return np.zeros((H, W, 4), np.uint8)
    a = lay[..., 3:4]
    rgb = np.where(a > 1e-6, lay[..., :3] / np.maximum(a, 1e-6), 0.0)
    out = np.concatenate([np.clip(rgb, 0, 1), np.clip(a, 0, 1)], -1)
    return quantise(out)
