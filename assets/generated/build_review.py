"""Builds assets/generated/manifest.json, review/keyframes.html, review/keyframes_grid.png
from keyframes/jobs.json (prompts), keyframes/codex_log.jsonl (generation log) and keyframes/qc.json
(QC verdicts keyed by file path). Run: uv run --with pillow --with pyyaml python assets/generated/build_review.py"""
import json, pathlib, html, yaml
from PIL import Image, ImageDraw, ImageFont
R = pathlib.Path(__file__).resolve().parents[2]
G = R/"assets/generated"
jobs = {j["id"]: j for j in json.loads((G/"keyframes/jobs.json").read_text())}
log = [json.loads(l) for l in (G/"keyframes/codex_log.jsonl").read_text().splitlines() if l.strip()]
qc = json.loads((G/"keyframes/qc.json").read_text()) if (G/"keyframes/qc.json").exists() else {}
shots = yaml.safe_load((R/"shots.yaml").read_text())["shots"]
MODEL = (G/"keyframes/MODEL.txt").read_text().strip() if (G/"keyframes/MODEL.txt").exists() else "gpt-image (exact version not reported by Codex image tool)"
tr = lambda s: '–'.join(str(x) for x in s['time_range'])
entries = []
for e in log:
    j = jobs[e["id"]]; q = qc.get(e["path"], {})
    status = q.get("status", "pending_artist_review")
    entries.append(dict(
        id=e["path"].split("/")[-1][:-4], shot_id=j["shot_id"], variant=j["variant"], frame=j["frame"],
        path=str(pathlib.Path(e["path"]).relative_to("assets/generated")), provider="openai gpt-image via Codex CLI 0.171.0 (codex exec, built-in image tool)",
        model=MODEL, prompt=j["positive"], negative_prompt=j["negative_prompt"],
        prompt_as_sent=j["prompt"], seed=None,
        parameters=dict(size=f'{e["width"]}x{e["height"]}', quality="high (requested)", format="png", requested="landscape 16:9"),
        source_keyframe=None, codex_source_file=e["source"], date="2026-11-27",
        approval_status=status, qc_notes=q.get("notes", "")))
(G/"manifest.json").write_text(json.dumps(dict(
    note="Keyframes only. No video generated; awaiting artist approval on review/keyframes.html.",
    style_prompt="style/prompt.txt", assets=entries), indent=2))
# --- HTML contact sheet
rv = R/"review"; rv.mkdir(exist_ok=True)
css = """body{background:#0A0908;color:#E8F1FF;font-family:Georgia,serif;margin:2em}h1{color:#F3E3B0}
h2{color:#F3E3B0;border-top:1px solid #333;padding-top:1em}.meta{opacity:.75;max-width:70em}
.row{display:flex;flex-wrap:wrap;gap:16px}.card{width:420px}.card img{width:420px;display:block;border:1px solid #333}
.lab{font-family:monospace;margin:4px 0}.rej{opacity:.45}.rej .lab{color:#D2412F}label{color:#F3E3B0}
details{opacity:.6;font-size:12px}"""
h = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Second Law: generated keyframes for review</title><style>{css}</style></head><body>",
     "<h1>Second Law: generated keyframes (artist review)</h1>",
     "<p class='meta'>Tick <b>approve</b> under each frame you want turned into video (or note which variant per shot). No video has been generated. "
     "Rejected frames (failed automated/visual QC) are shown dimmed at the end of each shot for transparency. Click an image to open it at full size. "
     "Times are approximate (provisional section timing).</p>"]
for s in shots:
    es = [e for e in entries if e["shot_id"] == s["id"]]
    es.sort(key=lambda e: (e["approval_status"] != "pending_artist_review", e["frame"] == "end", e["id"]))
    h.append(f"<h2>{s['id']}</h2><p class='meta'><b>Section:</b> {html.escape(str(s['section']))} &middot; <b>time</b> {tr(s)} s &middot; "
             f"<b>duration</b> {s['duration_s']} &middot; <b>reused by full video:</b> {s['reused_by_full_video']}<br><b>Purpose:</b> {html.escape(s['purpose'])}<br>"
             f"<b>Karaoke use:</b> {html.escape(s['karaoke_usage'])} ({html.escape(s['layer_position'])})</p><div class='row'>")
    for e in es:
        rej = e["approval_status"] == "rejected_by_qc"
        lab = f"{e['shot_id']}/{e['variant']}" + (" (END frame)" if e["frame"] == "end" else " (start)")
        src = "../assets/generated/" + e["path"]
        h.append(f"<div class='card{' rej' if rej else ''}'><a href='{src}'><img src='{src}' loading='lazy'></a><div class='lab'>{lab} &middot; {e['parameters']['size']}</div>"
                 + (f"<div class='lab'>REJECTED: {html.escape(e['qc_notes'])}</div>" if rej else
                    f"<label><input type='checkbox'> approve</label> <label><input type='checkbox'> reject</label><div class='lab'>QC: {html.escape(e['qc_notes'])}</div>")
                 + f"<details><summary>prompt</summary>{html.escape(e['prompt'])}</details></div>")
    h.append("</div>")
h.append("</body></html>")
(rv/"keyframes.html").write_text("\n".join(h))
# --- PNG grid (non-rejected only)
font = lambda n: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", n)
TW, TH, LH, PAD, COLS = 480, 270, 30, 12, 4
rows = []
for s in shots:
    es = [e for e in entries if e["shot_id"] == s["id"] and e["approval_status"] != "rejected_by_qc"]
    es.sort(key=lambda e: (e["frame"] == "end", e["id"]))
    rows.append((s, es))
H = sum(50 + ((len(es) + COLS - 1) // COLS) * (TH + LH + PAD) for _, es in rows) + 60
W = COLS * (TW + PAD) + PAD
im = Image.new("RGB", (W, H), (10, 9, 8)); d = ImageDraw.Draw(im)
d.text((PAD, 15), "Second Law: generated keyframes, pending artist review (no video yet)", fill=(243, 227, 176), font=font(24))
y = 60
for s, es in rows:
    d.text((PAD, y + 10), f"{s['id']}  |  {s['section']}  |  {tr(s)} s", fill=(243, 227, 176), font=font(20)); y += 50
    for i, e in enumerate(es):
        x = PAD + (i % COLS) * (TW + PAD); yy = y + (i // COLS) * (TH + LH + PAD)
        t = Image.open(G/e["path"]).convert("RGB"); t.thumbnail((TW, TH)); im.paste(t, (x, yy))
        d.text((x, yy + TH + 4), f"{e['shot_id']}/{e['variant']}" + (" END" if e["frame"] == "end" else ""), fill=(232, 241, 255), font=font(16))
    y += ((len(es) + COLS - 1) // COLS) * (TH + LH + PAD)
im.save(rv/"keyframes_grid.png")
print(len(entries), "entries;", sum(e["approval_status"] == "rejected_by_qc" for e in entries), "rejected")
