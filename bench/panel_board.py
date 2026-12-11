# The front panel's cost per timer call, measured on the board. MicroPython; run it
# beside the live sketch (it uses the running one, sys.modules['sketch']):
#
#     uv run mpremote resume run bench/panel_board.py
#
# It pauses the panel's timer, makes the timer's calls itself (sketch.service(), one
# every PANEL_PERIOD_MS) with the garbage collector off, and puts the timer back. With
# the collector off nothing is freed, so gc.mem_alloc() before and after counts every
# byte the calls allocated: the number that decides how often the ~300 ms collections
# come. It also times one gc.collect() and one gc.mem_free().
#
# Each run prints, per scenario: us a call (mean and worst), bytes allocated a call, and
# redraws. MIDI that arrives meanwhile is handled as usual and counts too, so run it once
# with the sequencer stopped and once while it plays. It plays no notes and changes no sound;
# the screen may show the saver for a few seconds.
import gc
import sys
import time

CALLS = 75           # per scenario: ~5 s at the panel's 66 ms


def measure(sk, label, calls, before=None):
    rig = sk.rig[0]
    period = getattr(sk, 'PANEL_PERIOD_MS', 66)
    shows = [0]
    show_strips = sk.show_strips       # service() sends redraws through it (strips) or fb.show()

    def counting_strips(*a):
        shows[0] += 1
        return show_strips(*a)
    sk.show_strips = counting_strips
    fb = rig.fb
    if fb is not None:
        show = fb.show

        def counting_show(*a):
            shows[0] += 1
            return show(*a)
        fb.show = counting_show
    gc.collect()
    gc.disable()
    total = worst = 0
    try:
        start = gc.mem_alloc()
        for i in range(calls):
            if before is not None:
                before(rig)
            t0 = time.ticks_us()
            sk.service()
            dt = time.ticks_diff(time.ticks_us(), t0)
            total += dt
            if dt > worst:
                worst = dt
            time.sleep_ms(period)
        allocated = gc.mem_alloc() - start
    finally:
        gc.enable()
        sk.show_strips = show_strips
        if fb is not None:
            del fb.show              # back to the class's show()
    print('%-8s %7d us/call  worst %6d us  %6d B/call  %3d redraws in %d calls'
          % (label, total // calls, worst, allocated // calls, shows[0], calls))


def force_redraw(rig):
    rig.panel.dirty = True


def main():
    sk = sys.modules.get('sketch')
    if sk is None or sk.rig[0] is None:
        print('no running sketch with a panel')
        return
    print('sketch', getattr(sk, 'VERSION', '?'), ' free', gc.mem_free(), 'B')
    warm = getattr(sk.rig[0], 'warm_ms', None)
    if warm is not None:
        print('panel warm-up at boot: %d ms in %d calls' % (warm, getattr(sk.rig[0], 'warm_calls', 0)))
    t = sk.timer[0]
    if t is not None:
        # deinit() doesn't stop it on this firmware (hardware.md), so give it a callback that
        # does nothing; loop() still sees timer[0], so it won't call service() itself
        import machine
        t.init(period=sk.PANEL_PERIOD_MS, mode=machine.Timer.PERIODIC, callback=lambda _t: None)
    rig = sk.rig[0]
    last_input = rig.panel.last_input
    try:
        measure(sk, 'as is', CALLS)
        measure(sk, 'redraw', CALLS, force_redraw)
        rig.panel.last_input = time.ticks_ms() - sk.ui.SAVER_MS - 1
        measure(sk, 'saver', CALLS)
    finally:
        rig.panel.last_input = last_input
        rig.panel.dirty = True
        if t is not None:
            sk.timer[0] = sk.start_timer()
    t0 = time.ticks_us()
    gc.mem_free()
    t1 = time.ticks_us()
    gc.collect()
    t2 = time.ticks_us()
    print('gc.mem_free() %d us   gc.collect() %d us   free %d B'
          % (time.ticks_diff(t1, t0), time.ticks_diff(t2, t1), gc.mem_free()))


main()
