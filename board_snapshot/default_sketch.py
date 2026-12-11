# AMYboard Sketch
# Code put here runs first, then loop(tick) is called every 32nd note,
# starting on a bar downbeat. tick is AMY's sequencer tick, so it can go
# straight into amy.send(ticks=...). For 32nd-note counting divide it:
# step = tick // amyboard.TICKS_PER_STEP  (step % 32 == 0 on a downbeat).
import amyboard, amy

def loop(tick):
    pass

# Do not edit. Set automatically by the knobs on AMYboard Online.
_auto_generated_knobs = """
"""
