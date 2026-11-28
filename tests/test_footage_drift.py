"""Still-image footage hook with `drift` (engine/compose.py Footage): pure function of t, forward-only,
image always covers the frame. Runs at a small resolution to stay fast."""
import copy
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.compose import Footage  # noqa: E402
from engine.config import load_project  # noqa: E402

W, H = 320, 180


def _project_and_hook():
    p = load_project("configs/karaoke.yaml", {"output": {"width": W, "height": H}})
    hooks = [h for h in p.sections_doc.get("footage", []) if h.get("drift")]
    assert hooks, "expected a drifting still-plate hook in timing/sections.yaml"
    return p, hooks[0]


def test_drift_deterministic_and_order_independent():
    p, h = _project_and_hook()
    ts = [0.0, 37.3, 120.0, 214.0]
    a = Footage(p, h, W, H)
    fa = [a.frame(t) for t in ts]
    b = Footage(p, h, W, H)
    fb = [b.frame(t) for t in reversed(ts)][::-1]
    for x, y in zip(fa, fb):
        assert np.array_equal(x, y)
    assert not np.array_equal(fa[0], fa[-1]), "plate must move over the song"


def test_drift_forward_only_and_covers_frame():
    p, h = _project_and_hook()
    f = Footage(p, h, W, H)
    f.frame(0.0)  # loads the fitted image
    Hp, Wp = f._img.shape[:2]
    prev = None
    for t in np.linspace(-5.0, 230.0, 200):
        M = f._drift_xform(float(t))
        xs = M[0, 0] * np.array([0, W - 1]) + M[0, 2]
        ys = M[1, 1] * np.array([0, H - 1]) + M[1, 2]
        assert xs.min() >= 0 and xs.max() <= Wp - 1 and ys.min() >= 0 and ys.max() <= Hp - 1
        if prev is not None:  # zoom never decreases (source step per output pixel never grows)
            assert M[0, 0] <= prev[0, 0] + 1e-12
        prev = M
    d = h["drift"]
    (px0, py0), (px1, py1) = d["pan"]
    assert d["scale"][1] >= d["scale"][0]
    for t0, t1 in zip(np.linspace(0, 214, 50)[:-1], np.linspace(0, 214, 50)[1:]):
        c0 = f._drift_xform(float(t0)) @ np.array([W / 2 - 0.5, H / 2 - 0.5, 1.0])
        c1 = f._drift_xform(float(t1)) @ np.array([W / 2 - 0.5, H / 2 - 0.5, 1.0])
        assert np.sign(c1[0] - c0[0]) in (0, np.sign(px1 - px0))
        assert np.sign(c1[1] - c0[1]) in (0, np.sign(py1 - py0))


def test_drift_rejects_pan_that_shows_edges():
    p, h = _project_and_hook()
    bad = copy.deepcopy(h)
    bad["drift"]["pan"] = [[0.2, 0.0], [0.2, 0.0]]
    with pytest.raises(AssertionError):
        Footage(p, bad, W, H)
