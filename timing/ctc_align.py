#!/usr/bin/env python3
"""Second forced aligner: wav2vec2 CTC (torchaudio MMS_FA), per line, same
Suno-seeded windows as align.py. Character-level emissions at 20 ms, so word
boundaries are tighter than Whisper's on sung audio. Output:
timing/raw/ctc_align.json. Run: python timing/ctc_align.py
"""
import json, re, sys
from pathlib import Path
import numpy as np, torch, torchaudio
ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "timing"; sys.path.insert(0, str(T))
import align  # display_lines, suno_lines, load_vocals, SR, PAD

def main():
    lines = align.display_lines(); sl = align.suno_lines(lines)
    y = align.load_vocals(); dur = len(y) / align.SR
    b = torchaudio.pipelines.MMS_FA
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = b.get_model(with_star=False).to(dev).eval()
    dic = b.get_dict(star=None)
    res = []
    for i, ((sec, text), ws) in enumerate(zip(lines, sl)):
        s0, s1 = ws[0][1], ws[-1][2]
        prev_end = sl[i-1][-1][2] if i else 0.0
        nxt = sl[i+1][0][1] if i + 1 < len(sl) else dur
        a = max(s0 - align.PAD, (prev_end + s0) / 2, 0.0); bb = min(s1 + align.PAD, (s1 + nxt) / 2, dur)
        seg = torch.from_numpy(y[int(a*align.SR):int(bb*align.SR)]).to(dev)[None]
        with torch.inference_mode():
            em, _ = model(seg)
        em = torch.log_softmax(em, -1)
        words = [re.sub(r"[^a-z]", "", w.lower()) for w in text.split()]
        toks = [dic[c] for w in words for c in w]
        ali, scores = torchaudio.functional.forced_align(em, torch.tensor([toks], device=dev), blank=0)
        spans = torchaudio.functional.merge_tokens(ali[0], scores[0].exp())
        ratio = seg.shape[1] / em.shape[1] / align.SR
        out, k = [], 0
        for dw, w in zip(text.split(), words):
            sp = spans[k:k+len(w)]; k += len(w)
            out.append({"word": dw, "start": round(a + sp[0].start*ratio, 3), "end": round(a + sp[-1].end*ratio, 3),
                        "score": round(float(np.mean([s.score for s in sp])), 3)})
        res.append({"line": i+1, "section": sec, "text": text, "window": [round(a,3), round(bb,3)], "words": out})
        print(f"{i+1:2d} " + " ".join(f"{w['word']}@{w['start']:.2f}-{w['end']:.2f}" for w in out))
    (T/"raw/ctc_align.json").write_text(json.dumps({"model": "torchaudio MMS_FA (wav2vec2 CTC)", "lines": res}, indent=1)+"\n")

if __name__ == "__main__":
    main()
