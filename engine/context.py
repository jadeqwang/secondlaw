"""Per-frame render context passed to every module."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Ctx:
    project: object
    clock: object
    t: float
    frame: int
    W: int
    H: int
    st: dict = field(default_factory=dict)

    @property
    def u(self):
        """Normalised unit: min(W, H) pixels. All geometry is in u (origin = frame centre)."""
        return float(min(self.W, self.H))

    @property
    def px_scale(self):
        """Pixels per pixel-at-1080 (line widths, blur radii are specified at 1080)."""
        return self.u / 1080.0

    @property
    def intensity(self):
        return float(self.project.cfg.get("intensity", 1.0)) * float(self.st.get("intensity", 1.0))

    @property
    def grain_blur(self):
        return max(0.0, 0.5 * (self.px_scale - 1.0))

    def u_to_px(self, xu, yu):
        return self.W * 0.5 + xu * self.u, self.H * 0.5 + yu * self.u

    def px_to_u(self, px, py):
        return (px - self.W * 0.5) / self.u, (py - self.H * 0.5) / self.u

    @property
    def half_w_u(self):
        return self.W * 0.5 / self.u

    @property
    def half_h_u(self):
        return self.H * 0.5 / self.u
