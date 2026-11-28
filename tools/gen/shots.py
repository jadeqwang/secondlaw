"""Second Law video shots: start keyframe -> end keyframe (bytedance/seedance-2.0 first+last frame).
Prompt = style/prompt.txt POSITIVE + motion text (from shots.yaml purpose/transition) + hard rules + 'Avoid:' NEGATIVE
(seedance-2.0 has no negative_prompt field). Start-variant choice and reasons: NOTES.md (2026-11-27 video entry)."""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_txt = open(os.path.join(_ROOT, "style/prompt.txt")).read()
POS = _txt.split("POSITIVE:")[1].split("NEGATIVE:")[0].strip()
NEG = _txt.split("NEGATIVE:")[1].strip()
RULES = ("No people, no faces, no hands, no text, no letters or numbers, no symmetric or radial layout, no mandala. "
         "Everything moves forward only, never reverses. Slow, calm, quiet motion. "
         "One single continuous unbroken shot: no cuts, no dissolves, no cross-fades, no scene change; every change happens gradually.")
KF = "assets/generated/keyframes"
MODEL = "bytedance/seedance-2.0"

MOTION = {
 "intro_grains_fall": dict(start="v1", end="end_r2", camera_fixed=True, text=(
  "Static locked-off camera. The single small ochre pigment grain falls slowly and steadily straight down through the dark, "
  "its faint vertical light streak trailing above it, and lands softly on the thin horizontal pale-gold light line. "
  "At the moment of contact a few faint, thin arcs of light linework ripple gently sideways along the line like a seismograph trace, "
  "then settle. The survey-plate arcs at the top left and the pigment heap at the lower left stay completely still. "
  "Only one grain moves; nothing else enters the frame.")),
 "instrumental_pigment_wind": dict(start="v1", end="end", camera_fixed=True, text=(
  # round 2 (take_1 dissolved dense->sparse at ~4.5 s and the second half drifted LEFT on screen)
  "Camera completely locked, no pan, no camera movement. A steady gentle wind blows from left to right for the whole shot. "
  "The coloured mineral pigment grains keep travelling rightward at a steady pace and leave through the right edge of the frame; "
  "fewer and fewer grains lift off at the left, so the stream thins gradually and evenly over the full ten seconds until only a sparse "
  "drift of a few grains remains, still moving left to right along faint thin pale-gold and cool-white light threads. "
  "Every grain moves rightward, never left, never back. The dark board at the bottom slowly darkens into black.")),
 "verse2_cell_division_light": dict(start="v2", end="end", camera_fixed=True, text=(
  # round 2 (take_1 hard-cut from the pinching cell to the end cluster at 4.0 s)
  "Static camera, flat diagram plane. Drawn only in hair-thin glowing pale-gold and cool-white light lines: the pinched figure-eight "
  "cell outline completes its division into two round cells, then each of those pinches and divides, and their daughters divide again, "
  "generation after generation; new small outlines keep budding outward from the first pair, a few more every second, so the loose "
  "irregular cluster of many cells of different sizes grows continuously and only fills the frame at the very end. Older outlines dim "
  "slightly like older traces. The pigment ground stays still. Lines stay thin, like a survey-plate line drawing; the cluster is "
  "irregular, never a circle, ring or grid.")),
 "outro_braided_river": dict(start="v3", end="end", camera_fixed=True, text=(
  # round 2 (take_1 hard-cut at 3.6 s and drifted away from the end frame)
  "Aerial top-down view, camera locked. Pale-gold light flows steadily downstream through the braided channels from the upper left "
  "toward the lower right. Over the full ten seconds the flow gradually changes course in place: one new main channel slowly brightens "
  "along a new path while the old channels slowly dim to faint traces. The light only flows forward downstream, never back. "
  "The dark gravel bars and pigment sediment stay still.")),
}

# take_1 (round 1) prompts are kept verbatim in assets/generated/video/<shot>/take_1.spec.json
SHOTS = {}
for _shot, _m in MOTION.items():
    SHOTS[_shot] = dict(
        model=MODEL, duration=10, aspect="16:9", camera_fixed=_m["camera_fixed"],
        image=f"{KF}/{_shot}/{_shot}__{_m['start']}.png", last=f"{KF}/{_shot}/{_shot}__{_m['end']}.png",
        start_variant=_m["start"], end_variant=_m["end"], motion=_m["text"],
        prompt=f"{POS} {_m['text']} {RULES} Avoid: {NEG}")
