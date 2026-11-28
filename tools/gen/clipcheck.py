"""Automatic checks for a take: keyframe match (MAD at 160x90), hard cuts (frame-to-frame MAD spikes),
horizontal optical-flow direction per 0.5 s (negative dx = leftward motion on screen).
Usage: $PY tools/gen/clipcheck.py SHOT TAKE_N"""
import sys, os, json, av, numpy as np, cv2
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from shots import SHOTS
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
shot, k = sys.argv[1], int(sys.argv[2])
side = json.load(open(f"{R}/assets/generated/video/{shot}/take_{k}.json"))
with av.open(f"{R}/assets/generated/video/{shot}/take_{k}.mp4") as c:
    fr = [f.to_image() for f in c.decode(video=0)]
sm = lambda im: np.asarray(im.convert("RGB").resize((160, 90)), dtype=np.float32)
# compare against the keyframes this take was actually made from (spec), not the current SHOTS entry
sp = json.load(open(f"{R}/{side['spec']}"))["input"]
src = lambda key: sp.get(key) or next((c["image_url"]["url"] for c in sp.get("content", []) if c.get("role") == {"image": "first_frame", "last_frame_image": "last_frame"}[key]), None)
A = sm(Image.open(os.path.join(R, src("image")[5:]))); B = sm(Image.open(os.path.join(R, src("last_frame_image")[5:])))
j = [float(np.abs(sm(fr[i + 1]) - sm(fr[i])).mean()) for i in range(len(fr) - 1)]
med = float(np.median(j)); cuts = [(i, round(v, 1)) for i, v in enumerate(j) if v > max(8, 6 * med)]
g = [cv2.cvtColor(np.asarray(f.resize((480, 270))), cv2.COLOR_RGB2GRAY) for f in fr]
fps = len(fr) / (side.get("probe", {}).get("duration") or 10)
dx = []
for i in range(0, len(g) - 2, max(1, int(fps / 2))):
    fl = cv2.calcOpticalFlowFarneback(g[i], g[i + 2], None, 0.5, 3, 15, 3, 5, 1.2, 0)
    m = np.hypot(fl[..., 0], fl[..., 1]) > 0.5
    dx.append(round(float(fl[..., 0][m].mean()) if m.mean() > 0.002 else 0.0, 2))
res = dict(frames=len(fr), size=fr[0].size, first_vs_start=round(float(np.abs(sm(fr[0]) - A).mean()), 1),
           last_vs_end=round(float(np.abs(sm(fr[-1]) - B).mean()), 1), median_jump=round(med, 2), cuts=cuts,
           flow_dx_per_half_s=dx)
print(json.dumps(res))
