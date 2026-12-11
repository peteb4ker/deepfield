"""The desk bench: run sketch.py off the board.

  loader    load sketch.py against a stub `amy` (to inspect what it sends) or
            the real AMY engine (to hear it), with firmware modules stubbed
  analysis  measurements on rendered audio (numpy only, no AMY)
  scores    what each kind of patch plays when auditioned
  sim       drive the desktop AMY engine: boot the sketch, CV1, notes, MIDI, render
  audition  render every patch to WAV and measure it
  live      play the sketch through the Mac's audio, from a score or from MIDI

Run it with `uv run python -m bench --help`.
"""
