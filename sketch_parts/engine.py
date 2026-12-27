# deepfield sketch part: talking to AMY. Boot, program changes, CCs, CV and the clock.
# Bundled after sketch.py by bench/bundle.py into the one file the board runs: it shares
# sketch.py's names and imports, and imports nothing itself.

def send_all(messages):
    for m in messages:
        amy.send(**m)


def load_tables():
    """Load the wavetables into AMY. One that fails is reported and its patches play a saw:
    a missing file never stops the boot."""
    folder = globals().get('DESK_TABLE_DIR', TABLE_DIR)     # bench/loader.py names the repo's folder
    for name in TABLES:
        try:
            amy.load_sample('%s/%s.wav' % (folder, name), preset=TABLES[name])
            missing_tables.discard(name)
        except Exception as e:
            missing_tables.add(name)
            print('wavetable unavailable:', name, e)


playing = {'pad': PAD_SOUND, 'lead': LEAD_SOUND}


ccs = {}   # expression CC -> last value received
routing = {}              # the CV routing: target -> [CV1 amount, CV1 offset, CV2 amount, CV2 offset] (%)
routing_dirty = [False]   # changed on the panel since it was last saved
cv_inputs = list(CV_INPUTS_DEFAULT)   # CV1, CV2 on (patched in on the CV page) or off
cv_now = [0.0, 0.0]       # CV1, CV2 in volts, read every timer call
cv_sent = {}              # CV-moved CC -> the value (with CV) it was last sent at


held = {PAD_CHANNEL: set(), LEAD_CHANNEL: set()}   # notes down on each part, for the panel
pedal_down = {PAD_CHANNEL: False, LEAD_CHANNEL: False}   # the sustain pedal on each part
tempo = [TEMPO_BPM]       # the tempo the sounds are timed to now
clock_source = ['int']    # 'ext' while MIDI clock drives the sequencer, 'int' on its own
clock_ticks = array.array('i', bytes(4 * TEMPO_RING))   # the samples: tick count...
clock_ms = array.array('i', bytes(4 * TEMPO_RING))      # ...and when it was read
# head (next slot), samples in the current fit, last tick, stopped since the last sample (0/1),
# off-line run length, its side (+1/-1), fresh fit (0/1: show it as soon as it spans TEMPO_FIRST_MS)
clock_state = [0, 0, -1, 0, 0, 0, 1]
# the last fit's line: the time (ms) and tick of its middle, and its slope as BPM x10 (0: none)
clock_line = [0, 0, 0]
last_tick = [0, 0]        # the sequencer tick loop() last saw (the panel's beat), and when (ms)
last_midi_ms = [0]
lead_note_ms = [-10 ** 9]   # when the last lead note started


def now_ms():
    try:
        return time.ticks_ms()
    except AttributeError:     # desktop Python
        return int(time.time() * 1000)


def track_notes(kind, channel, message):
    notes = held.get(channel)
    if notes is None or len(message) < 3:
        return
    if kind == 0x90 and message[2]:
        notes.add(message[1])
        if channel == LEAD_CHANNEL:
            lead_note_ms[0] = now_ms()    # the panel's creature hops
    elif kind in (0x80, 0x90):
        notes.discard(message[1])
    elif kind == 0xB0 and message[1] == MIDI_PEDAL:
        pedal_down[channel] = message[2] > 0
    elif kind == 0xB0 and message[1] in (MIDI_ALL_SOUND_OFF, MIDI_ALL_NOTES_OFF):
        if notes or pedal_down[channel]:
            cut_part(channel)


def switch_part(channel, program):
    """Program `program` on `channel`, with the CCs re-applied: from a PC or the panel."""
    global playing
    playing, messages = program_change(channel, program, playing, tempo[0], routing)
    if messages:
        messages += expression_messages(ccs, playing, routing, cv_now)
        held[channel].clear()     # a rebuild cuts the notes that were sounding, and lifts the pedal
        pedal_down[channel] = False
        cv_sent.clear()           # follow_cv() sends the CV-moved CCs afresh
    send_all(messages)


def cut_part(channel):
    """Silence a part by rebuilding it. On CC 123 AMY marks a synth's voices free without releasing
    them, so with two voices or more they'd sound on, and their note-offs no longer reach them."""
    switch_part(channel, FIRST_PROGRAM - 1)     # no such program: the sound that's playing


def set_cc(cc, value):
    ccs[cc] = value
    if cc in CC_TARGET and route(routing, CC_TARGET[cc]):
        v = routed_value(cc, ccs, routing, cv_now)
        cv_sent[cc] = v
        value = int(v + 0.5)
    send_all(cc_messages(cc, value, playing, routing))


# ---- CV ----

