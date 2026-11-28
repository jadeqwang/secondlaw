"""Config loading: render config (configs/*.yaml) + timing (sections.yaml, lyrics_words.json).

Nothing here hard-codes a time. Every time comes from the timing files, either directly
or through references that `resolve_time` understands:

    12.5                  absolute seconds (only for footage hooks you place by hand)
    "line_start:9"        global line 9's first word start   (also "line:9")
    "line_end:9"          global line 9's last word end
    "section:verse2"      section start                      (also "section_start:verse2")
    "section_end:verse2"  section end
    "countdown:9"         start of the countdown before line 9
    "fade_black:ending"   the section's fade_black_by time
    "<ref>+1.5" / "<ref>-0.25"   offset in seconds
Within a section's params, "line_start:N" means the section's N-th line (1-based),
"start"/"end" the section's boundaries and "frac:0.4" 40% of the way through the section.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_yaml(path):
    return yaml.safe_load(Path(path).read_text())


def deep_merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


@dataclass
class Project:
    cfg: dict
    sections_doc: dict
    words_doc: dict
    palette: dict
    root: Path = ROOT
    config_path: Path | None = None
    overrides: dict = field(default_factory=dict)

    # ---- convenience ----
    @property
    def W(self):
        return int(self.cfg["output"]["width"])

    @property
    def H(self):
        return int(self.cfg["output"]["height"])

    @property
    def fps(self):
        return float(self.cfg["output"]["fps"])

    @property
    def duration(self):
        return float(self.sections_doc["song"]["duration_s"])

    @property
    def n_frames(self):
        return int(round(self.duration * self.fps))

    @property
    def sections(self):
        return self.sections_doc["sections"]

    @property
    def lines(self):
        return self.words_doc["lines"]

    def path(self, p) -> Path:
        p = Path(p)
        return p if p.is_absolute() else self.root / p

    def module_cfg(self, name) -> dict:
        return (self.cfg.get("modules") or {}).get(name, {}) or {}

    def section(self, name):
        for s in self.sections:
            if s["name"] == name:
                return s
        raise KeyError(name)

    # ---- time references ----
    def resolve_time(self, ref, section=None) -> float:
        if isinstance(ref, (int, float)):
            return float(ref)
        s = str(ref).strip()
        m = re.match(r"^(.*?)([+-]\d+(?:\.\d*)?)$", s)
        off = 0.0
        if m and ":" in m.group(1):
            s, off = m.group(1), float(m.group(2))
        kind, _, arg = s.partition(":")
        kind = kind.strip()
        arg = arg.strip()
        if kind in ("line_start", "line", "line_end"):
            n = int(arg)
            if section is not None and section.get("lines"):
                gl = section["lines"][n - 1]
            else:
                gl = n
            L = self.lines[gl - 1]
            assert L["line"] == gl
            return (L["end"] if kind == "line_end" else L["start"]) + off
        if kind in ("section", "section_start"):
            return float(self.section(arg)["start"]) + off
        if kind == "section_end":
            return float(self.section(arg)["end"]) + off
        if kind == "countdown":
            for c in self.sections_doc.get("countdowns", []):
                if int(c["before_line"]) == int(arg):
                    return float(c["start"]) + off
            raise KeyError(f"no countdown before line {arg}")
        if kind == "fade_black":  # a section's fade_black_by (e.g. "fade_black:ending")
            return float(self.section(arg)["fade_black_by"]) + off
        if kind == "frac" and section is not None:  # fraction of the section's duration
            return float(section["start"]) + float(arg) * (float(section["end"]) - float(section["start"])) + off
        if kind == "start" and section is not None:
            return float(section["start"]) + off
        if kind == "end" and section is not None:
            return float(section["end"]) + off
        raise ValueError(f"cannot resolve time reference {ref!r}")

    # ---- layer stack + footage hooks ----
    def layer_stack(self) -> list[dict]:
        """Module layers from config (fallback: sections.yaml), footage hooks inserted.

        Footage hooks come from config `footage:` and sections.yaml `footage:` (both lists).
        A hook is placed with replace / insert_after / insert_before (a layer id) or index; default top
        of the stack below the lyrics.
        """
        layers = copy.deepcopy(self.cfg.get("layers") or self.sections_doc.get("layers") or [])
        for L in layers:
            L.setdefault("kind", "module")
        hooks = []
        for src in (self.sections_doc.get("footage") or [], self.cfg.get("footage") or []):
            for h in src:
                if h.get("enabled", True):
                    hh = copy.deepcopy(h)
                    hh["kind"] = "footage"
                    hooks.append(hh)
        for h in hooks:
            ids = [L["id"] for L in layers]
            if "replace" in h and h["replace"] in ids:  # swap a layer for footage
                idx = ids.index(h["replace"])
                layers.pop(idx)
            elif "insert_after" in h and h["insert_after"] in ids:
                idx = ids.index(h["insert_after"]) + 1
            elif "insert_before" in h and h["insert_before"] in ids:
                idx = ids.index(h["insert_before"])
            elif "index" in h:
                idx = int(h["index"])
            else:
                idx = ids.index("lyrics") if "lyrics" in ids else len(layers)
            layers.insert(idx, h)
        return layers


def load_project(config="configs/karaoke.yaml", overrides: dict | None = None) -> Project:
    cpath = Path(config)
    if not cpath.is_absolute():
        cpath = ROOT / cpath
    cfg = load_yaml(cpath)
    if "extends" in cfg:
        base = load_yaml(cpath.parent / cfg.pop("extends"))
        cfg = deep_merge(base, cfg)
    if overrides:
        cfg = deep_merge(cfg, overrides)
    tcfg = cfg.get("timing", {})
    sections_doc = load_yaml(ROOT / tcfg.get("sections", "timing/sections.yaml"))
    words_doc = json.loads((ROOT / tcfg.get("words", "timing/lyrics_words.json")).read_text())
    palette = json.loads((ROOT / "style/palette.json").read_text())
    return Project(cfg=cfg, sections_doc=sections_doc, words_doc=words_doc, palette=palette,
                   config_path=cpath, overrides=overrides or {})


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def parse_time_arg(s: str) -> float:
    """'1:23' -> 83.0, '83.5' -> 83.5, '1:02:03.5' -> 3723.5"""
    parts = str(s).split(":")
    v = 0.0
    for p in parts:
        v = v * 60 + float(p)
    return v
