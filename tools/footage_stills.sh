#!/bin/sh
# Stills inside each generated-footage hook's range (first/last moments, line starts) -> out/stills/footage_*.png
# Run from the project root: sh tools/footage_stills.sh [workers]
PY=${PY:-../.venv/bin/python}
W=${1:-8}
{
for t in 4.5 4.6 6 8 10.5 14 18 21 22.3 22.33 22.4; do echo intro $t; done
for t in 81.0 81.1 82 85 90 95 100 106 112 116.5 118.2 118.3; do echo wind $t; done
for t in 121.02 122 124 127 130.62 135 140.34 145 149.805 155.5 158.2 158.25; do echo cell $t; done
for t in 177.0 177.1 178.5 181 183.35 186 188 190.906 195 200 206 211 213.5 214.47 214.5; do echo river $t; done
} | xargs -P "$W" -L 1 sh -c '"$0" -m engine.render --at "$2" --out "out/stills/footage_$1_$(printf %07.3f "$2").png" 2>&1 | grep sha256' "$PY"
