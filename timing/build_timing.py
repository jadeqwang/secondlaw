#!/usr/bin/env python3
"""Build timing/lyrics_words.json, timing/lyrics.lrc and the time fields of
timing/sections.yaml from:

  inputs/lyrics.txt                  exact display text (sections + lines)
  timing/aligned_words.json          word timings, one entry per displayed word
                                     (written by align.py; falls back to the
                                     raw Suno alignment if missing)
  timing/corrections.yaml            manual by-ear overrides (line, word index)
  timing/sections_params.yaml        per-section visual parameters (not times)

Deterministic: same inputs -> same outputs. Run: python timing/build_timing.py
"""
import json, re, sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "timing"
BPM = None  # filled from timing/analysis.json if present, else 99
DURATION = None


def norm(w):
    return re.sub(r"[^a-z']", "", w.lower().replace("’", "'"))


def parse_lyrics():
    """Return list of sections: {name, label, lines:[text]} with chorus repeat expanded."""
    secs, cur = [], None
    for raw in (ROOT / "inputs/lyrics.txt").read_text().splitlines():
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^\[(.+)\]$", s)
        if m:
            label = m.group(1)
            cur = {"label": label.upper(), "lines": []}
            secs.append(cur)
        else:
            cur["lines"].append(s)
    # name sections uniquely: verse1, chorus1, instrumental, verse2, chorus2, outro
    counts = {}
    for s in secs:
        base = re.sub(r"[^a-z]", "", s["label"].lower().split()[0]) if s["label"] else "x"
        counts[base] = counts.get(base, 0) + 1
        num = re.search(r"(\d+)", s["label"])
        if base in ("verse",):
            s["name"] = f"verse{num.group(1) if num else counts[base]}"
        elif base == "chorus":
            s["name"] = f"chorus{counts[base]}"
            s["label"] = "CHORUS"
        else:
            s["name"] = base
    chorus1 = next(s for s in secs if s["name"] == "chorus1")
    for s in secs:
        if s["name"] == "chorus2" and not s["lines"]:
            s["lines"] = list(chorus1["lines"])
    return secs


def suno_words():
    """Merge Suno sub-word tokens into words; returns list of (word, start, end)."""
    raw = json.loads((T / "raw/suno_alignment_53a274a7.json").read_text())["words"]
    out, prev_trailing_space = [], False
    for tok in raw:
        w = tok["word"]
        new = (not out) or w.startswith((" ", "\n")) or prev_trailing_space
        prev_trailing_space = w.endswith(" ")
        t = w.strip()
        if new:
            out.append([t, tok["start_s"], tok["end_s"]])
        else:
            out[-1][0] += t
            out[-1][2] = tok["end_s"]
    return [(w.strip(), s, e) for w, s, e in out if w.strip()]


