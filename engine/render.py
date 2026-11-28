"""Render CLI.

  python -m engine.render --at 1:23                 single still -> out/stills/still_01m23.000s.png
  python -m engine.render --at 1:23 --dump-layers   + each layer as RGBA PNG
  python -m engine.render --layers                  every layer -> layers/<id>.mov (ProRes 4444, alpha)
                                                    + lossless base cache (layers/_cache) for compositing
  python -m engine.render --layers --base-only      only the base cache (no ProRes export): enough for
                                                    --composite after a change to a hook below the lyrics
  python -m engine.render --composite               base cache + lyrics (+ layers above) + grade -> out/picture.mp4
  python -m engine.render --full                    --layers then --composite
  python -m engine.render --direct                  full-res picture in one in-memory pass (no layer files)
  python -m engine.render --preview                 half resolution, 12 fps, guide audio -> out/preview.mp4
Options: --config, --workers, --width/--height (resolution override), --layer-format png|prores,
         --frames A:B (subset, for tests), --set key=value (config override, YAML value).
Frames are rendered in fixed chunks by worker processes; every frame depends only on
(frame index, config, timing files, seeds), so chunks are independent and any frame re-renders alone.
"""
from __future__ import annotations

import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")  # we parallelise across frames; keep each worker single-threaded

import ctypes

try:  # keep large numpy buffers in the heap: avoids mmap/munmap page-fault churn per frame (~25% faster)
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-3, 1 << 30)  # M_MMAP_THRESHOLD
    _libc.mallopt(-1, 1 << 31)  # M_TRIM_THRESHOLD
except OSError:
    pass

import argparse
import json
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.config import load_project, parse_time_arg  # noqa: E402
from engine import compose as C  # noqa: E402

CHUNK = 96


def write_png(path, rgb_or_rgba):
    import cv2
    a = rgb_or_rgba
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if a.shape[-1] == 4:
        cv2.imwrite(str(path), cv2.cvtColor(a, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 3])
    else:
        cv2.imwrite(str(path), cv2.cvtColor(a, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 3])


def parse_overrides(args):
    ov = {}
    if args.width and args.height:
        ov.setdefault("output", {}).update(width=args.width, height=args.height)
    if args.fps:
        ov.setdefault("output", {})["fps"] = args.fps
    for kv in args.set or []:
        k, v = kv.split("=", 1)
        d = ov
        ks = k.split(".")
        for kk in ks[:-1]:
            d = d.setdefault(kk, {})
        d[ks[-1]] = yaml.safe_load(v)
    return ov


# ----------------------------------------------------------------------------- ffmpeg writers
def ff_writer(path, W, H, fps, kind, pix_in="rgb24", crf=16, preset="slow", maxrate=None):
    common = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", pix_in, "-s", f"{W}x{H}",
              "-r", f"{fps:g}", "-i", "-"]
    if kind == "h264":
        enc = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
               "-x264-params", "keyint=96:min-keyint=96:scenecut=0", "-threads", "2", "-tune", "grain",
               *(["-maxrate", str(maxrate[0]), "-bufsize", str(maxrate[1])] if maxrate else []),
               "-profile:v", "high", "-level", "4.2",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    elif kind == "lossless":
        enc = ["-c:v", "libx264rgb", "-qp", "0", "-preset", "ultrafast", "-threads", "1"]
    elif kind == "prores":
        enc = ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-qscale:v", "10",
               "-vendor", "apl0", "-threads", "1"]
    else:
        raise ValueError(kind)
    return subprocess.Popen(common + enc + [str(path)], stdin=subprocess.PIPE)


def ff_reader(path, W, H):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE)


def concat(parts, out):
    lst = Path(out).with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(out)], check=True)
    lst.unlink()


# ----------------------------------------------------------------------------- workers
_G = {}


def _init(config, overrides):
    import cv2
    cv2.setNumThreads(1)
    p = load_project(config, overrides)
    _G["p"] = p
    _G["comp"] = C.Compositor(p)


