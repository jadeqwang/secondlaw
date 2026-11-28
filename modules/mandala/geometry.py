"""Mandala geometry: exact n-fold radial symmetry by construction.

One sector (local angle a in [-pi/n, pi/n), radius rho in [0, 1]) is generated: grain positions on
a seeded jittered grid, each classified into a ring/motif region and a pigment colour, plus the
motif outlines as polylines. The full mandala is n rotated copies of that sector, built from the
same sector arrays, so grain k of sector j+1 is exactly grain k of sector j rotated by 2*pi/n
(every per-grain attribute that the build step uses is a function of the local index only).

Units are normalised: rho = 1 is the mandala's outer radius. Placement and scale on screen are
applied by build.py from config, so geometry is resolution independent.

The *family* (ring radii and ring types) is fixed; the *motif seed* picks petal counts, colour
assignments, tooth counts and stripe counts inside it. Mandala 2 is the same family with a new seed.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass

import numpy as np

# pigment indices (colours resolved from style/palette.json in build.py)
LAPIS, CINNABAR, MALACHITE, OCHRE, GOLD, SAND, DEEP_LAPIS, DEEP_MALACHITE = range(8)
EMPTY = -1

# ring family: (name, rho0, rho1, kind)
FAMILY = [
    ("bindu", 0.000, 0.060, "bindu"),
    ("lotus_inner", 0.068, 0.172, "lotus"),
    ("dots_band", 0.180, 0.204, "dots"),
    ("lotus_mid", 0.212, 0.332, "lotus2"),
    ("gold_band", 0.340, 0.354, "band"),
    ("palace", 0.362, 0.566, "palace"),
    ("vajra", 0.574, 0.642, "zigzag"),
    ("lotus_outer", 0.650, 0.726, "lotus"),
    ("bead_band", 0.734, 0.748, "beads"),
    ("fire", 0.756, 0.916, "fire"),
    ("outer", 0.924, 1.000, "outer"),
]


@dataclass
class Sector:
    n: int
    seed: int
    x: np.ndarray          # (Ns,) sector-0 grain positions (rho units)
    y: np.ndarray
    rho: np.ndarray
    a: np.ndarray          # local angle
    color: np.ndarray      # (Ns,) pigment index
    ring: np.ndarray       # (Ns,) ring index
    shade: np.ndarray      # (Ns,) brightness jitter (mineral granularity)
    reveal: np.ndarray     # (Ns,) reveal threshold in (0, 1]: fraction of the build
    outlines: list         # [(ring_index, (M,2) polyline in sector-0 rho units)]


@dataclass
class Mandala:
    n: int
    seed: int
    sector: Sector
    x: np.ndarray          # (N,) all grains, N = n * Ns, sector-major order
    y: np.ndarray
    sector_id: np.ndarray
    local: np.ndarray      # local index within the sector
    outlines: list         # [(ring_index, sector_id, polyline)]

    @property
    def N(self):
        return self.x.shape[0]

    def per_grain(self, arr):
        """Broadcast a sector-local attribute to all grains (exactly n-fold by construction)."""
        return np.tile(arr, self.n)


def _rot(x, y, ang):
    c, s = math.cos(ang), math.sin(ang)
    return c * x - s * y, s * x + c * y


def _variants(seed):
    """Per-seed motif choices inside the fixed family."""
    rng = np.random.default_rng(1000 + seed)
    perm = lambda opts: [opts[i] for i in rng.permutation(len(opts))]
    return {
        "lotus_inner": {"m": 1, "cols": perm([CINNABAR, LAPIS, MALACHITE])[:2] + [DEEP_LAPIS],
                        "core": SAND if seed % 2 else OCHRE},
        "dots_band": {"m": int(rng.choice([3, 4])), "band": perm([MALACHITE, LAPIS])[0], "dot": OCHRE},
        "lotus_mid": {"m": 2 if seed % 2 else 3, "cols": perm([LAPIS, CINNABAR, MALACHITE]),
                      "core": SAND},
        "palace": {"walls": perm([LAPIS, CINNABAR, MALACHITE]), "court": DEEP_MALACHITE if seed % 2 else DEEP_LAPIS,
                   "jewel": perm([CINNABAR, OCHRE, LAPIS])[0]},
        "vajra": {"k": int(rng.choice([3, 4, 5])), "cols": perm([OCHRE, LAPIS, CINNABAR])[:2]},
        "lotus_outer": {"m": 4 if seed % 2 else 5, "cols": perm([MALACHITE, CINNABAR, LAPIS]), "core": OCHRE},
        "bead_band": {"m": 8 if seed % 2 else 6},
        "fire": {"stripes": int(rng.choice([4, 5])), "waves": 3 if seed % 2 else 4,
                 "cols": perm([CINNABAR, OCHRE, MALACHITE, LAPIS])},
        "outer": {"m": 6 if seed % 2 else 5, "cols": perm([LAPIS, MALACHITE]), "bead_m": 12 if seed % 2 else 10},
    }


def _petal_halfwidth(xr, wmax):
    # pointed petal: 0 at base and tip, widest at ~40% of the length
    s = np.clip(xr, 0, 1)
    return wmax * np.sin(np.pi * s ** 0.8) ** 0.75


def classify(rho, a, n, seed):
    """Region classification for sector-local polar coords. Returns (color, ring)."""
    V = _variants(seed)
    sect = 2 * math.pi / n
    col = np.full(rho.shape, EMPTY, np.int16)
    ring = np.full(rho.shape, -1, np.int16)
    gap = 0.0035  # thin black gaps between motifs (where the light lines sit)
    xl = rho * np.cos(a)  # along the sector axis
    yl = rho * np.sin(a)
    for ri, (name, r0, r1, kind) in enumerate(FAMILY):
        inr = (rho >= r0) & (rho < r1)
        if not inr.any():
            continue
        xr = (rho - r0) / (r1 - r0)
        c = np.full(rho.shape, EMPTY, np.int16)
        if kind == "bindu":
            c[:] = OCHRE
            c[rho < 0.042] = GOLD
            c[rho < 0.022] = CINNABAR
        elif kind in ("lotus", "lotus2"):
            v = V[name]
            m = v["m"]
            b = ((a + sect / 2) / sect * m) % 1.0  # position within one motif, centre at 0.5
            da = (b - 0.5) * (sect / m)            # angle offset from petal centre
            arc = np.abs(da) * np.maximum(rho, 1e-6)
            wmax = 0.48 * (sect / m) * (r0 + 0.45 * (r1 - r0))
            hw = _petal_halfwidth(xr, wmax)
            petal = arc < hw
            edge = petal & (arc > hw - gap * 0.9)
            c[:] = v["cols"][2] if len(v["cols"]) > 2 else DEEP_LAPIS
            if kind == "lotus2":
                # back petals peeking between the front ones
                b2 = (b + 0.5) % 1.0
                arc2 = np.abs((b2 - 0.5) * (sect / m)) * np.maximum(rho, 1e-6)
                hw2 = _petal_halfwidth(xr / 0.78, wmax * 0.9)
                back = (arc2 < hw2) & (xr < 0.78)
                c[back] = v["cols"][1]
                c[back & (arc2 > hw2 - gap)] = EMPTY
            c[petal] = v["cols"][0]
            core = petal & (arc < 0.45 * hw) & (xr < 0.72) & (xr > 0.1)
            c[core] = v["core"]
            c[edge] = EMPTY
        elif kind == "dots":
            v = V[name]
            m = v["m"]
            b = ((a + sect / 2) / sect * m) % 1.0
            da = (b - 0.5) * (sect / m) * rho
            dr = rho - 0.5 * (r0 + r1)
            c[:] = v["band"]
            d = np.sqrt(da ** 2 + dr ** 2)
            c[d < 0.0085] = v["dot"]
            c[(d >= 0.0085) & (d < 0.0085 + gap)] = EMPTY
        elif kind == "band":
            c[:] = GOLD
        elif kind == "palace":
            v = V[name]
            c[:] = v["court"]
            walls = [(0.455, 0.474), (0.476, 0.495), (0.497, 0.516)]
            gate_h = 0.040
            for (d0, d1), wc in zip(walls, v["walls"]):
                w = (xl >= d0) & (xl < d1) & (np.abs(yl) >= gate_h)
                c[w] = wc
            outside = xl >= walls[-1][1]
            c[outside] = EMPTY
            # gate: pillars + lintel + inner door
            porch = (xl >= 0.44) & (xl < 0.556) & (np.abs(yl) < 0.072)
            pill = porch & (np.abs(yl) >= gate_h) & (np.abs(yl) < 0.072)
            c[pill] = OCHRE
            lint = (xl >= 0.530) & (xl < 0.556) & (np.abs(yl) < 0.072)
            c[lint] = CINNABAR
            door = (xl >= 0.44) & (xl < 0.530) & (np.abs(yl) < gate_h - gap)
            c[door] = GOLD
            c[porch & (np.abs(np.abs(yl) - gate_h) < gap * 0.5)] = EMPTY
            # jewels in the courtyard (two per sector, mirrored)
            for sgn in (-1, 1):
                jx, jy = 0.405 * math.cos(sgn * sect / 4), 0.405 * math.sin(sgn * sect / 4)
                d = np.sqrt((xl - jx) ** 2 + (yl - jy) ** 2)
                c[d < 0.026] = v["jewel"]
                c[d < 0.012] = SAND
                c[(d >= 0.026) & (d < 0.026 + gap)] = EMPTY
            # inner edge line of walls
            c[np.abs(xl - walls[0][0]) < gap * 0.5] = EMPTY
        elif kind == "zigzag":
            v = V[name]
            k = v["k"]
            b = ((a + sect / 2) / sect * k) % 1.0
            tri = 1.0 - np.abs(2 * b - 1.0)
            rb = r0 + (r1 - r0) * (0.12 + 0.76 * tri)
            c[:] = np.where(rho < rb, v["cols"][0], v["cols"][1])
            c[np.abs(rho - rb) < gap * 0.7] = EMPTY
        elif kind == "beads":
            v = V[name]
            m = v["m"]
            b = ((a + sect / 2) / sect * m) % 1.0
            c[:] = np.where(np.abs(b - 0.5) < 0.32, GOLD, OCHRE)
            c[np.abs(np.abs(b - 0.5) - 0.32) < 0.03] = EMPTY
        elif kind == "fire":
            v = V[name]
            ns, nw = v["stripes"], v["waves"]
            b = ((a + sect / 2) / sect * nw) % 1.0
            flame = (1.0 - np.abs(2 * b - 1.0)) ** 1.8  # pointed outward
            ph = xr * ns + 0.9 * flame * (0.3 + 0.7 * xr)
            si = np.floor(ph).astype(int)
            c[:] = np.array(v["cols"], np.int16)[si % 4]
            c[(ph - si) < 0.07] = EMPTY
            c[ph >= ns + 0.3] = EMPTY
        elif kind == "outer":
            v = V[name]
            m = v["m"]
            b = ((a + sect / 2) / sect * m) % 1.0
            c[:] = np.where(b < 0.5, v["cols"][0], v["cols"][1])
            c[np.abs(b - 0.5) < 0.015] = EMPTY
            c[b < 0.015] = EMPTY
            # bead ring
            bm = v["bead_m"]
            bb = ((a + sect / 2) / sect * bm) % 1.0
            da = (bb - 0.5) * (sect / bm) * rho
            d = np.sqrt(da ** 2 + (rho - 0.962) ** 2)
            c[d < 0.011] = GOLD
            c[(d >= 0.011) & (d < 0.011 + gap)] = EMPTY
            c[rho > 0.993] = EMPTY
        # gaps at ring boundaries
        c[(rho - r0 < gap * 0.6) & (ri > 0)] = EMPTY
        col[inr] = c[inr]
        ring[inr] = ri
    return col, ring


def _outlines(n, seed, res=1.0):
    """Light-trace polylines for sector 0 (rho units). Each: (ring_index, (M,2))."""
    V = _variants(seed)
    sect = 2 * math.pi / n
    out = []

    def arc(r, ri, a0=-sect / 2, a1=sect / 2, npts=None):
        npts = npts or max(8, int(80 * r * res) + 8)
        aa = np.linspace(a0, a1, npts)
        out.append((ri, np.stack([r * np.cos(aa), r * np.sin(aa)], 1)))

    for ri, (name, r0, r1, kind) in enumerate(FAMILY):
        arc(r1, ri)
        if kind == "bindu":
            arc(0.042, ri)
        elif kind in ("lotus", "lotus2"):
            m = V[name]["m"]
            wmax = 0.48 * (sect / m) * (r0 + 0.45 * (r1 - r0))
            xr = np.linspace(0, 1, 48)
            rr = r0 + xr * (r1 - r0)
            hw = _petal_halfwidth(xr, wmax)
            for j in range(m):
                ac = -sect / 2 + (j + 0.5) * sect / m
                da = hw / np.maximum(rr, 1e-6)
                left = np.stack([rr * np.cos(ac - da), rr * np.sin(ac - da)], 1)
                right = np.stack([rr * np.cos(ac + da), rr * np.sin(ac + da)], 1)
                out.append((ri, np.concatenate([left, right[::-1]], 0)))
        elif kind == "palace":
            for d in (0.455, 0.516):
                ys = d * math.tan(sect / 2)
                for sgn in (-1, 1):
                    yy = np.linspace(0.040, ys, 12) * sgn
                    out.append((ri, np.stack([np.full_like(yy, d), yy], 1)))
            # gate outline
            g = np.array([[0.44, -0.072], [0.556, -0.072], [0.556, 0.072], [0.44, 0.072]])
            out.append((ri, g))
            for sgn in (-1, 1):
                jx, jy = 0.405 * math.cos(sgn * sect / 4), 0.405 * math.sin(sgn * sect / 4)
                aa = np.linspace(0, 2 * math.pi, 24)
                out.append((ri, np.stack([jx + 0.026 * np.cos(aa), jy + 0.026 * np.sin(aa)], 1)))
        elif kind == "zigzag":
            k = V[name]["k"]
            aa = np.linspace(-sect / 2, sect / 2, 4 * k + 1)
            b = ((aa + sect / 2) / sect * k) % 1.0
            b[-1] = 1.0
            tri = 1.0 - np.abs(2 * b - 1.0)
            rb = r0 + (r1 - r0) * (0.12 + 0.76 * tri)
            out.append((ri, np.stack([rb * np.cos(aa), rb * np.sin(aa)], 1)))
    return out


@functools.lru_cache(maxsize=8)
def sector(n=8, seed=1, spacing=0.0042) -> Sector:
    rng = np.random.default_rng(seed * 104729 + n)
    sect = 2 * math.pi / n
    # jittered grid over the bounding box of the wedge |a| <= sect/2, rho <= 1 (axis along +x)
    xs = np.arange(0.0, 1.0 + spacing, spacing)
    ymax = math.sin(sect / 2)
    ys = np.arange(-ymax, ymax + spacing, spacing)
    gx, gy = np.meshgrid(xs, ys)
    gx = gx.ravel() + rng.uniform(-0.5, 0.5, gx.size) * spacing
    gy = gy.ravel() + rng.uniform(-0.5, 0.5, gy.size) * spacing
    rho = np.hypot(gx, gy)
    a = np.arctan2(gy, gx)
    keep = (rho <= 1.0) & (a >= -sect / 2) & (a < sect / 2)
    gx, gy, rho, a = gx[keep], gy[keep], rho[keep], a[keep]
    col, ring = classify(rho, a, n, seed)
    keep = col >= 0
    gx, gy, rho, a, col, ring = gx[keep], gy[keep], rho[keep], a[keep], col[keep], ring[keep]
    shade = rng.normal(1.0, 0.14, gx.size).clip(0.55, 1.45).astype(np.float32)
    # reveal order: ring by ring from the centre outward; inside a ring, inner edge first,
    # spreading from the sector axis (the way sand is poured), plus a little seeded jitter.
    r0 = np.array([f[1] for f in FAMILY])[ring]
    r1 = np.array([f[2] for f in FAMILY])[ring]
    xr = (rho - r0) / (r1 - r0)
    key = ring + 0.98 * np.clip(0.65 * xr + 0.35 * np.abs(a) / (sect / 2) + rng.uniform(0, 0.08, gx.size), 0, 1)
    order = np.argsort(key, kind="stable")
    reveal = np.empty(gx.size)
    reveal[order] = (np.arange(gx.size) + 1.0) / gx.size
    return Sector(n=n, seed=seed, x=gx, y=gy, rho=rho, a=a, color=col.astype(np.int16), ring=ring,
                  shade=shade, reveal=reveal, outlines=_outlines(n, seed))


@functools.lru_cache(maxsize=8)
def mandala(n=8, seed=1, spacing=0.0042) -> Mandala:
    s = sector(n, seed, spacing)
    xs, ys, sid, loc, outl = [], [], [], [], []
    for k in range(n):
        ang = 2 * math.pi * k / n
        # rotate from the polar form so each copy is computed independently from sector 0
        th = s.a + ang
        xs.append(s.rho * np.cos(th))
        ys.append(s.rho * np.sin(th))
        sid.append(np.full(s.x.size, k, np.int16))
        loc.append(np.arange(s.x.size))
        for ri, pl in s.outlines:
            px, py = _rot(pl[:, 0], pl[:, 1], ang)
            outl.append((ri, k, np.stack([px, py], 1)))
    return Mandala(n=n, seed=seed, sector=s, x=np.concatenate(xs), y=np.concatenate(ys),
                   sector_id=np.concatenate(sid), local=np.concatenate(loc), outlines=outl)
