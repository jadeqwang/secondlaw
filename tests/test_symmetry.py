"""Exact n-fold symmetry of the mandala layer, checked on geometry (not on pixels).

For each mandala and several build states (progress values, including mid-ripple), the set of
grains resting in the mandala before wind scatter is rotated by 2*pi/n and must map onto itself:
every rotated grain coincides (to float precision, 1e-9 of the radius) with a grain of the set that
has the same colour and weight. The light-trace outlines are checked the same way.
"""
import math
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.config import load_project  # noqa: E402
from engine.clock import Clock  # noqa: E402
from modules.mandala.build import MandalaSystem  # noqa: E402

TOL = 1e-9


def _check_set(x, y, attrs, n):
    ang = 2 * math.pi / n
    c, s = math.cos(ang), math.sin(ang)
    xr, yr = c * x - s * y, s * x + c * y
    tree = cKDTree(np.stack([x, y], 1))
    d, j = tree.query(np.stack([xr, yr], 1))
    assert d.max() < TOL, f"rotated grain off by {d.max():.3e}"
    for a in attrs:
        assert np.allclose(a[j], a, atol=1e-6), "attribute not preserved by rotation"
    return d.max()


def symmetry_report(project=None):
    p = project or load_project("configs/karaoke.yaml")
    clock = Clock(p)
    sysm = MandalaSystem(p, clock)
    out = []
    for i, md in enumerate(sysm.m):
        ta = md["t_arrive"]
        finite = np.isfinite(ta)
        # sample times across the build (10%..100% of arrivals) plus ripple moments
        times = list(np.quantile(ta[finite], [0.02, 0.1, 0.33, 0.6, 0.9, 1.0]))
        times += [r + k for r in md["ripples"] for k in (0.5, 1.5, 3.0)]
        for t in times:
            x, y, col, w, idx = sysm.settled(i, float(t), intensity=1.0, symmetric_only=True)
            if idx.size == 0:
                continue
            err = _check_set(x, y, [col, w], sysm.n)
            out.append((i, float(t), idx.size, err))
        # outlines
        pts = np.concatenate([pl for _, _, pl in md["geo"].outlines])
        err = _check_set(pts[:, 0], pts[:, 1], [], sysm.n)
        out.append((i, "outlines", len(pts), err))
    return sysm.n, out


def test_mandala_exact_symmetry():
    n, rep = symmetry_report()
    assert rep
    for i, t, count, err in rep:
        assert err < TOL


if __name__ == "__main__":
    n, rep = symmetry_report()
    print(f"n = {n}")
    for i, t, count, err in rep:
        print(f"mandala {i + 1}  t={t if isinstance(t, str) else f'{t:8.3f}s'}  grains/points={count:7d}  "
              f"max rotation error={err:.2e}")
    print("PASS: exact", n, "-fold symmetry")