def main():
    global BPM, DURATION
    an = T / "analysis.json"
    analysis = json.loads(an.read_text()) if an.exists() else {}
    BPM = analysis.get("bpm", 99.0)
    DURATION = analysis.get("duration_s", 216.52)
    beat = 60.0 / BPM

    secs = parse_lyrics()
    disp = [(s, li, text) for s in secs for li, text in enumerate(s["lines"])]
    disp_words = [(s, text, w) for s, li, text in disp for w in text.split()]

    aw = T / "aligned_words.json"
    if aw.exists():
        src = [(d["word"], d["start"], d["end"]) for d in json.loads(aw.read_text())["words"]]
        src_name = json.loads(aw.read_text()).get("source", "aligned_words.json")
    else:
        src = suno_words()
        src_name = "suno_alignment (provisional)"
    if len(src) != len(disp_words):
        sys.exit(f"word count mismatch: aligned {len(src)} vs display {len(disp_words)}")
    for (s, text, w), (aw_, _, _) in zip(disp_words, src):
        if norm(w) != norm(aw_):
            sys.exit(f"word mismatch: display {w!r} vs aligned {aw_!r}")

    # assemble lines
    lines, k = [], 0
    for li_global, (s, li, text) in enumerate(disp, start=1):
        ws = []
        for w in text.split():
            _, st, en = src[k]; k += 1
            ws.append({"word": w, "start": round(st, 3), "end": round(en, 3)})
        lines.append({"line": li_global, "section": s["name"], "text": text, "words": ws})

    # corrections: {line: {word_index: {start, end}}} (1-based line, 0-based word)
    cf = T / "corrections.yaml"
    corr = yaml.safe_load(cf.read_text()) if cf.exists() else {}
    for item in (corr or {}).get("words", []):
        L = lines[item["line"] - 1]; wi = item["word_index"]
        w = L["words"][wi]
        assert norm(w["word"]) == norm(item["word"]), (w, item)
        w["start"], w["end"] = item["start"], item["end"]
        w["corrected"] = item.get("note", True)
        # keep the fill continuous: a moved start/end re-clamps the neighbouring word
        if wi > 0 and L["words"][wi - 1]["end"] > w["start"]:
            L["words"][wi - 1]["end"] = w["start"]
        if wi + 1 < len(L["words"]) and L["words"][wi + 1]["start"] < w["end"]:
            L["words"][wi + 1]["start"] = w["end"]

    for L in lines:
        L["start"] = L["words"][0]["start"]
        L["end"] = L["words"][-1]["end"]
        prev = None
        for w in L["words"]:
            assert w["end"] > w["start"], w
            if prev:
                assert w["start"] >= prev["end"] - 1e-6, (prev, w)
            prev = w

    words_flat = [
        {"line": L["line"], "section": L["section"], "word_index": i, "word": w["word"],
         "start": w["start"], "end": w["end"]}
        for L in lines for i, w in enumerate(L["words"])
    ]
    meta = {"clip_id": "53a274a7-0a8f-4bdf-9440-114826948bdf", "duration_s": DURATION,
            "bpm": BPM, "key": analysis.get("key"), "timing_source": src_name,
            "note": "Times in seconds on the song clock, before lyric_offset_ms."}
    (T / "lyrics_words.json").write_text(json.dumps(
        {"meta": meta, "lines": lines, "words": words_flat}, indent=1, ensure_ascii=False) + "\n")

    # LRC (enhanced: per-word <mm:ss.xx> tags)
    def ts(t):
        m, s = divmod(t, 60); return f"{int(m):02d}:{s:05.2f}"
    lrc = ["[ti:Second Law]", "[ar:jadewang]", f"[length:{ts(DURATION)}]", ""]
    for L in lines:
        body = " ".join(f"<{ts(w['start'])}>{w['word']}" for w in L["words"])
        lrc.append(f"[{ts(L['start'])}]{body} <{ts(L['end'])}>")
    (T / "lyrics.lrc").write_text("\n".join(lrc) + "\n")

    # sections: boundaries from vocal entries
    by = {}
    for L in lines:
        by.setdefault(L["section"], []).append(L)
    v1, c1, v2, c2, out = (by[n] for n in ("verse1", "chorus1", "verse2", "chorus2", "outro"))
    tail = analysis.get("ending_start")
    bounds = [
        ("intro", "", 0.0, v1[0]["start"]),
        ("verse1", "VERSE 1", v1[0]["start"], c1[0]["start"]),
        ("chorus1", "CHORUS", c1[0]["start"], c1[-1]["end"]),
        ("instrumental", "INSTRUMENTAL", c1[-1]["end"], v2[0]["start"]),
        ("verse2", "VERSE 2", v2[0]["start"], c2[0]["start"]),
        ("chorus2", "CHORUS", c2[0]["start"], c2[-1]["end"]),
        ("gap", "", c2[-1]["end"], out[0]["start"]),
        ("outro", "OUTRO", out[0]["start"], out[-1]["end"]),
        ("ending", "", out[-1]["end"], DURATION),
    ]
    # countdowns before section entries that follow >= 4 s of no singing (verse1, verse2, outro)
    countdowns, prev_end = [], 0.0
    for L in lines:
        first_in_section = L["line"] == by[L["section"]][0]["line"]
        if first_in_section and L["start"] - prev_end >= 4.0:
            countdowns.append({"before_line": L["line"], "end": L["start"],
                               "start": round(L["start"] - 4 * beat, 3),
                               "dots": [round(L["start"] - (4 - i) * beat, 3) for i in range(4)]})
        prev_end = L["end"]

    pf = T / "sections_params.yaml"
    params = yaml.safe_load(pf.read_text()) if pf.exists() else {}
    sections = []
    for name, label, a, b in bounds:
        entry = {"name": name, "label": label, "start": round(a, 3), "end": round(b, 3),
                 "lines": [L["line"] for L in by.get(name, [])],
                 "line_starts": [L["start"] for L in by.get(name, [])]}
        entry.update((params.get("sections") or {}).get(name, {}))
        sections.append(entry)
    doc = {
        "song": meta,
        "beat_s": round(beat, 4),
        "sections": sections,
        "countdowns": countdowns,
        "energy_notes": analysis.get("energy_notes", []),
        "layers": (params or {}).get("layers", []),
        "footage": (params or {}).get("footage", []),
    }
    hdr = ("# GENERATED by timing/build_timing.py from lyrics_words.json + sections_params.yaml.\n"
           "# Edit sections_params.yaml (visual params, footage hooks) or corrections.yaml (timing), then rebuild.\n")
    (T / "sections.yaml").write_text(hdr + yaml.safe_dump(doc, sort_keys=False, width=120))
    print(f"ok: {len(lines)} lines, {len(words_flat)} words, {len(countdowns)} countdowns, source={src_name}")


if __name__ == "__main__":
    main()
