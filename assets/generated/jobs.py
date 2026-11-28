# Builds keyframe job list (prompts) -> keyframes/jobs.json. Prompt = locked POSITIVE + shot text.
import json, pathlib
root = pathlib.Path(__file__).resolve().parents[2]
txt = (root/"style/prompt.txt").read_text()
pos = txt.split("POSITIVE:")[1].split("NEGATIVE:")[0].strip()
neg = txt.split("NEGATIVE:")[1].strip()
COMP = " Wide 16:9 landscape composition, asymmetric, no centred radial layout."
S = {
 "intro_grains_fall": [
  ("v1","start","A single mineral pigment grain of ochre falls slowly through deep warm-black darkness toward a thin horizontal line of pale-gold light near the lower third; a faint vertical light streak traces its fall; mostly empty dark frame."),
  ("v2","start","Three tiny grains of lapis, cinnabar and ochre pigment falling at different heights through warm-black darkness, each trailing a hair-thin cool-white light line, a faint pale-gold horizon line of light below, sparse and quiet."),
  ("v3","start","Close view: a small cluster of ground cinnabar and gold-leaf grains suspended mid-fall above a dark sandy surface, one thin pale-gold light line skimming the surface, deep shadows, almost empty frame."),
  ("end","end","The same single ochre pigment grain has landed on a thin horizontal line of pale-gold light near the lower third; from the point of contact a few faint, thin, off-centre arcs of light linework spread sideways along the line like a seismograph trace; a few loose grains scattered on the dark ground."),
 ],
 "pigment_texture_plates": [
  ("v1_lapis","start","Flat top-down macro texture plate, edge to edge, of ground lapis lazuli pigment sand, varied grain sizes, darker and lighter blue crystals, a few gold-leaf flecks, even lighting, no objects, no pattern, no composition centre."),
  ("v2_cinnabar","start","Flat top-down macro texture plate, edge to edge, of ground cinnabar red mineral pigment sand, varied grain sizes, a few ochre and gold-leaf flecks, even lighting, no objects, no pattern, no composition centre."),
  ("v3_malachite","start","Flat top-down macro texture plate, edge to edge, of ground malachite green mineral pigment sand, varied grain sizes, banded light and dark green crystals, a few gold-leaf flecks, even lighting, no objects, no pattern."),
  ("v4_ochre","start","Flat top-down macro texture plate, edge to edge, of ground yellow ochre mineral pigment sand mixed with gold-leaf flecks, varied grain sizes, even lighting, no objects, no pattern, no composition centre."),
 ],
 "ground_grain_plate": [
  ("v1","start","Top-down view of an empty, very dark warm-black wooden board surface with a sparse uneven dusting of stray mineral pigment grains (a few lapis, cinnabar, malachite, ochre specks) and faint fine scratches, mostly dark, even dim lighting, no objects, no light lines."),
  ("v2","start","Top-down view of a very dark warm-black matte stone surface with fine black sand texture, a few stray coloured pigment grains drifting in one corner, faint dust, mostly dark and uniform, no objects, no pattern, one hair-thin faint pale-gold scratch line."),
 ],
 "instrumental_pigment_wind": [
  ("v1","start","Side view: a dense gust of mixed mineral pigment grains (lapis, cinnabar, malachite, ochre, gold flecks) lifting off a dark board on the left and streaming to the right across the frame on a steady wind, grains in sharp focus, thin pale-gold light threads trailing behind the stream."),
  ("v2","start","Wide view: several long ribbons of coloured pigment sand blown left to right across warm-black darkness, ribbons breaking apart into loose grains, thin cool-white light lines tracing the wind's path, granular, matte."),
  ("v3","start","Low angle along a dark sandy surface: grains of cinnabar and ochre pigment being lifted by wind in a low drift moving right, sand texture in foreground, faint thin pale-gold linework outlining the drift's former shape behind it."),
  ("end","end","Same wind, later: only a thin sparse drift of a few coloured pigment grains still blowing left to right across warm-black darkness, most of the frame empty, faint thin pale-gold light threads remain where the dense stream had been."),
 ],
 "verse2_cell_division_light": [
  ("v1","start","Abstract diagram drawn only in thin glowing pale-gold and cool-white light lines on warm black: a single round cell outline with a faint inner nucleus circle, slightly off-centre to the left, like a line drawing on an astronomical survey plate, a scatter of fine pigment grains on the dark ground, no photograph, no microscopy."),
  ("v2","start","Abstract light-line drawing on warm black: one round cell outline beginning to pinch in the middle into a figure-eight, drawn with thin pale-gold glowing lines and faint cool-white construction lines, placed right of centre, fine pigment grain texture on the ground."),
  ("v3","start","Abstract light-line drawing on warm black: a cell outline caught mid-division, two nuclei pulling apart with faint thin spindle lines between them, all drawn in hair-thin pale-gold and cool-white light, a few lapis and malachite pigment grains dusted at the edges, asymmetric placement."),
  ("end","end","Abstract light-line drawing on warm black: a loose irregular cluster of many small round cell outlines (several generations of division, uneven sizes, not in a circle or grid) drawn in hair-thin pale-gold and cool-white light, some fainter than others like older traces, fine pigment grain texture."),
 ],
 "outro_braided_river": [
  ("v1","start","Aerial top-down view of a wide braided river across dark gravel plains, the many braided channels rendered as thin glowing pale-gold light lines on warm black, faint ochre and lapis sediment grains on the gravel bars, like a survey chart, flowing left to right."),
  ("v2","start","Aerial view of a braided river delta at dusk reduced to linework: interlacing channels drawn in hair-thin cool-white and pale-gold light over near-black granular ground, a few channels brighter than others, sparse pigment sediment, flowing diagonally."),
  ("v3","start","High aerial view of braided glacial river channels splitting and rejoining across a dark plain, channels glowing faint pale gold like etched lines on an astronomical plate, gravel bars textured with dark mineral grains, tiny malachite and ochre specks."),
  ("end","end","The same aerial braided river drawn as thin pale-gold light lines on warm black, but the flow has moved: one new main channel now glows brightest on a new path, the old channels are faint dim traces, sediment grains on the dark gravel bars."),
 ],
}
jobs=[]
for shot, vs in S.items():
  for vid, kind, text in vs:
    p = f"{pos} {text}{COMP} Avoid: {neg}"
    jobs.append(dict(id=f"{shot}/{vid}", shot_id=shot, variant=vid, frame=kind,
      path=f"assets/generated/keyframes/{shot}/{shot}__{vid}.png",
      shot_text=text, prompt=p, positive=pos+" "+text+COMP, negative_prompt=neg))
(root/"assets/generated/keyframes/jobs.json").write_text(json.dumps(jobs,indent=1))
print(len(jobs))
