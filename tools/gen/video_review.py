"""Second Law: video takes -> manifest.json["video"] + review/clips.html.
Reads assets/generated/video/<shot>/take_N.json (vgen sidecars) and verdicts.json ({"<shot>/take_N": {"verdict","notes"}}).
Also measures how close the clip's first/last frames are to the start/end keyframes (mean abs diff, 0-255, at 160x90).
NOTE: assets/generated/build_review.py rewrites manifest.json without the "video" section; re-run this script after it.
Run: . tools/gen/env.sh; $PY tools/gen/video_review.py"""
import glob, html, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shots import SHOTS
import numpy as np, av
from PIL import Image
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
G = os.path.join(R, "assets/generated"); V = os.path.join(G, "video")
verd = json.load(open(os.path.join(V, "verdicts.json"))) if os.path.exists(os.path.join(V, "verdicts.json")) else {}

def small(im): return np.asarray(im.convert("RGB").resize((160, 90), Image.BILINEAR), dtype=np.float32)
def ends(mp4):
    with av.open(mp4) as c:
        fr = [f.to_image() for f in c.decode(video=0)]
    return fr[0], fr[-1]

recs = []
for side_p in sorted(glob.glob(os.path.join(V, "*", "take_*.json"))):
    if side_p.endswith(".spec.json"): continue
    s = json.load(open(side_p)); shot, k = s["shot"], s["take"]; key = f"{shot}/take_{k}"
    spec = json.load(open(os.path.join(R, s["spec"])))
    sh = SHOTS[shot]
    rec = dict(id=f"{shot}__video_take_{k}", shot_id=shot, take=k, state=s["state"],
               path=os.path.relpath(os.path.join(R, s["file"]), G) if s.get("file") else None,
               contact_sheet=f"video/{shot}/take_{k}_sheet.jpg" if s.get("file") else None,
               spec=os.path.relpath(os.path.join(R, s["spec"]), G),
               provider="Cloudflare unified AI catalog via relay Worker rare-earth-v3-relay (KV queue, Wrangler OAuth)",
               model=s["model"], params={k2: v for k2, v in spec["input"].items() if k2 not in ("prompt", "image", "last_frame_image")},
               prompt=spec["input"]["prompt"], motion_text=sh["motion"] if sh["motion"] in spec["input"].get("prompt", "") else "(earlier round; see prompt)",
               selected=verd.get(key, {}).get("notes", "").startswith("SELECTED"),
               source_keyframes=dict(start=os.path.relpath(os.path.join(R, sh["image"]), G), end=os.path.relpath(os.path.join(R, sh["last"]), G)),
               job=s["job"], est_cost_usd=s["est_usd"], cost_basis=s["est_basis"], refunded=bool(s.get("refunded")),
               probe=s.get("probe"), date="2026-11-27", error=s.get("error"),
               verdict=verd.get(key, {}).get("verdict", "pending"), review_notes=verd.get(key, {}).get("notes", ""),
               approval_status="pending_artist_review")
    if s.get("file"):
        a, b = ends(os.path.join(R, s["file"]))
        rec["frame_match_mad"] = dict(first_vs_start=round(float(np.abs(small(a) - small(Image.open(os.path.join(R, sh["image"])))).mean()), 1),
                                      last_vs_end=round(float(np.abs(small(b) - small(Image.open(os.path.join(R, sh["last"])))).mean()), 1))
    recs.append(rec)
m = json.load(open(os.path.join(G, "manifest.json")))
m["video"] = recs
m["video_note"] = "Video takes (start keyframe -> end keyframe). Spend log: video/spend.jsonl. Built by tools/gen/video_review.py."
json.dump(m, open(os.path.join(G, "manifest.json"), "w"), indent=2, ensure_ascii=False)
# review page
rows = []
for r in recs:
    if not r["path"]: 
        rows.append(f"<section><h2>{r['shot_id']} take {r['take']}</h2><p>state: {html.escape(r['state'])} {html.escape(r.get('error') or '')}</p></section>"); continue
    rows.append(f"""<section><h2>{r['shot_id']} &middot; take {r['take']} &middot; verdict: {html.escape(r['verdict'])}</h2>
<div class=row><figure><img src="../assets/generated/{r['source_keyframes']['start']}"><figcaption>start keyframe</figcaption></figure>
<figure><video src="../assets/generated/{r['path']}" controls loop muted preload=metadata></video><figcaption>{r['model']} {r['params'].get('resolution')} {r['params'].get('duration')} s, est ${r['est_cost_usd']}</figcaption></figure>
<figure><img src="../assets/generated/{r['source_keyframes']['end']}"><figcaption>end keyframe</figcaption></figure></div>
<p class=notes>{html.escape(r['review_notes'])}</p>
<details><summary>contact sheet / prompt</summary><img class=sheet src="../assets/generated/{r['contact_sheet']}"><p>{html.escape(r['prompt'])}</p></details></section>""")
open(os.path.join(R, "review/clips.html"), "w").write(f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Second Law: video clips</title>
<style>body{{background:#0A0908;color:#e8e0d0;font:14px/1.4 system-ui;margin:24px}}h2{{font-size:16px;color:#F3E3B0}}
.row{{display:grid;grid-template-columns:1fr 2fr 1fr;gap:12px;align-items:start}}figure{{margin:0}}img,video{{width:100%}}
figcaption{{font-size:12px;color:#aaa}}.sheet{{max-width:100%}}.notes{{color:#ddd}}section{{border-top:1px solid #333;padding:12px 0}}</style></head>
<body><h1>Second Law: generated clips (start keyframe &rarr; end keyframe)</h1>
<p>Each clip interpolates the approved start variant into the approved end frame. Other start variants can be generated on request.</p>
{''.join(rows)}</body></html>""")
print(len(recs), "takes ->", "manifest.json[video], review/clips.html")
