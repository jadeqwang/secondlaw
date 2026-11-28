"""Song clock: time -> section, local progress, beat/bar, eased parameter tracks.

All tracks are sampled once on a fixed fine grid (deterministic, identical in every process),
then eased by convolving with a Hann window ~1.5 beats wide. Convolution with a positive kernel
preserves monotonicity, so a parameter that only ever increases (mandala progress, scatter,
river) still only increases after easing: forward-only by construction.

Per-section values [a, b] run linearly across the section, or across a window defined by
markers (time-free references into the timing files):
    mandala_complete_at: line_start:3   -> mandala_progress finishes at that line
    outer_ring_loosen_at / scatter_starts_at -> scatter starts there
    windows: {param: [from_ref, to_ref]}      -> generic override
Sections with `gusts: true` warp the scatter progression and wind strength with a seeded gust
schedule (also deterministic).

Two mandalas exist (one per distinct `mandala_seed`, in order of appearance). Their progress and
scatter are separate tracks: m0_progress, m0_scatter, m1_progress, m1_scatter.
"""
from __future__ import annotations

import math

import numpy as np

GRID_HZ = 240.0

# marker -> list of (param, which end of the window it sets)
MARKERS = {
    "mandala_complete_at": [("mandala_progress", "to")],
    "outer_ring_loosen_at": [("scatter", "from")],
    "scatter_starts_at": [("scatter", "from"), ("mandala_progress", "to")],
}


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