def _chunks(n_frames, frames=None):
    a, b = frames if frames else (0, n_frames)
    out = []
    for c0 in range((a // CHUNK) * CHUNK, b, CHUNK):
        out.append((c0 // CHUNK, max(a, c0), min(b, c0 + CHUNK)))
    return out


def _layers_chunk(job):
    ci, f0, f1, layer_dir, fmt, ids, top_only = job
    comp = _G["comp"]
    W, H, fps = comp.W, comp.H, comp.fps
    layer_dir = Path(layer_dir)
    cache = layer_dir / "_cache"
    writers = {}
    if fmt == "prores":
        for lid in ids:
            (layer_dir / lid / "chunks").mkdir(parents=True, exist_ok=True)
            writers[lid] = ff_writer(layer_dir / lid / "chunks" / f"c{ci:04d}.mov", W, H, fps, "prores", "rgba")
    base_w = None if top_only else ff_writer(cache / f"base_{ci:04d}.mkv", W, H, fps, "lossless")
    t0 = time.time()
    for f in range(f0, f1):
        ctx = comp.ctx(f)
        lays = {}
        if not top_only:
            base = comp.base(ctx, lays)
            base_w.stdin.write(base.tobytes())
        for L in comp.stack[comp.split:]:
            lays[L["id"]] = comp.render_layer(L, ctx)
        for lid in ids:
            u8 = C.to_straight_rgba_u8(lays.get(lid), H, W)
            if fmt == "prores":
                writers[lid].stdin.write(u8.tobytes())
            else:
                write_png(layer_dir / lid / f"{lid}_{f:05d}.png", u8)
    for w in list(writers.values()) + ([base_w] if base_w else []):
        w.stdin.close()
        w.wait()
    comp.close()
    return ci, f1 - f0, time.time() - t0


def _composite_chunk(job):
    ci, f0, f1, cache_dir, out_dir, write_hashes = job
    comp = _G["comp"]
    W, H, fps = comp.W, comp.H, comp.fps
    enc = _G["p"].cfg.get("encode", {})
    rd = ff_reader(Path(cache_dir) / f"base_{ci:04d}.mkv", W, H)
    # the cache chunk holds exactly frames f0..f1 (same chunking as the layers pass)
    wr = ff_writer(Path(out_dir) / f"pic_{ci:04d}.mp4", W, H, fps, "h264",
                   crf=enc.get("crf", 16), preset=enc.get("preset", "slow"), maxrate=(enc["maxrate"], enc.get("bufsize", enc["maxrate"])) if enc.get("maxrate") else None)
    hashes = []
    t0 = time.time()
    for f in range(f0, f1):
        buf = rd.stdout.read(W * H * 3)
        base = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        final = comp.top(comp.ctx(f), base)
        wr.stdin.write(final.tobytes())
        if write_hashes:
            hashes.append((f, C.frame_hash(final)))
    rd.stdout.close()
    rd.wait()
    wr.stdin.close()
    wr.wait()
    comp.close()
    return ci, hashes, time.time() - t0


def _direct_chunk(job):
    """In-memory render (no layer files, no cache): final frames straight to H.264."""
    ci, f0, f1, out_dir, final_quality = job
    comp = _G["comp"]
    enc = _G["p"].cfg.get("encode", {})
    if final_quality:
        mr = (enc["maxrate"], enc.get("bufsize", enc["maxrate"])) if enc.get("maxrate") else None
        wr = ff_writer(Path(out_dir) / f"pic_{ci:04d}.mp4", comp.W, comp.H, comp.fps, "h264",
                       crf=enc.get("crf", 16), preset=enc.get("preset", "slow"), maxrate=mr)
    else:
        wr = ff_writer(Path(out_dir) / f"pic_{ci:04d}.mp4", comp.W, comp.H, comp.fps, "h264", crf=20,
                       preset="veryfast")
    hashes = []
    for f in range(f0, f1):
        img = comp.frame(f)
        wr.stdin.write(img.tobytes())
        if final_quality:
            hashes.append((f, C.frame_hash(img)))
    wr.stdin.close()
    wr.wait()
    comp.close()
    return ci, hashes


def run_pool(fn, jobs, config, overrides, workers):
    ctx = mp.get_context("fork")
    with ctx.Pool(workers, initializer=_init, initargs=(config, overrides)) as pool:
        res = []
        for i, r in enumerate(pool.imap_unordered(fn, jobs)):
            res.append(r)
            print(f"  chunk {i + 1}/{len(jobs)}", end="\r", flush=True)
        print()
    return res


# ----------------------------------------------------------------------------- commands
def cmd_at(args, overrides):
    p = load_project(args.config, overrides)
    comp = C.Compositor(p)
    t = parse_time_arg(args.at)
    f = int(round(t * p.fps))
    lays = {} if args.dump_layers else None
    t0 = time.time()
    img = comp.frame(f, lays)
    dt = time.time() - t0
    out = Path(args.out) if args.out else ROOT / "out/stills" / f"still_{int(t // 60):02d}m{t % 60:06.3f}s.png"
    write_png(out, img)
    if lays:
        for lid, lay in lays.items():
            write_png(out.with_name(out.stem + f"__{lid}.png"), C.to_straight_rgba_u8(lay, p.H, p.W))
    comp.close()
    print(f"{out}  frame {f}  t={f / p.fps:.3f}s  {dt:.2f}s  sha256={C.frame_hash(img)[:16]}")
    return out


def cmd_layers(args, overrides):
    p = load_project(args.config, overrides)
    comp = C.Compositor(p)
    # footage hooks are already files: they go into the base cache but get no ProRes export of their own
    # unless the hook says `export_layer: true` (saves ~1.5 GB per 40 s clip)
    ids = [] if args.base_only else args.layer_ids.split(",") if args.layer_ids else [
        L["id"] for L in comp.stack if L.get("kind") != "footage" or L.get("export_layer", False)]
    layer_dir = ROOT / "layers"
    cache = layer_dir / "_cache"
    # only layers at/above the lyrics requested (e.g. --layer-ids lyrics): keep the base cache as is
    top_ids = {L["id"] for L in comp.stack[comp.split:]}
    top_only = set(ids) <= top_ids and not args.base_only
    if not top_only:
        if cache.exists() and not args.frames:
            shutil.rmtree(cache)
        cache.mkdir(parents=True, exist_ok=True)
    frames = tuple(int(x) for x in args.frames.split(":")) if args.frames else None
    jobs = [(ci, a, b, str(layer_dir), args.layer_format, ids, top_only) for ci, a, b in _chunks(p.n_frames, frames)]
    t0 = time.time()
    print(f"layers pass: {len(jobs)} chunks, {args.workers} workers, {p.W}x{p.H}@{p.fps:g}")
    res = run_pool(_layers_chunk, jobs, args.config, overrides, args.workers)
    if args.layer_format == "prores":
        for lid in ids:
            parts = sorted((layer_dir / lid / "chunks").glob("c*.mov"))
            concat(parts, layer_dir / f"{lid}.mov")
            shutil.rmtree(layer_dir / lid)
    meta = dict(W=p.W, H=p.H, fps=p.fps, n_frames=p.n_frames, frames=frames, chunk=CHUNK,
                stack=[L["id"] for L in comp.stack], split=comp.split,
                sections_mtime=os.path.getmtime(p.path(p.cfg["timing"]["sections"])),
                timing_source=p.sections_doc["song"].get("timing_source"))
    if not top_only:
        (cache / "meta.json").write_text(json.dumps(meta, indent=1))
    el = time.time() - t0
    print(f"layers pass done in {el:.1f}s ({sum(r[1] for r in res)} frames)")
    return el


def cmd_composite(args, overrides):
    p = load_project(args.config, overrides)
    cache = ROOT / "layers/_cache"
    meta = json.loads((cache / "meta.json").read_text())
    assert (meta["W"], meta["H"], meta["fps"]) == (p.W, p.H, p.fps), "base cache is for another format: run --layers"
    frames = tuple(int(x) for x in args.frames.split(":")) if args.frames else None
    chunk_dir = ROOT / "out/_chunks"
    if chunk_dir.exists():
        shutil.rmtree(chunk_dir)
    chunk_dir.mkdir(parents=True)
    jobs = [(ci, a, b, str(cache), str(chunk_dir), True) for ci, a, b in _chunks(p.n_frames, frames)]
    t0 = time.time()
    print(f"composite pass: {len(jobs)} chunks, {args.workers} workers")
    res = run_pool(_composite_chunk, jobs, args.config, overrides, args.workers)
    parts = [chunk_dir / f"pic_{ci:04d}.mp4" for ci, _, _ in sorted(_chunks(p.n_frames, frames))]
    out = ROOT / (args.out or "out/picture.mp4")
    if frames:
        out = out.with_name(out.stem + f"_{frames[0]}_{frames[1]}.mp4")
    concat(parts, out)
    hashes = sorted(h for r in res for h in r[1])
    (ROOT / ("out/frame_hashes.txt" if not frames else f"out/frame_hashes_{frames[0]}_{frames[1]}.txt")).write_text("".join(f"{f} {h}\n" for f, h in hashes))
    shutil.rmtree(chunk_dir)
    el = time.time() - t0
    print(f"composite pass done in {el:.1f}s -> {out}")
    return el


def cmd_preview(args, overrides):
    ov = dict(overrides)
    p0 = load_project(args.config, ov)
    ov = C_merge(ov, {"output": {"width": p0.W // 2, "height": p0.H // 2, "fps": 12}})
    p = load_project(args.config, ov)
    frames = tuple(int(x) for x in args.frames.split(":")) if args.frames else None
    chunk_dir = ROOT / "out/_preview_chunks"
    if chunk_dir.exists():
        shutil.rmtree(chunk_dir)
    chunk_dir.mkdir(parents=True)
    jobs = [(ci, a, b, str(chunk_dir), False) for ci, a, b in _chunks(p.n_frames, frames)]
    t0 = time.time()
    run_pool(_direct_chunk, jobs, args.config, ov, args.workers)
    pic = chunk_dir / "picture.mp4"
    concat([chunk_dir / f"pic_{j[0]:04d}.mp4" for j in jobs], pic)
    from engine import encode
    audio = encode.mix_audio(p, "guide")
    out = ROOT / (args.out or "out/preview.mp4")
    encode.mux(pic, audio, out, p, bitrate="192k")
    shutil.rmtree(chunk_dir)
    print(f"preview done in {time.time() - t0:.1f}s -> {out}")


def cmd_direct(args, overrides):
    """Full-resolution picture in one pass, straight from memory (no layer export, no cache)."""
    p = load_project(args.config, overrides)
    frames = tuple(int(x) for x in args.frames.split(":")) if args.frames else None
    chunk_dir = ROOT / "out/_direct_chunks"
    if chunk_dir.exists():
        shutil.rmtree(chunk_dir)
    chunk_dir.mkdir(parents=True)
    jobs = [(ci, a, b, str(chunk_dir), True) for ci, a, b in _chunks(p.n_frames, frames)]
    t0 = time.time()
    print(f"direct pass: {len(jobs)} chunks, {args.workers} workers")
    res = run_pool(_direct_chunk, jobs, args.config, overrides, args.workers)
    out = ROOT / (args.out or "out/picture_direct.mp4")
    concat([chunk_dir / f"pic_{j[0]:04d}.mp4" for j in jobs], out)
    hashes = sorted(h for r in res for h in r[1])
    (ROOT / "out/frame_hashes_direct.txt").write_text("".join(f"{f} {h}\n" for f, h in hashes))
    shutil.rmtree(chunk_dir)
    el = time.time() - t0
    print(f"direct pass done in {el:.1f}s -> {out}")
    return el


def C_merge(a, b):
    from engine.config import deep_merge
    return deep_merge(a, b)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/karaoke.yaml")
    ap.add_argument("--at")
    ap.add_argument("--out")
    ap.add_argument("--dump-layers", action="store_true")
    ap.add_argument("--layers", action="store_true")
    ap.add_argument("--layer-format", default="prores", choices=["prores", "png"])
    ap.add_argument("--layer-ids")
    ap.add_argument("--base-only", action="store_true", help="with --layers: rebuild only the base cache")
    ap.add_argument("--composite", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--direct", action="store_true", help="full-res picture straight from memory (no layers)")
    ap.add_argument("--frames")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 1))
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--fps", type=float)
    ap.add_argument("--set", action="append")
    args = ap.parse_args(argv)
    ov = parse_overrides(args)
    if args.at:
        return cmd_at(args, ov)
    timings = {}
    if args.layers or args.full:
        timings["layers"] = cmd_layers(args, ov)
    if args.composite or args.full:
        timings["composite"] = cmd_composite(args, ov)
    if args.direct:
        timings["direct"] = cmd_direct(args, ov)
    if args.preview:
        cmd_preview(args, ov)
    if timings:
        tf = ROOT / "out/render_times.json"
        old = json.loads(tf.read_text()) if tf.exists() else {}
        old.update({k: round(v, 1) for k, v in timings.items()})
        tf.write_text(json.dumps(old, indent=1))
    if not (args.at or args.layers or args.full or args.composite or args.preview or args.direct):
        ap.print_help()


if __name__ == "__main__":
    main()
