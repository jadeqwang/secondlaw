# Second Law - karaoke video. One command: `make all`.
PY      ?= ../.venv/bin/python
CONFIG  ?= configs/karaoke.yaml
WORKERS ?= 12
AT      ?= 1:23


.PHONY: all timing layers base lyrics-layer composite encode preview still stills test verify clean

all: timing layers composite encode          ## timing build -> layers -> composite -> 3 MP4s

timing:                                      ## rebuild timing/sections.yaml (+ lrc/json) from the timing sources
	$(PY) timing/build_timing.py

layers:                                      ## every layer -> layers/<id>.mov (ProRes 4444 + alpha) + base cache
	$(PY) -m engine.render --config $(CONFIG) --layers --workers $(WORKERS)

base:                                        ## only the base cache (no ProRes layer export; footage/plate hook changes)
	$(PY) -m engine.render --config $(CONFIG) --layers --base-only --workers $(WORKERS)

lyrics-layer:                                ## re-export only layers/lyrics.mov (base cache untouched)
	$(PY) -m engine.render --config $(CONFIG) --layers --layer-ids lyrics --workers $(WORKERS)

composite:                                   ## base cache + lyrics + grade -> out/picture.mp4 (lyrics-only re-render)
	$(PY) -m engine.render --config $(CONFIG) --composite --workers $(WORKERS)

encode:                                      ## mux the picture with the three audio mixes
	$(PY) -m engine.encode --config $(CONFIG)

preview:                                     ## half resolution, 12 fps, guide audio -> out/preview.mp4
	$(PY) -m engine.render --config $(CONFIG) --preview --workers $(WORKERS)

still:                                       ## make still AT=1:23
	$(PY) -m engine.render --config $(CONFIG) --at $(AT)

stills:                                      ## legibility contact sheet at every line start
	$(PY) -m engine.contact --config $(CONFIG)

test:                                        ## symmetry test (geometry)
	$(PY) -m pytest -q tests

clean:
	rm -rf layers/*.mov layers/_cache out/_chunks out/_preview_chunks