def read_cv():
    try:
        cv_now[0] = float(amyboard.cv_in(0)) if cv_inputs[0] else 0.0     # off: 0 V (the firmware's
        cv_now[1] = float(amyboard.cv_in(1)) if cv_inputs[1] else 0.0     # override reads 0 V too)
    except Exception:
        cv_now[0] = cv_now[1] = 0.0


def follow_cv():
    """Every timer call: move drift, echo and grit by their CV routing, sending each once it
    has moved CV_RESEND_CC from where it was last sent. (The filters follow CV inside AMY.)"""
    for target in CV_CC:
        if route(routing, target) is None:
            continue
        cc = CV_CC[target]
        v = routed_value(cc, ccs, routing, cv_now)
        last = cv_sent.get(cc)
        if last is None or abs(v - last) >= CV_RESEND_CC:
            cv_sent[cc] = v
            send_all(cc_messages(cc, int(v + 0.5), playing, routing))


def set_route(target, slot, value):
    """The panel set one of a target's four values (slot 0-3: CV1 amount, offset, CV2 amount,
    offset) to `value` %. Applied at once; saved when the edit closes (save_routing())."""
    r = routing.get(target)
    if r is None:
        r = routing[target] = [0, 0, 0, 0]
    r[slot] = value
    routing_dirty[0] = True
    if target in CV_CC:
        cc = CV_CC[target]
        cv_sent.pop(cc, None)
        if route(routing, target) is None:     # nothing routed now: back to the CC alone
            send_all(cc_messages(cc, cc_base(ccs, cc), playing, routing))
    else:
        send_all(route_messages(target, playing, routing, ccs))


def set_cv_input(j, on):
    """The panel turned input j (0: CV1, 1: CV2) on or off. Applied at once; saved with the
    routing."""
    cv_inputs[j] = on
    routing_dirty[0] = True
    apply_cv_input(j)


def apply_cv_input(j):
    """Input j as cv_inputs says: on, the jack's reading; off, 0 V for the sketch and for AMY
    (whose filters read the input themselves), through the firmware's override."""
    import tulip
    if cv_inputs[j]:
        tulip.cv_local(j)
    else:
        tulip.cv_local(j, 0.0)


def read_routing_file():
    try:
        with open(CV_ROUTING_FILE) as f:
            return f.read()
    except OSError:
        return ''


def load_routing():
    """The saved routing, or none if there's no file. A file that can't be read is reported
    and ignored: the board boots and plays with no CV routing."""
    try:
        return parse_routing(read_routing_file())
    except Exception as e:
        print('CV routing file ignored:', e)
        return {}


def load_inputs():
    """The saved CV1 and CV2 on/off, or CV_INPUTS_DEFAULT if there's none or it can't be read."""
    try:
        return parse_inputs(read_routing_file())
    except Exception as e:
        print('CV inputs ignored:', e)
        return list(CV_INPUTS_DEFAULT)


def save_routing():
    """Write the routing beside the sketch: to a new file, then renamed over the old one, so
    a power cut leaves either the old routing or the new one."""
    routing_dirty[0] = False
    tmp = CV_ROUTING_FILE + '.new'
    try:
        with open(tmp, 'w') as f:
            f.write(routing_text(routing, cv_inputs))
        os.rename(tmp, CV_ROUTING_FILE)
    except Exception as e:     # the routing still plays; it's lost at the next boot
        print('CV routing not saved:', e)


def on_midi(message):
    """midi.add_callback handler: program changes switch sounds; expression CCs move them."""
    if len(message) < 2:
        return
    kind, channel = message[0] & 0xF0, (message[0] & 0x0F) + 1
    last_midi_ms[0] = now_ms()
    try:
        track_notes(kind, channel, message)
        if kind == 0xC0:
            switch_part(channel, message[1])
        elif (kind == 0xB0 and len(message) > 2 and message[1] in EXPRESSION_CCS
              and channel in (PAD_CHANNEL, LEAD_CHANNEL)):
            set_cc(message[1], message[2])
    except Exception as e:   # bad MIDI must never take the sketch down on stage
        print('MIDI handling failed:', e)


