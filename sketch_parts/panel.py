# deepfield sketch part: the front panel glue (ui.py draws; this feeds it and runs the timer).
# Bundled after sketch.py by bench/bundle.py into the one file the board runs: it shares
# sketch.py's names and imports, and imports nothing itself.

# ---- Front panel glue ----
# The timer calls service() ~15 times a second. MicroPython stops everything for ~300 ms to
# collect garbage when its heap fills, and while it does on_midi can't take a program change
# or a CC. So the panel's calls allocate as little as they can: panel_state() fills one dict
# in place, the redraw check compares a reused list, and values the sounds decide are worked
# out again only when the sounds, the tempo or a CC change. collect_garbage() then chooses
# when the collections come (see there).

class PanelRig:
    """The panel's hardware and bookkeeping. Every hardware call is guarded: a fault turns
    that piece off and the sketch plays on."""

    def __init__(self, display, encoder, now):
        self.fb = display
        # draw straight onto the display's framebuf (it has blit, which the sprites need);
        # display.show() then pushes it out on the background I2C task
        raw = getattr(display, '_fb', None)
        self.canvas = raw if raw is not None else display
        # the SSD1327 driver under amyboard.display: show_strips() sends it only the strips
        # that changed (the firmware's show() sends one band from the top change to the bottom)
        hw = getattr(display, '_hw', None)
        self.strips = hw if hw is not None and hasattr(hw, '_shadow') else None
        self.enc = encoder
        self.panel = ui.Panel(PAD_BANK, LEAD_BANK, now)
        self.pos = encoder.read(0) if encoder else 0
        self.calls = 0
        # what the screen showed last (screen_look, then the panel's signature), to skip
        # identical redraws; two lists, swapped after a redraw, so a call builds none
        self.look = [None] * LOOK_SIZE
        self.shown = [None] * LOOK_SIZE
        self.splash_until = now + ui.SPLASH_MS   # the boot screen stays up this long
        self.led_raw = None        # the panel's last LED color, and that scaled by LED_LEVEL
        self.led_scaled = None
        self.led_rgb = None        # what the LED was last set to
        # every sprite the panel will want, made a few per call from boot (PANEL_WARM_MS)
        self.warm = ui.warm_jobs(PAD_BANK, LEAD_BANK, VERSION) if display is not None else []
        self.warm_next = 0
        self.warm_ms = 0           # how long the warm-up took, in ms of timer calls (bench/panel_board.py)
        self.warm_calls = 0

    def service(self, tick, now):
        """One timer call: read the knob, act, redraw if anything visible changed."""
        actions = None
        state = panel_read(now)
        if self.enc:
            try:
                pos = self.enc.read(0)
                delta, self.pos = pos - self.pos, pos
                if delta:
                    actions = self.panel.turn(delta, state, now)
                self.enc.poll_button_events()
                event = self.enc.button_event()
                while event:
                    if event[1] == amyboard.PRESS:
                        done = self.panel.press(state, now)
                    elif event[1] == amyboard.HELD:
                        done = self.panel.hold(state, now)
                    else:
                        done = None
                    if done:
                        actions = done if actions is None else actions + done
                    event = self.enc.button_event()
            except Exception as e:
                print('encoder off:', e)
                self.enc = None
        if actions:
            for action in actions:
                do_panel_action(action)
            state = panel_read(now)
        self.calls += 1
        self.panel.tick(now)
        drew = False
        if self.fb and now >= self.splash_until:
            # mid-hop the creature redraws every other call; otherwise every few calls. While an
            # edit is open only the knob redraws: no animation, MIDI light or tempo, so dialling
            # in a value is snappy (2026-12-10)
            due = self.calls % (2 if self.panel.animating(state, now) else PANEL_REDRAW_TICKS) == 0
            if self.panel.dirty or (due and not self.panel.editing):
                panel_read_screen(tick)
                look = self.look
                screen_look(state, look, self.panel.page)
                self.panel.signature_into(state, now, look, SCREEN_LOOK_SIZE)
                if self.panel.dirty or look != self.shown:
                    try:
                        self.panel.draw(self.canvas, state, now)
                        if self.strips is not None:
                            show_strips(self.fb, self.strips)
                        else:
                            self.fb.show()
                        self.look, self.shown = self.shown, look
                        drew = True
                    except Exception as e:
                        print('display off:', e)
                        self.fb = None
        if self.enc and self.enc.leds:
            rgb = self.panel.led(state, now)
            if rgb is not self.led_raw:
                self.led_raw = rgb
                self.led_scaled = (int(rgb[0] * LED_LEVEL), int(rgb[1] * LED_LEVEL), int(rgb[2] * LED_LEVEL))
            rgb = self.led_scaled
            if rgb != self.led_rgb:
                try:
                    self.enc.led(0, rgb[0], rgb[1], rgb[2])
                    self.led_rgb = rgb
                except Exception:
                    pass
        if self.warm and not drew:
            self.warm_step()

    def warm_step(self):
        """Make warm-up sprites for up to PANEL_WARM_MS; when the last is made, ask for a
        garbage collection (the warm-up's leftovers) at the next quiet moment."""
        start = now_ms()
        jobs = self.warm
        while self.warm_next < len(jobs):
            ui.warm(jobs[self.warm_next])
            self.warm_next += 1
            if now_ms() - start >= PANEL_WARM_MS:
                break
        self.warm_ms += now_ms() - start
        self.warm_calls += 1
        if self.warm_next >= len(jobs):
            self.warm = None
            gc_wanted[0] = True