class Clock:
    def __init__(self, project):
        self.p = project
        sd = project.sections_doc
        self.duration = float(sd["song"]["duration_s"])
        self.beat_s = float(sd.get("beat_s") or 60.0 / float(sd["song"].get("bpm") or 99.0))
        cds = sd.get("countdowns") or []
        # beat grid anchored on the first vocal downbeat (the first countdown's end)
        self.beat_anchor = float(cds[0]["end"]) if cds else 0.0
        self.sections = project.sections
        self.seed = int(project.cfg.get("seed", 0))
        self.n = int(math.ceil((self.duration + 2.0) * GRID_HZ)) + 1
        self.grid = np.arange(self.n) / GRID_HZ
        self.ease_beats = float(project.cfg.get("ease_beats", 1.5))
        self._build()

    # ------------------------------------------------------------------ basics
    def section_index(self, t):
        for i, s in enumerate(self.sections):
            if t < s["end"] or i == len(self.sections) - 1:
                if t >= s["start"] or i == 0:
                    return i
        return len(self.sections) - 1

    def section_at(self, t):
        i = self.section_index(t)
        s = self.sections[i]
        dur = max(1e-6, s["end"] - s["start"])
        return i, s, float(np.clip((t - s["start"]) / dur, 0.0, 1.0))

    def beat(self, t):
        b = (t - self.beat_anchor) / self.beat_s
        return {"beat": b, "bar": b / 4.0, "beat_phase": b - math.floor(b)}

    def ref(self, r, section=None):
        return self.p.resolve_time(r, section)

    # ------------------------------------------------------------------ tracks
    def _idx(self, t):
        return int(np.clip(round(t * GRID_HZ), 0, self.n - 1))

    def _gusts(self):
        """Seeded gust schedule: sum of smooth bumps, ~one every 2-4 bars, in gust sections."""
        rng = np.random.default_rng(self.seed * 7919 + 17)
        g = np.zeros(self.n)
        bar = 4 * self.beat_s
        for s in self.sections:
            w = s.get("wind") or {}
            if not w.get("gusts"):
                continue
            t = s["start"] + rng.uniform(0.3, 1.0) * bar
            while t < s["end"]:
                amp = rng.uniform(0.6, 1.4)
                width = rng.uniform(0.6, 1.3) * self.beat_s * 2
                g += amp * np.exp(-0.5 * ((self.grid - t) / width) ** 2)
                t += rng.uniform(2.0, 4.0) * bar
        return g

    def _windows(self, s, param):
        a, b = float(s["start"]), float(s["end"])
        for marker, targets in MARKERS.items():
            if marker in s:
                for prm, end in targets:
                    if prm == param:
                        tt = self.ref(s[marker], s)
                        if end == "from":
                            a = tt
                        else:
                            b = tt
        win = (s.get("windows") or {}).get(param)
        if win:
            a, b = self.ref(win[0], s), self.ref(win[1], s)
        return a, max(b, a + 1e-3)

    def _piecewise(self, entries, default, gust=None):
        """entries: list of (t0, t1, v0, v1, gusty). Linear in each window; hold between."""
        y = np.full(self.n, np.nan)
        for t0, t1, v0, v1, gusty in entries:
            i0, i1 = self._idx(t0), self._idx(t1)
            if i1 <= i0:
                i1 = i0 + 1
            seg = self.grid[i0:i1 + 1]
            if gusty and gust is not None:
                rate = 0.35 + gust[i0:i1 + 1]
                c = np.concatenate([[0.0], np.cumsum(0.5 * (rate[1:] + rate[:-1]))])
                u = c / c[-1]
            else:
                u = (seg - seg[0]) / max(1e-9, seg[-1] - seg[0])
            y[i0:i1 + 1] = v0 + (v1 - v0) * u
        # hold: forward fill, back fill with first value, default if none
        if np.all(np.isnan(y)):
            return np.full(self.n, float(default))
        idx = np.where(~np.isnan(y), np.arange(self.n), 0)
        np.maximum.accumulate(idx, out=idx)
        y = y[idx]
        first = np.argmax(~np.isnan(y))
        y[:first] = y[first]
        return y

    def _ease(self, y):
        w = max(3, int(round(self.ease_beats * self.beat_s * GRID_HZ)) | 1)
        k = np.hanning(w + 2)[1:-1]
        k /= k.sum()
        pad = w // 2
        yp = np.concatenate([np.full(pad, y[0]), y, np.full(pad, y[-1])])
        return np.convolve(yp, k, mode="valid")

    def _build(self):
        gust = self._gusts()
        self.gust = gust
        seeds = []
        for s in self.sections:
            sd = s.get("mandala_seed")
            if sd is not None and sd not in seeds:
                seeds.append(sd)
        self.mandala_seeds = seeds or [1]
        ent = {}

        def add(name, s, param, val, gusty=False):
            if val is None:
                return
            if isinstance(val, (int, float)):
                val = [val, val]
            t0, t1 = self._windows(s, param)
            ent.setdefault(name, []).append((t0, t1, float(val[0]), float(val[1]), gusty))

        cur_seed = self.mandala_seeds[0]
        for s in self.sections:
            cur_seed = s.get("mandala_seed", cur_seed)
            mi = self.mandala_seeds.index(cur_seed)
            w = s.get("wind") or {}
            gusty = bool(w.get("gusts"))
            add(f"m{mi}_progress", s, "mandala_progress", s.get("mandala_progress"))
            add(f"m{mi}_scatter", s, "scatter", s.get("scatter"), gusty)
            if "first_mandala_scatter" in s and mi > 0:
                add(f"m{mi - 1}_scatter", s, "scatter", s["first_mandala_scatter"], gusty)
            add("saturation", s, "saturation", s.get("saturation"))
            add("light_trace", s, "light_trace_strength", s.get("light_trace_strength"))
            add("wind", s, "wind", w.get("strength"))
            add("wind_dir", s, "wind_dir", w.get("direction_deg", 0))
            add("river", s, "river", s.get("river"))
            add("light", s, "light", s.get("light"))
            add("intensity", s, "intensity", s.get("intensity"))
            cam = s.get("camera") or {}
            add("zoom", s, "zoom", cam.get("zoom"))
            add("rot_speed", s, "rotation", cam.get("rotation_deg_per_s"))

        defaults = {"saturation": 1.0, "light_trace": 0.0, "wind": 0.0, "wind_dir": 0.0,
                    "river": 0.0, "light": 1.0, "intensity": 1.0, "zoom": 1.0, "rot_speed": 0.0}
        for mi in range(len(self.mandala_seeds)):
            defaults[f"m{mi}_progress"] = 0.0
            defaults[f"m{mi}_scatter"] = 0.0
        self.tracks = {}
        for name, d in defaults.items():
            y = self._piecewise(ent.get(name, []), d, gust)
            y = self._ease(y)
            if name.endswith("_progress") or name.endswith("_scatter") or name == "river":
                y = np.maximum.accumulate(np.clip(y, 0.0, 1.0))  # forward only
            self.tracks[name] = y
        # gusty wind strength
        gsec = np.zeros(self.n)
        for s in self.sections:
            if (s.get("wind") or {}).get("gusts"):
                i0, i1 = self._idx(s["start"]), self._idx(s["end"])
                gsec[i0:i1 + 1] = 1.0
        gsec = self._ease(gsec)
        self.tracks["wind_eff"] = self.tracks["wind"] * (1.0 + 0.9 * gust * gsec)
        # integrals (monotone because integrands are >= 0)
        dt = 1.0 / GRID_HZ
        self.tracks["rot_angle"] = np.concatenate(
            [[0.0], np.cumsum(np.maximum(self.tracks["rot_speed"][:-1], 0) * dt)])
        self.tracks["wind_cum"] = np.concatenate(
            [[0.0], np.cumsum(np.maximum(self.tracks["wind_eff"][:-1], 0) * dt)])
        # global fade to black (ending): 1 until the ending starts, 0 at fade_black_by, hold 0
        fade = np.ones(self.n)
        for s in self.sections:
            if "fade_black_by" in s:
                t1 = float(self.ref(s["fade_black_by"], s))
                t0 = float(s["start"])
                ff = float(self.p.cfg.get("fade_seconds", 6.0))
                a = max(t0, t1 - ff)
                fade = 1.0 - smoothstep((self.grid - a) / max(1e-3, t1 - a))
                self.fade_black_by = t1
                self.ending_start = t0
        self.tracks["fade"] = fade

    def get(self, name, t):
        y = self.tracks[name]
        return float(np.interp(t, self.grid, y))

    def get_many(self, name, ts):
        return np.interp(ts, self.grid, self.tracks[name])

    def inverse(self, name, values):
        """For a monotone non-decreasing track: earliest time at which track >= value."""
        y = self.tracks[name]
        i = np.searchsorted(y, values, side="left")
        i = np.clip(i, 1, self.n - 1)
        y0, y1 = y[i - 1], y[i]
        frac = np.where(y1 > y0, (values - y0) / np.maximum(y1 - y0, 1e-12), 0.0)
        tt = (i - 1 + np.clip(frac, 0, 1)) / GRID_HZ
        return np.where(values > y[-1], np.inf, np.where(values <= y[0], -np.inf, tt))

    def state(self, t):
        """All eased params at time t (dict)."""
        i, s, u = self.section_at(t)
        st = {k: self.get(k, t) for k in self.tracks}
        st.update(self.beat(t))
        st.update({"t": t, "section": s["name"], "section_index": i, "section_u": u})
        return st