def clock_sample(tick, ms):
    """Every timer call: add the sequencer's tick count and the time it was read to the fit.
    A stopped sequencer adds nothing; when it moves again, or Start sends the count back, the
    fit starts over. Samples that leave the fitted line (TEMPO_JUMP_TICKS, TEMPO_JUMP_RUN)
    mean the tempo jumped: the fit starts again from them."""
    st = clock_state
    if tick == st[2]:
        st[3] = 1                             # stopped (or not ticking yet)
        return
    if tick < st[2] or st[3]:
        st[1] = 0                             # Start, or moving again after a stop: a new fit
        st[4] = 0
        st[6] = 1
        clock_line[2] = 0
    st[3] = 0
    st[2] = tick
    i = st[0]
    clock_ticks[i] = tick
    clock_ms[i] = ms & MS_MASK
    st[0] = (i + 1) % TEMPO_RING
    if st[1] < TEMPO_RING:
        st[1] += 1
    est10 = clock_line[2]
    if not est10:
        return
    off = (tick - clock_line[1]) - ((ms - clock_line[0]) & MS_MASK) * est10 * SEQ_TICKS_PER_BEAT // 600000
    side = 1 if off > TEMPO_JUMP_TICKS else -1 if off < -TEMPO_JUMP_TICKS else 0
    if side and side == st[5]:
        st[4] += 1
    else:
        st[4] = 1 if side else 0
    st[5] = side
    if st[4] >= TEMPO_JUMP_RUN:               # the tempo jumped: refit from the samples off the line
        st[1] = TEMPO_JUMP_RUN
        st[4] = 0
        st[6] = 1
        clock_line[2] = 0


def clock_fit():
    """The tempo as BPM x10 from a least-squares line through the samples of the last
    TEMPO_WINDOW_MS, or 0 when there's too little to go on. Also judges the clock source."""
    st = clock_state
    n = st[1]
    if n < 3:
        return 0
    last = (st[0] - 1) % TEMPO_RING
    t_end = clock_ms[last]
    i = last
    m = 0
    while m < n and (t_end - clock_ms[i]) & MS_MASK <= TEMPO_WINDOW_MS:
        m += 1
        i = (i - 1) % TEMPO_RING
    first = (i + 1) % TEMPO_RING
    span = (t_end - clock_ms[first]) & MS_MASK
    if m < 3 or (st[6] and span < TEMPO_FIRST_MS):
        return 0
    t0, k0 = clock_ms[first], clock_ticks[first]
    sx = sy = sxx = sxy = flips = 0
    i = first
    odd = k0 & 1
    for _ in range(m):
        x = (clock_ms[i] - t0) & MS_MASK
        y = clock_ticks[i] - k0
        sx += x
        sy += y
        sxx += x * x
        sxy += x * y
        if (clock_ticks[i] & 1) != odd:
            flips += 1
            odd ^= 1
        i = (i + 1) % TEMPO_RING
    den = m * sxx - sx * sx
    if den <= 0:
        return 0
    # ticks per ms = num / den; BPM = that x 60000 / 48 = x 1250; x10 for tenths
    est10 = ((m * sxy - sx * sy) * 12500 + den // 2) // den
    clock_line[0] = (t0 + sx // m) & MS_MASK
    clock_line[1] = k0 + sy // m
    clock_line[2] = est10
    if m >= SOURCE_MIN_SAMPLES:
        if flips <= EXT_PARITY_FLIPS:
            clock_source[0] = 'ext'
        elif flips * 4 >= m:
            clock_source[0] = 'int'
    return est10


def follow_tempo_fit():
    """Every TEMPO_FIT_CALLS timer calls: show and use the fitted tempo. A fresh fit is taken
    as it is; after that the tempo moves only once the fit is TEMPO_HYSTERESIS_X10 away."""
    est10 = clock_fit()
    if not est10:
        return
    if clock_state[4] and not clock_state[6]:
        return       # samples are leaving the line: maybe a jump, so no small step toward it first
    if clock_state[6] or abs(est10 - tempo[0] * 10) >= TEMPO_HYSTERESIS_X10:
        clock_state[6] = 0
        follow_tempo(((est10 + 5) // 10, clock_source[0]))


def follow_tempo(reading):
    """Retime the sounds to a (bpm, source) reading within TEMPO_RANGE."""
    bpm, source = reading
    clock_source[0] = source
    if TEMPO_RANGE[0] <= bpm <= TEMPO_RANGE[1] and bpm != tempo[0]:
        tempo[0] = bpm
        send_all(tempo_messages(bpm, playing))


def follow_clock():
    """Start at TEMPO_BPM, then follow the sequencer's MIDI clock (tempo, start and stop)."""
    try:
        import tulip
        tulip.seq_bpm(TEMPO_BPM)
        tulip.external_midi_sync(1 if CLOCK_FOLLOW else 0)
    except Exception as e:   # no clock: the sounds stay timed to TEMPO_BPM
        print('MIDI clock unavailable:', e)


def listen_for_program_changes():
    """Register on_midi, replacing the one an earlier run of the sketch left behind."""
    try:
        for fn in list(midi.MIDI_CALLBACKS):
            if getattr(fn, '__name__', '') == on_midi.__name__:
                midi.remove_callback(fn)
        midi.add_callback(on_midi)
    except Exception as e:   # no MIDI is better than no sound
        print('program changes unavailable:', e)