SHOW_STRIP_ROWS = 8   # the screen goes out in strips of this many rows: only strips that changed are sent
SSD1327_SET_COL_ADDR, SSD1327_SET_ROW_ADDR = 0x15, 0x75   # the panel's window commands (its datasheet; ssd1327.py)


def show_strips(display, hw):
    """amyboard.display.show(), sending only the SHOW_STRIP_ROWS strips that changed. The
    firmware's show() sends one band from the topmost changed row to the bottommost, so the
    header's MIDI light and the hopping creature made nearly every redraw a full 8 KB: ~180 ms
    on the 400 kHz bus the knob shares, and the knob's reads waited behind it (board,
    2026-12-10: 35 ms a timer call reading the knob, the timer busy 99% of the time while the
    sequencer played). Same picture; the transfer still runs on the firmware's background I2C task."""
    if display._bg:
        import tulip
        err = tulip.i2c_bg_errors()
        if err != display._last_bg_err:      # a queued write failed: the panel may not match the shadow
            display._last_bg_err = err
            hw._shadow_valid = False
    if not hw._shadow_valid:
        hw.show(True)
        return
    buf, shadow = memoryview(hw.buffer), memoryview(hw._shadow)
    step = (hw.width // 2) * SHOW_STRIP_ROWS
    n = len(buf) // step
    i = 0
    while i < n:
        a = i * step
        if buf[a:a + step] == shadow[a:a + step]:
            i += 1
            continue
        j = i + 1
        while j < n and buf[j * step:(j + 1) * step] != shadow[j * step:(j + 1) * step]:
            j += 1
        end = j * step
        hw.write_cmd(SSD1327_SET_COL_ADDR)
        hw.write_cmd(hw.col_addr[0])
        hw.write_cmd(hw.col_addr[1])
        hw.write_cmd(SSD1327_SET_ROW_ADDR)
        hw.write_cmd(hw.row_addr[0] + i * SHOW_STRIP_ROWS)
        hw.write_cmd(hw.row_addr[0] + j * SHOW_STRIP_ROWS - 1)
        hw.write_data(buf[a:end])
        shadow[a:end] = buf[a:end]
        i = j


def do_panel_action(action):
    if action[0] == 'load':
        part, name = action[1], action[2]
        bank = PAD_BANK if part == 'pad' else LEAD_BANK
        switch_part(PAD_CHANNEL if part == 'pad' else LEAD_CHANNEL, bank.index(name) + FIRST_PROGRAM)
    elif action[0] == 'cc':
        set_cc(action[1], action[2])
    elif action[0] == 'cv':
        set_route(action[1], action[2], action[3])
    elif action[0] == 'cv_input':
        set_cv_input(action[1], action[2])


# Loaded as sketch_good: the loader's fallback, because the pushed sketch wouldn't load. The
# panel flags it with an icon in the header's top corner (2026-12-10).
FALLBACK = __name__ == 'sketch_good'
panel_values = {'version': VERSION, 'fallback': FALLBACK}   # the panel's state: one dict, refilled by panel_read() each call
panel_derived = [None] * 10    # the pad, lead, tempo and CCs 74-77, 71, 91 and 93 the derived values are for
panel_pad_base = [0.0]         # the pad's cutoff with no CV, in Hz


def panel_state(tick, now):
    """Everything the panel shows, read fresh, in one dict that's refilled each call."""
    state = panel_read(now)
    panel_read_screen(tick)
    return state


def panel_read(now):
    """What every timer call needs: CV, CPU, notes, the clock, and the values the playing
    sounds make of the CCs and tempo (worked out again only when one of those changes).
    panel_read_screen() adds the rest when the screen may redraw."""
    s = panel_values
    try:
        cpu = float(amy.render_load())
    except Exception:
        cpu = 0.0
    key = panel_derived
    pad_name, lead_name = playing['pad'], playing['lead']
    if (pad_name != key[0] or lead_name != key[1] or tempo[0] != key[2]
            or ccs.get(CC_BRIGHTNESS, -1) != key[3] or ccs.get(CC_ECHO_THROW, -1) != key[4]
            or ccs.get(CC_MOVEMENT, -1) != key[5] or ccs.get(CC_GRIT, -1) != key[6]
            or ccs.get(CC_PAD_CUTOFF, -1) != key[7] or ccs.get(CC_REVERB, -1) != key[8]
            or ccs.get(CC_CHORUS, -1) != key[9]):
        key[0], key[1], key[2] = pad_name, lead_name, tempo[0]
        key[3], key[4] = ccs.get(CC_BRIGHTNESS, -1), ccs.get(CC_ECHO_THROW, -1)
        key[5], key[6] = ccs.get(CC_MOVEMENT, -1), ccs.get(CC_GRIT, -1)
        key[7] = ccs.get(CC_PAD_CUTOFF, -1)
        key[8], key[9] = ccs.get(CC_REVERB, -1), ccs.get(CC_CHORUS, -1)
        pad, lead = PADS[pad_name], LEADS[lead_name]
        echo_now = throw_echo(ccs.get(CC_ECHO_THROW, 0))
        panel_pad_base[0] = pad['cutoff_hz'] * 2 ** (PAD_CUTOFF_OCT * centered(ccs.get(CC_PAD_CUTOFF, 64)))
        s['pad'], s['lead'] = pad_name, lead_name
        s['pad_q'] = pad['resonance']
        s['lead_cutoff'] = lead['cutoff_hz'] * 2 ** bright_oct(lead, ccs.get(CC_BRIGHTNESS, 64))
        s['lead_q'] = lead['resonance']
        s['pad_voice'] = pad['voice']
        s['pad_voices'] = CHORD_VOICES if pad['voice'] == 'chord' else PAD_VOICES
        s['pad_drift_oct'] = 0.0 if pad['voice'] == 'chord' else pad['lfo_oct'] * movement_depth(ccs.get(CC_MOVEMENT, 64))
        s['echo_level'], s['echo_feedback'] = echo_now[0], echo_now[1]
        s['echo_ms'] = echo_ms(SPACE_ECHO_DIV, tempo[0])
        s['grit_drive'] = lead_drive(lead, ccs.get(CC_GRIT, 0))
        s['reverb_level'] = reverb_level(ccs.get(CC_REVERB, 0))
        s['chorus_level'] = chorus_level(ccs.get(CC_CHORUS, 0))
    s['ccs'] = ccs
    s['bpm'] = tempo[0]
    s['pad_notes'], s['lead_notes'] = len(held[PAD_CHANNEL]), len(held[LEAD_CHANNEL])
    s['lead_note_ms'] = lead_note_ms[0]
    s['cpu'], s['cv'] = cpu, cv_now
    s['cv_routing'] = routing
    s['cv_inputs'] = cv_inputs
    s['clock'] = clock_source[0]
    s['midi_flash'] = now - last_midi_ms[0] < MIDI_FLASH_MS
    return s


def panel_read_screen(tick):
    """The rest of the state, for a redraw: the pad's cutoff under CV and the drift phase."""
    s = panel_values
    s['pad_cutoff'] = panel_pad_base[0] * 2 ** (CV_CUTOFF_RANGE_OCT * cv_shift(route(routing, 'cutoff'), cv_now))
    s['drift_phase'] = (tick % DRIFT_TICKS) / DRIFT_TICKS_F


def screen_look(state, out, page):
    """The visible values, rounded to what the screen can show, into out[:SCREEN_LOOK_SIZE].
    The home screen shows CV only as its star count, so CV noise there doesn't redraw it
    (2026-12-09); the System page shows the volts, and the CV page where they put each route."""
    ccs_ = state['ccs']
    out[0], out[1] = state['pad'], state['lead']
    out[2], out[3] = ccs_.get(CC_BRIGHTNESS, -1), ccs_.get(CC_ECHO_THROW, -1)
    out[4], out[5] = ccs_.get(CC_MOVEMENT, -1), ccs_.get(CC_GRIT, -1)
    out[6], out[7] = state['bpm'], state['clock']
    out[8] = ui.star_count(state['pad_cutoff'])
    out[10] = state['midi_flash']
    out[13], out[14] = ccs_.get(CC_PAD_CUTOFF, -1), ccs_.get(CC_REVERB, -1)
    out[15] = ccs_.get(CC_CHORUS, -1)
    out[9] = int(state['cpu'] * 100) if page == 'info' else None   # CPU: the System page only
    if page == 'info':                    # volts (home shows CV only as stars)
        cv = state['cv']
        out[11], out[12] = int(cv[0] * 50), int(cv[1] * 50)
    elif page == 'cv':                    # the CV page shows them to 0.1 V (#48)
        cv = state['cv']
        out[11], out[12] = round(cv[0] * 10), round(cv[1] * 10)
    else:
        out[11] = out[12] = None
    ins = state['cv_inputs']
    out[16], out[17] = ins[0], ins[1]


MIDI_FLASH_MS = 300     # the header's MIDI light stays lit this long after a message (long enough to be drawn)
TICKS_PER_32ND = 6   # AMY sequencer ticks per loop() call (48 PPQ / 8); amyboard.TICKS_PER_STEP on the board
DRIFT_TICKS = DRIFT_BARS * 32 * TICKS_PER_32ND   # sequencer ticks in one drift cycle (the panel's dunes)
DRIFT_TICKS_F = float(DRIFT_TICKS)
SCREEN_LOOK_SIZE = 18   # values screen_look() writes
LOOK_SIZE = SCREEN_LOOK_SIZE + ui.SIGNATURE_SIZE if ui is not None else 0
PANEL_WARM_MS = 20      # warm-up work per timer call at most, in ms (a redraw takes 20-60)

rig = [None]


def start_panel():
    """Find the screen and encoder; draw the splash. Without them, return None and play on."""
    if ui is None:
        return None
    try:
        display = amyboard.display
        if getattr(display, 'available', False) is not True:
            display = None
    except Exception:
        display = None
    try:
        enc = amyboard.encoder()
        n = getattr(enc, 'encoders', 0)
        if not (isinstance(n, int) and n > 0):
            enc = None
    except Exception:
        enc = None
    if display is None and enc is None:
        return None
    if display is not None:
        try:
            ui.draw_splash(display, VERSION)    # drawn directly: one picture, not worth sprites
            display.show()
        except Exception as e:
            print('display off:', e)
            display = None
    try:
        import framebuf

        def make_sprite(w, h):
            return framebuf.FrameBuffer(bytearray(((w + 1) // 2) * h), w, h, framebuf.GS4_HMSB)
        ui.MAKE_SPRITE = make_sprite
    except Exception:
        pass                    # text is drawn directly: slower, same picture
    return PanelRig(display, enc, now_ms())


service_calls = [0]
push_quiet = [False]      # set by scripts/push.sh: the timer skips its work so the USB link keeps up (a restart clears it)
panel_fails = [0]
overloads = [0, None]     # failsafes since boot, and when (ms) the last one tripped while its rebuild waits
timer = [None]
# Garbage collection. A collection stops everything for ~300 ms on this heap (~4.5 MB in
# PSRAM, measured 2026-12-09) however much garbage there is: it marks everything live and
# sweeps the whole heap, and MicroPython has no smaller, incremental kind. So the cost is
# per collection, and the aims are fewer of them (allocate less) and better timing: rather
# than let MicroPython collect when the heap runs out, at any moment, collect_garbage()
# collects when the heap is nearly full and no program change or CC has just come in.
# gc.threshold() wouldn't help: it only makes collections come sooner, each as long.
# gc.mem_free() walks the heap too: 48 ms on the board (2026-12-09), so it only runs when quiet.
# Under a steady run of changes there's no check, and MicroPython collects by itself when the
# heap runs out, as before.
GC_CHECK_CALLS = 75           # timer calls between quiet checks (~5 s)
GC_HEADROOM = 512 * 1024      # bytes free below which a quiet check collects
gc_wanted = [False]           # collect at the next quiet check (set when the panel's warm-up ends)
gc_seen = [None] * 6          # the pad, lead and CCs 74-77 at the last check


def on_overload(load_pct):
    """AMY's failsafe tripped (called through MicroPython's scheduler, after the reset).
    The firmware's own handler stops the sketch; this one leaves it running and has
    service() rebuild the sounds once the warning tones are over."""
    overloads[0] += 1
    overloads[1] = now_ms() & MS_MASK
    print('CPU overload (%d%%): rebuilding the sounds' % load_pct)


def rebuild_messages(playing, ccs, tempo_bpm, routing=None, cv=(0.0, 0.0)):
    """After a failsafe: everything boot sends, for the sounds now selected, with the CV routing
    and the CCs re-applied."""
    return (boot_messages(playing['pad'], playing['lead'], tempo_bpm, routing)
            + expression_messages(ccs, playing, routing, cv))


def rebuild_after_overload(now):
    tripped = overloads[1]
    if tripped is None or (now - tripped) & MS_MASK < REBUILD_AFTER_MS:
        return
    overloads[1] = None
    for notes in held.values():
        notes.clear()                 # the failsafe cut them
    cv_sent.clear()
    send_all(rebuild_messages(playing, ccs, tempo[0], routing, cv_now))
    load_tables()                     # the failsafe's reset frees AMY's sample memory too


def listen_for_overload():
    import tulip
    tulip.amy_overload_callback(on_overload)


def collect_garbage():
    """Collect now if the heap is nearly full (or a collection was asked for) and nothing
    changed since the last check: no program change, no expression CC, from the sequencer or the
    knob. Changes come in runs (a sweep, a pattern change), so a quiet ~5 s is a fair bet
    that the next ~300 ms will be quiet too."""
    seen = gc_seen
    current = (playing['pad'], playing['lead'], ccs.get(CC_BRIGHTNESS, -1), ccs.get(CC_ECHO_THROW, -1),
           ccs.get(CC_MOVEMENT, -1), ccs.get(CC_GRIT, -1))
    quiet = True
    for i in range(6):
        if seen[i] != current[i]:
            seen[i] = current[i]
            quiet = False
    if not quiet:
        return                # don't even look: gc.mem_free() itself takes ~48 ms
    if gc_wanted[0] or gc.mem_free() < GC_HEADROOM:
        gc_wanted[0] = False
        gc.collect()


def service(_timer=None):
    """Every PANEL_PERIOD_MS: follow the clock's tempo, and run the panel. Off the sequencer,
    so the panel keeps working while the sequencer is stopped (its Stop stops ours)."""
    if push_quiet[0]:
        return     # while the sequencer plays, the panel's redraws starve the USB link and a push times out
    service_calls[0] += 1
    read_cv()
    try:
        follow_cv()
    except Exception as e:
        print('CV error:', e)
    try:
        clock_sample(amy.sequencer_ticks(), now_ms())     # read together: a late call is still a true pair
        if service_calls[0] % TEMPO_FIT_CALLS == 0:
            follow_tempo_fit()
    except Exception as e:
        print('tempo error:', e)
    if overloads[1] is not None:
        rebuild_after_overload(now_ms())
    r = rig[0]
    if r is not None:
        try:
            r.service(last_tick[0], now_ms())
            panel_fails[0] = 0
            if routing_dirty[0] and not (r.panel.page == 'cv' and r.panel.editing):
                save_routing()     # once a CV page edit closes
        except Exception as e:   # the panel must never stop the sketch
            panel_fails[0] += 1
            if panel_fails[0] >= PANEL_MAX_FAILS:
                rig[0] = None     # a panel that keeps failing is switched off, not left to flood the console
                print('panel off after %d errors:' % PANEL_MAX_FAILS, e)
    if service_calls[0] % GC_CHECK_CALLS == 0:
        collect_garbage()


def start_timer():
    """Run service() on a hardware timer; None if there isn't one (loop() then runs it)."""
    try:
        import machine
        t = machine.Timer(PANEL_TIMER)
        t.init(period=PANEL_PERIOD_MS, mode=machine.Timer.PERIODIC, callback=service)
        return t
    except Exception as e:
        print('timer unavailable, panel follows the sequencer:', e)
        return None
