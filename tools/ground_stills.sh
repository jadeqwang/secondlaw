#!/bin/sh
# Stills across the whole song for the ground_grain_plate hook -> out/stills/ground_<label>_<t>.png
# (intro, every line start, instrumental, outro, final fade). Run from the project root: sh tools/ground_stills.sh [workers]
PY=${PY:-../.venv/bin/python}
W=${1:-8}
{
for t in 0 3 12 22.4; do echo intro $t; done
$PY -c "import json; [print('line%02d' % L['line'], L['start']) for L in json.load(open('timing/lyrics_words.json'))['lines']]"
for t in 85 100 115; do echo instr $t; done
for t in 177.5 200 205; do echo outro $t; done
for t in 210.5 212.5 214.0 214.5 216.4; do echo fade $t; done
} | xargs -P "$W" -L 1 sh -c '"$0" -m engine.render --at "$2" --out "out/stills/ground_$1_$(printf %07.3f "$2").png" 2>&1 | grep sha256' "$PY"
