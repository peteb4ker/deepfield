# deepfield sketch part: the builders. Each turns a sound dict into a list of amy.send()
# keyword dicts and sends nothing, so tests/ can check them off the board.
# Bundled after sketch.py by bench/bundle.py into the one file the board runs: it shares
# sketch.py's names and imports, and imports nothing itself.

def unison_grid(copies, cents):
    """Split `copies` detuned copies over +/-`cents` between the L and R oscs, unevenly.

    Returns (n_left, n_right, left_spacing, right_spacing, left_offset, right_offset), in
    octaves. The left side spans +/-cents evenly. The right spans UNISON_R_SPAN of that,
    shifted up by UNISON_R_SHIFT of it, so no two copies line up and the beat rates aren't
    multiples of one step.
    """
    d = cents / 1200.0
    n_left, n_right = (copies + 1) // 2, copies // 2
    if n_right <= 1:   # 1 copy: L alone; 2: one a side, at the edges; 3: R between L's two
        return (n_left, n_right, (2 * d / (n_left - 1) if n_left > 1 else 0), 0,
                -d, d if n_left == 1 else d * UNISON_R_SHIFT)
    dr = d * UNISON_R_SPAN
    return (n_left, n_right, 2 * d / (n_left - 1), 2 * dr / (n_right - 1),
            -d, -dr + d * UNISON_R_SHIFT)


def stereo_unison(synth, copies, cents, width, level, vel_sens, layers=1, layer_oct=0.0, chord=None, **params):
    """Messages for oscs 0 (left) and 1 (right) of every voice as an unevenly detuned unison pair.

    `copies` is per layer. With layers=2 each osc also carries a second group of
    the same detune spread, transposed by `layer_oct` octaves (AMY unison groups).
    `chord` (up to 3 semitone offsets) instead adds one group per chord tone.
    """
    n_left, n_right, left_spacing, right_spacing, left_offset, right_offset = unison_grid(copies, cents)
    if chord:
        groups, intervals = 1 + len(chord), [s / 12.0 for s in chord]
    else:
        groups, intervals = layers, [layer_oct]
    messages = []
    for osc, pan, n, spacing, offset in ((OSC_L, 0.5 - width / 2, n_left, left_spacing, left_offset),
                                         (OSC_R, 0.5 + width / 2, n_right, right_spacing, right_offset)):
        m = dict(synth=synth, osc=osc, wave=amy.SAW_DOWN, pan=pan,
                 unison=[n * groups, spacing, offset, 1, groups] + intervals,
                 amp={'const': level, 'vel': vel_sens})
        m.update(params)
        messages.append(m)
    return messages


missing_tables = set()     # tables that didn't load at boot (load_tables()): their patches play a saw


def set_table(sides, p):
    """Give the L and R oscs of a stereo pair the sound's wavetable, its position moved by the
    filter envelope and, in opposite directions, by mod source 0."""
    if p['table'] in missing_tables:
        return
    for side, sign in zip(sides, (1, -1)):
        side['wave'] = amy.WAVETABLE
        side['preset'] = TABLES[p['table']]
        side['duty'] = {'const': p['position'], 'eg1': p['position_env'], 'mod0': sign * p['position_lfo']}


def set_waves(sides, p):
    """Give the L and R oscs of a stereo pair the sound's `waves`. A pulse side takes
    `duty`, swept by mod source 0 when the sound has `pwm`. A 'wavetable' sound's take its table."""
    if p['voice'] == 'wavetable':
        set_table(sides, p)
        return
    for side, wave in zip(sides, p['waves']):
        side['wave'] = wave
        if wave == amy.PULSE:
            side['duty'] = {'const': p['duty'], 'mod0': p['pwm']} if p.get('pwm') else p['duty']


# ---- CV routing ----
# A routing is {target: [CV1 amount, CV1 offset, CV2 amount, CV2 offset]}, in % of the target's
# full range (CV_TARGETS). Pad cutoff and lead bright are filter cutoffs: CV reaches them inside
# AMY through the filter's ext0/ext1 coefficients (octaves per volt), at block rate with no Python.
# Drift, grit and the space are set as their CCs, so CV moves them from the panel timer (follow_cv()).
CV_CC = {'drift': CC_MOVEMENT, 'grit': CC_GRIT, 'echo': CC_ECHO_THROW,
         'reverb': CC_REVERB, 'chorus': CC_CHORUS}   # the targets CV moves as a CC
CC_TARGET = {CC_MOVEMENT: 'drift', CC_GRIT: 'grit', CC_ECHO_THROW: 'echo',
             CC_REVERB: 'reverb', CC_CHORUS: 'chorus'}
CC_DESIGNED = {CC_PAD_CUTOFF: 64, CC_BRIGHTNESS: 64, CC_MOVEMENT: 64}   # where a CC sits before one arrives (others 0)


def cc_base(ccs, cc):
    """The CC's last value, or where the patch sits as designed if none has arrived."""
    return ccs[cc] if cc in ccs else CC_DESIGNED.get(cc, 0)


def route(routing, target):
    """The target's [CV1 amount, CV1 offset, CV2 amount, CV2 offset], or None if nothing is routed."""
    r = routing.get(target) if routing else None
    if r and (r[0] or r[1] or r[2] or r[3]):
        return r
    return None


def cv_offset(r):
    """A route's offsets, as a fraction of the target's full range."""
    return (r[1] + r[3]) / 100.0 if r else 0.0


def cv_shift(r, cv):
    """How far CV (volts, CV1 and CV2) and the offsets move a target, as a fraction of its full range."""
    if not r:
        return 0.0
    return (r[0] * cv[0] + r[2] * cv[1]) / (100.0 * CV_FULL_SCALE_V) + (r[1] + r[3]) / 100.0


def filter_cv(r, range_oct, const_hz):
    """A filter's CV coefficients: its const with the offsets, and ext0/ext1 in octaves per volt."""
    k = range_oct / (100.0 * CV_FULL_SCALE_V)
    if not r:
        return {'const': const_hz, 'ext0': 0, 'ext1': 0}
    return {'const': const_hz * 2 ** (range_oct * cv_offset(r)), 'ext0': r[0] * k, 'ext1': r[2] * k}


def designed_cutoff(p):
    """The filter's const for a sound: its cutoff_hz lands at velocity VEL_DESIGNED, with vel_oct either side."""
    return p['cutoff_hz'] * 2 ** (-p['vel_oct'] * VEL_DESIGNED)


def pad_cutoff_coefs(p, routing, value=64):
    """The pad filter's const at cutoff CC value `value`, and its CV coefficients."""
    return filter_cv(route(routing, 'cutoff'), CV_CUTOFF_RANGE_OCT,
                     designed_cutoff(p) * 2 ** (PAD_CUTOFF_OCT * centered(value)))


def bright_oct(lead, value):
    """How far bright CC value `value` moves the lead's cutoff, in octaves: down by its close_oct
    at 0, up by BRIGHTNESS_OCT at 127."""
    return (lead['close_oct'] if value < 64 else BRIGHTNESS_OCT) * centered(value)


def lead_cutoff_coefs(lead, value, routing):
    """The lead filter's const at bright CC value `value`, and its CV coefficients."""
    return filter_cv(route(routing, 'bright'), 2 * BRIGHTNESS_OCT,
                     designed_cutoff(lead) * 2 ** bright_oct(lead, value))


def routed_value(cc, ccs, routing, cv):
    """A CV-moved CC's value (0-127, a float): its MIDI value plus what CV and the offsets add."""
    base = cc_base(ccs, cc)
    r = route(routing, CC_TARGET[cc])
    if r is None:
        return base
    v = base + 127 * cv_shift(r, cv)
    return 0.0 if v < 0 else 127.0 if v > 127 else v


def route_messages(target, playing, routing, ccs):
    """After a filter target's routing changes: its const and CV coefficients, in place."""
    if target == 'cutoff':
        coefs = pad_cutoff_coefs(PADS[playing['pad']], routing, cc_base(ccs, CC_PAD_CUTOFF))
        return [dict(synth=PAD_SYNTH, osc=osc, filter_freq=coefs) for osc in (OSC_L, OSC_R)]
    if target == 'bright':
        lead = LEADS[playing['lead']]
        coefs = lead_cutoff_coefs(lead, cc_base(ccs, CC_BRIGHTNESS), routing)
        return [dict(synth=synth, osc=osc, filter_freq=coefs) for synth, osc in lead_filter_oscs(lead)]
    return []


def routing_text(routing, inputs=CV_INPUTS_DEFAULT):
    """The routing file's text: an 'inputs' line while either input is on (1 on, 0 off), then a
    line per routed target, its name then its four values."""
    lines = []
    if inputs[0] or inputs[1]:
        lines.append('inputs %d %d\n' % (1 if inputs[0] else 0, 1 if inputs[1] else 0))
    for target in CV_TARGETS:
        r = route(routing, target)
        if r:
            lines.append('%s %d %d %d %d\n' % (target, r[0], r[1], r[2], r[3]))
    return ''.join(lines)


def parse_routing(text):
    """routing_text() read back. Raises ValueError on anything else."""
    routing = {}
    for line in text.split('\n'):
        words = line.split()
        if not words or words[0] == 'inputs':
            continue
        if len(words) != 5 or words[0] not in CV_TARGETS or words[0] in routing:
            raise ValueError('bad CV routing line: %r' % line)
        values = [int(w) for w in words[1:]]
        for v in values:
            if abs(v) > CV_PCT_MAX or v % CV_PCT_STEP:
                raise ValueError('bad CV routing value: %r' % line)
        routing[words[0]] = values
    return routing


def parse_inputs(text):
    """The routing file's CV1 and CV2 on/off: its 'inputs' line, else CV_INPUTS_DEFAULT. Raises
    ValueError on a bad line."""
    inputs = list(CV_INPUTS_DEFAULT)
    for line in text.split('\n'):
        words = line.split()
        if words and words[0] == 'inputs':
            if len(words) != 3 or words[1] not in ('0', '1') or words[2] not in ('0', '1'):
                raise ValueError('bad CV inputs line: %r' % line)
            inputs = [words[1] == '1', words[2] == '1']
    return inputs


def drift_hz(tempo_bpm):
    """The pad drift rate: one cycle per DRIFT_BARS bars of 4 beats."""
    return tempo_bpm / 60.0 / (4 * DRIFT_BARS)


def pad_messages(p, tempo_bpm=TEMPO_BPM, routing=None):
    """Rebuild the pad synth from sound dict `p` (its 'voice' picks the builder). `routing` is
    the CV routing (None: no CV). The space's effects are not the patch's (space_messages())."""
    if p['voice'] == 'chord':
        return chord_pad_messages(p, tempo_bpm, routing)
    return drift_pad_messages(p, tempo_bpm, routing)


def drift_pad_messages(p, tempo_bpm=TEMPO_BPM, routing=None):
    """The 'unison' and 'wavetable' pad voices: the stereo pair with filter and pan drift, and a
    wavetable pad's sine under it."""
    s = PAD_SYNTH
    sub = p.get('sub', 0)
    amp_env = '%d,1,%d,%s,%d,0' % (p['attack_ms'], PAD_DECAY_MS, PAD_SUSTAIN, p['release_ms'])
    messages = [
        dict(synth=s, num_voices=0),
        dict(synth=s, num_voices=PAD_VOICES, oscs_per_voice=5 if sub else 4, bus=SPACE_BUS),
        dict(synth=s, osc=OSC_LFO, wave=amy.SINE, freq=p['drift_hz'] or drift_hz(tempo_bpm), amp=1),
        dict(synth=s, osc=OSC_LFO2, wave=amy.SINE, freq=drift_hz(tempo_bpm), amp=1, phase=PAN_DRIFT_PHASE),
    ]
    messages += stereo_unison(
        s, p['copies'], p['cents'], p['width'], OSC_AMP, PAD_VEL_SENS,
        layers=p['layers'], layer_oct=p['layer_oct'],
        bp0=amp_env,
        bp1='%d,1,%d,%.2f,%d,0' % (p['attack_ms'] * 2, PAD_FILTER_DECAY_MS,
                                   p['filter_sustain'], p['release_ms']),
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        mod_source=[OSC_LFO, OSC_LFO2])
    set_waves(messages[-2:], p)
    # Opposite LFO polarity on each side: the filter drift and the pan drift both
    # move the two halves of the cluster against each other.
    for osc, sign in ((OSC_L, 1), (OSC_R, -1)):
        ff = pad_filter(p, routing)
        ff['mod0'] = sign * p['lfo_oct']
        messages.append(dict(synth=s, osc=osc, filter_freq=ff))
        messages.append(dict(synth=s, osc=osc, pan={
            'const': 0.5 - sign * p['width'] / 2, 'mod1': sign * p['pan_lfo_depth']}))
    if sub:
        messages.append(dict(synth=s, osc=OSC_SUB, wave=amy.SINE, pan=0.5, bp0=amp_env,
                             freq={'const': PAD_SUB_HZ, 'note': 1},
                             amp={'const': sub, 'vel': PAD_VEL_SENS}))
    messages.append(dict(synth=s, synth_level=p['level']))
    return messages


def space_messages(tempo_bpm=TEMPO_BPM):
    """The space as built: chorus, the tempo-timed echo, reverb and EQ on the shared bus.
    Sent after the synths are built, and after every program change (AMY's preset rewrites
    the chorus and EQ)."""
    return [
        dict(bus=SPACE_BUS, chorus=SPACE_CHORUS),
        dict(bus=SPACE_BUS, echo=echo_wire(SPACE_ECHO, echo_ms(SPACE_ECHO_DIV, tempo_bpm))),
        dict(bus=SPACE_BUS, reverb=SPACE_REVERB),
        dict(bus=SPACE_BUS, eq=SPACE_EQ),
    ]


def echo_ms(echo_div, tempo_bpm):
    """Echo time in ms for `echo_div` beats (0.75 = dotted 8th) at `tempo_bpm`."""
    return int(60000 / tempo_bpm * echo_div)


def echo_wire(echo, ms):
    """Fill the time into a 'level,,max_ms,feedback,filter' echo string (at most max_ms)."""
    level, _, max_ms, feedback, filt = echo.split(',')
    return '%s,%d,%s,%s,%s' % (level, min(ms, int(max_ms)), max_ms, feedback, filt)


def echo_time_wire(echo, echo_div, tempo_bpm):
    """An echo string that changes only the time (blank fields are left as they are)."""
    max_ms = int(echo.split(',')[2])
    return ',%d,,,' % min(echo_ms(echo_div, tempo_bpm), max_ms)


def lead_messages(p, tempo_bpm=TEMPO_BPM, routing=None):
    """Rebuild the lead synth from sound dict `p`. `routing` is the CV routing (None: no CV)."""
    if p['voice'] == 'pair':
        messages = pair_voice_messages(p, routing)
    else:
        messages = unison_lead_voice_messages(p, routing)
    for s in lead_synths(p):
        messages.append(dict(synth=s, portamento=p['glide_ms']))
        messages.append(dict(synth=s, synth_level=p['level']))
    return messages


def pair_voice_messages(p, routing=None):
    """The 'pair' lead voice: LFO-detuned saws -> LPF24 on the sum -> amp envelope -> velocity soft-clip."""
    s = LEAD_SYNTH
    d = p['detune_cents'] / 1200.0
    saw = dict(synth=s, wave=amy.SAW_DOWN, amp={'const': OSC_AMP, 'vel': 0},
               bp0='0,1,0,1,%d,0' % PAIR_RELEASE_MS, mod_source=PAIR_LFO)
    a = dict(saw, osc=PAIR_A, chained_osc=PAIR_B, freq={'mod0': d},
             filter_type=amy.FILTER_LPF24, resonance=p['resonance'], bp1=p['filter_env'],
             filter_freq=lead_filter(p, routing))
    b = dict(saw, osc=PAIR_B, freq={'mod0': -d})
    return [
        dict(synth=s, num_voices=0),
        dict(synth=LEAD_R_SYNTH, num_voices=0),     # a chain is mono: no right side (and no note map)
        dict(synth=s, num_voices=lead_voices(p), oscs_per_voice=4, bus=SPACE_BUS),
        dict(synth=s, osc=PAIR_LFO, wave=amy.SINE, freq=p['detune_lfo_hz'], amp=1),
        dict(synth=s, osc=PAIR_HEAD, wave=amy.SILENT, chained_osc=PAIR_A, pan=0.5, bp0=p['amp_env'],
             amp={'const': 1, 'vel': LEAD_VEL_SENS},
             dist_clip=1, dist_drive={'const': p['drive'], 'vel': p['drive_vel']}),
        a, b,
    ]


def lead_voices(p):
    """The notes lead sound `p` holds at once: one if it glides, so each note glides from the last."""
    return 1 if p['glide_ms'] else LEAD_VOICES


def lead_synths(p):
    """The synths lead sound `p` plays on: both sides of a stereo lead, or synth 2 alone."""
    return (LEAD_SYNTH,) if p['voice'] == 'pair' else (LEAD_SYNTH, LEAD_R_SYNTH)


def unison_lead_voice_messages(p, routing=None):
    """The 'unison' and 'wavetable' lead voices: the stereo unison pair, with vibrato and a soft-clip (grit).

    Each side is its own synth (LEAD_SYNTH left, LEAD_R_SYNTH right), each voice a saw
    unison osc and a vibrato LFO. A note plays the same voice of both, and the two must render
    on different cores, which AMY picks by voice number (odd or even), handing out the lowest
    free. So both are freed, built with one voice each (n and n+1), then resized in turn:
    a resize lets go of its own voice first, so left gets n and n+2 and right n+1 and n+3.
    Then synth 2's note map plays every ch 2 note on both.
    """
    sides = (LEAD_SYNTH, LEAD_R_SYNTH)
    messages = [dict(synth=s, num_voices=0) for s in sides]
    sizes = (1,) if lead_voices(p) == 1 else (1, lead_voices(p))
    sub = p.get('sub', 0)      # a sine in the middle: the left synth's third osc
    messages += [dict(synth=s, num_voices=n, oscs_per_voice=3 if sub and s == LEAD_SYNTH else 2, bus=SPACE_BUS)
                 for n in sizes for s in sides]
    messages += [dict(synth=s, osc=LEAD_VIBRATO, wave=amy.SINE, freq=p['vibrato_hz'], amp=1) for s in sides]
    drive = dict(dist_clip=1, dist_drive=lead_drive(p))
    pair = stereo_unison(
        LEAD_SYNTH, p['copies'], p['cents'], p['width'], OSC_AMP, LEAD_VEL_SENS,
        layers=p['layers'], layer_oct=p['layer_oct'],
        bp0=p['amp_env'], bp1=p['filter_env'],
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        filter_freq=lead_filter(p, routing),
        freq={'mod0': p['vibrato_oct']}, mod_source=LEAD_VIBRATO, **drive)
    set_waves(pair, p)
    for side, m in zip(sides, pair):
        m['synth'], m['osc'] = side, LEAD_SAW
        messages.append(m)
    if sub:
        messages.append(dict(synth=LEAD_SYNTH, osc=LEAD_SUB, wave=amy.SINE, pan=0.5, bp0=p['amp_env'],
                             amp={'const': sub, 'vel': LEAD_VEL_SENS}))
    return messages + lead_link_messages()


def lead_link_messages():
    """Synth 2's MIDI maps that make ch 2 play both lead sides: every note, and the
    sustain pedal, which AMY acts on by itself. Freeing synth 2 clears them."""
    r = LEAD_R_SYNTH
    both = 'i%dn%%nl%%vZi%dn%%nl%%v' % (LEAD_SYNTH, r)    # %n note, %v velocity 0-1
    return [
        dict(synth=LEAD_SYNTH, midi_note_cmd='-1,0,0,1,0,' + both),
        dict(synth=LEAD_SYNTH, midi_cc='%d,0,0,127,0,i%dip%%V' % (MIDI_PEDAL, r)),   # %V = the CC value
    ]


def cleanup_messages():
    """Free what the firmware sets up at every (re)start that our patches don't use: its GM
    drum kit on ch 10 (one voice, 38 oscs). With no synth on ch 10, AMY stops listening to
    that channel (notes and PCs). The firmware's default synth on ch 1 (and its CC map) is
    replaced by the pad's own rebuild. Safe if the drum synth is already gone."""
    return [dict(synth=FIRMWARE_DRUM_SYNTH, num_voices=0)]


def chord_pad_messages(p, tempo_bpm=TEMPO_BPM, routing=None):
    """The 'chord' pad voice: each voice a whole chord on the stereo pair. CV reaches its cutoff like any pad's."""
    s = PAD_SYNTH
    messages = [
        dict(synth=s, num_voices=0),
        dict(synth=s, num_voices=CHORD_VOICES, oscs_per_voice=2, bus=SPACE_BUS),
    ]
    messages += stereo_unison(
        s, p['copies'], p['cents'], p['width'], OSC_AMP, CHORD_VEL_SENS, chord=p['chord'],
        bp0=p['amp_env'], bp1=p['filter_env'],
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        filter_freq=pad_filter(p, routing))
    set_waves(messages[-2:], p)
    messages.append(dict(synth=s, synth_level=p['level']))
    return messages


def pad_filter(p, routing):
    """The pad filter's coefficients: key tracking, its envelope, and the cutoff with CV."""
    ff = {'note': FILTER_KEY_TRACK, 'vel': p['vel_oct'], 'eg1': p['filter_env_oct']}
    ff.update(pad_cutoff_coefs(p, routing))
    return ff


def lead_filter(p, routing):
    """The lead filter's coefficients: key tracking, its envelope, and the cutoff (bright as
    designed) with CV."""
    ff = {'note': FILTER_KEY_TRACK, 'vel': p['vel_oct'], 'eg1': p['filter_env_oct']}
    ff.update(lead_cutoff_coefs(p, 64, routing))
    return ff


def tempo_messages(tempo_bpm, playing):
    """Retime what follows the clock, in place: the space's echo, and a drifting pad's drift."""
    messages = [dict(bus=SPACE_BUS, echo=echo_time_wire(SPACE_ECHO, SPACE_ECHO_DIV, tempo_bpm))]
    if PADS[playing['pad']]['voice'] != 'chord':
        messages += [
            dict(synth=PAD_SYNTH, osc=OSC_LFO, freq=PADS[playing['pad']]['drift_hz'] or drift_hz(tempo_bpm)),
            dict(synth=PAD_SYNTH, osc=OSC_LFO2, freq=drift_hz(tempo_bpm)),
        ]
    return messages


def output_messages(volume=OUTPUT_VOLUME, drive=SOFT_CLIP_DRIVE):
    """The shared bus: the soft-clipper (off when drive is 0), then its mixdown volume."""
    if drive:
        clip = dict(bus=SPACE_BUS, dist_clip=1, dist_drive=drive, dist_mix=1)
    else:
        clip = dict(bus=SPACE_BUS, dist_clip=0)
    return [clip, dict(bus=SPACE_BUS, volume=volume)]


def cv_messages(lead_gate=CV_LEAD_GATE):
    messages = [dict(cv_trigger='0')]   # clear any triggers on CV1
    if lead_gate:
        offset = (ZERO_VOLT_NOTE - 69) / 12.0
        messages.append(dict(cv_trigger='0,2.5,1.0,1,1.0,%.4f,i2l1n%%v' % offset))
        messages.append(dict(cv_trigger='0,1.0,2.5,i2l0'))
    return messages


def program_change(channel, program, playing, tempo_bpm=TEMPO_BPM, routing=None):
    """Program `program` (0-127) on `channel` (1-16). `playing` is {'pad': .., 'lead': ..};
    `routing` the CV routing.

    Returns (playing, messages): the sounds now selected, and the messages that
    rebuild that part over the preset AMY has just loaded, then put the space back (the
    preset rewrites its chorus and EQ; resending the echo keeps its tail; the CCs re-applied
    after this move it again).
    Channels we don't play return no messages.
    """
    slot = program - FIRST_PROGRAM
    if channel == PAD_CHANNEL:
        if 0 <= slot < len(PAD_BANK):
            playing = dict(playing)
            playing['pad'] = PAD_BANK[slot]
        return playing, pad_messages(PADS[playing['pad']], tempo_bpm, routing) + space_messages(tempo_bpm)
    if channel == LEAD_CHANNEL:
        if 0 <= slot < len(LEAD_BANK):
            playing = dict(playing)
            playing['lead'] = LEAD_BANK[slot]
        return playing, lead_messages(LEADS[playing['lead']], tempo_bpm, routing) + space_messages(tempo_bpm)
    return playing, []


def soft_clip(v):
    """AMY's bus soft-clip curve: v - v^3/3, flat at 2/3 from v = 1."""
    v = min(v, 1.0)
    return v - v * v * v / 3


def centered(value):
    """CC value 0..127 -> -1..1, with 64 at 0."""
    return (value - 64) / 64.0 if value < 64 else (value - 64) / 63.0


def lead_filter_oscs(p):
    """The (synth, osc) pairs that carry the lead's filter: each side's saw, or the pair voice's saw A."""
    if p['voice'] == 'pair':
        return ((LEAD_SYNTH, PAIR_A),)
    return ((LEAD_SYNTH, LEAD_SAW), (LEAD_R_SYNTH, LEAD_SAW))


def throw(base, top, value):
    """A space level at CC value `value`: `base` (the space as built) at 0, `top` at 127."""
    return base + value / 127.0 * (top - base)


def throw_echo(value):
    """(level, feedback) of the space's echo at echo-throw CC value `value`."""
    level, _, _, feedback, _ = SPACE_ECHO.split(',')
    return (throw(float(level), THROW_ECHO_LEVEL, value),
            throw(float(feedback), THROW_ECHO_FEEDBACK, value))


def reverb_level(value):
    return throw(float(SPACE_REVERB.split(',')[0]), THROW_REVERB_LEVEL, value)


def chorus_level(value):
    return throw(float(SPACE_CHORUS.split(',')[0]), THROW_CHORUS_LEVEL, value)


def movement_depth(value):
    """Pad drift depth relative to the patch at movement CC value `value`: 0, 1 at 64, MOVEMENT_MAX at 127."""
    return value / 64.0 if value <= 64 else 1 + centered(value) * (MOVEMENT_MAX - 1)


def chord_scale(value, top):
    """A chord stab's length or filter depth relative to the patch at CC 76 value `value`:
    1/top at 0, 1 at 64, top at 127."""
    return top ** centered(value)


def scaled_env(env, k):
    """An AMY breakpoint string with every time but the attack's scaled by `k`."""
    parts = env.split(',')
    for i in range(2, len(parts), 2):
        parts[i] = str(int(int(parts[i]) * k + 0.5))
    return ','.join(parts)


def chord_shape_messages(pad, value):
    """A chord stab's envelopes and filter sweep at CC 76 value `value`, on both sides."""
    k = chord_scale(value, CHORD_LENGTH_MAX)
    eg = pad['filter_env_oct'] * chord_scale(value, CHORD_SWEEP_MAX)
    return [dict(synth=PAD_SYNTH, osc=osc, bp0=scaled_env(pad['amp_env'], k),
                 bp1=scaled_env(pad['filter_env'], k), filter_freq={'eg1': eg})
            for osc in (OSC_L, OSC_R)]


def lead_drive(lead, value=0):
    """The lead voice's soft-clip drive at grit CC value `value`: the patch's own (or
    GRIT_CLEAN_DRIVE) at 0, GRIT_MAX_DRIVE at 127."""
    base = lead['drive'] or GRIT_CLEAN_DRIVE
    return base + value / 127.0 * (GRIT_MAX_DRIVE - base)


def typical_drive(lead, drive):
    """The clip's drive on a note at GRIT_REFERENCE_VEL: a pair head's velocity term doubles it
    per unit of drive_vel x velocity (AMY adds drive in log2); AMY caps it at DIST_MAX_DRIVE."""
    if lead['voice'] == 'pair':
        drive *= 2 ** (lead['drive_vel'] * GRIT_REFERENCE_VEL)
    return min(drive, DIST_MAX_DRIVE)


def grit_messages(lead, value):
    """The lead voice's clip drive at grit CC value `value`, and its level turned down by the
    clip's extra gain at GRIT_REFERENCE_LEVEL, so grit adds dirt, not loudness."""
    drive = lead_drive(lead, value)
    makeup = (soft_clip(typical_drive(lead, lead_drive(lead)) * GRIT_REFERENCE_LEVEL)
              / soft_clip(typical_drive(lead, drive) * GRIT_REFERENCE_LEVEL))
    if lead['voice'] == 'pair':
        messages = [dict(synth=LEAD_SYNTH, osc=PAIR_HEAD,
                         dist_drive={'const': drive, 'vel': lead['drive_vel']})]
    else:
        messages = [dict(synth=s, osc=LEAD_SAW, dist_drive=drive) for s in lead_synths(lead)]
    return messages + [dict(synth=s, synth_level=lead['level'] * makeup) for s in lead_synths(lead)]


def cc_messages(cc, value, playing, routing=None):
    """Messages that set expression CC `cc` to `value` (0-127) on the sounds in `playing`. A
    CV-moved CC (drift, grit, the space) takes the value with CV already added (routed_value())."""
    pad, lead = PADS[playing['pad']], LEADS[playing['lead']]
    if cc == CC_PAD_CUTOFF:
        cutoff = pad_cutoff_coefs(pad, routing, value)['const']
        return [dict(synth=PAD_SYNTH, osc=osc, filter_freq={'const': cutoff}) for osc in (OSC_L, OSC_R)]
    if cc == CC_BRIGHTNESS:
        cutoff = lead_cutoff_coefs(lead, value, routing)['const']
        return [dict(synth=synth, osc=osc, filter_freq={'const': cutoff})
                for synth, osc in lead_filter_oscs(lead)]
    if cc == CC_ECHO_THROW:
        return [dict(bus=SPACE_BUS, echo='%.3f,,,%.3f,' % throw_echo(value))]
    if cc == CC_REVERB:
        return [dict(bus=SPACE_BUS, reverb='%.3f' % reverb_level(value))]
    if cc == CC_CHORUS:
        return [dict(bus=SPACE_BUS, chorus='%.3f' % chorus_level(value))]
    if cc == CC_MOVEMENT:
        if pad['voice'] == 'chord':
            return chord_shape_messages(pad, value)
        depth = movement_depth(value)
        messages = []
        for osc, sign in ((OSC_L, 1), (OSC_R, -1)):
            messages.append(dict(synth=PAD_SYNTH, osc=osc, filter_freq={'mod0': sign * pad['lfo_oct'] * depth}))
            messages.append(dict(synth=PAD_SYNTH, osc=osc, pan={'mod1': sign * pad['pan_lfo_depth'] * depth}))
            if pad['voice'] == 'wavetable' and pad['table'] not in missing_tables:
                messages.append(dict(synth=PAD_SYNTH, osc=osc, duty={'mod0': sign * pad['position_lfo'] * depth}))
        return messages
    if cc == CC_GRIT:
        return grit_messages(lead, value)
    return []


def expression_messages(ccs, playing, routing=None, cv=(0.0, 0.0)):
    """Re-apply every CC received so far ({cc: value}), e.g. after a program change, and every
    CC that CV moves, at CV volts `cv` (CV1, CV2)."""
    todo = list(ccs)
    for target in CV_CC:
        if route(routing, target) and CV_CC[target] not in todo:
            todo.append(CV_CC[target])
    messages = []
    for cc in sorted(todo):
        if cc in CC_TARGET:
            value = int(routed_value(cc, ccs, routing, cv) + 0.5)
        else:
            value = ccs[cc]
        messages += cc_messages(cc, value, playing, routing)
    return messages


def boot_messages(pad=PAD_SOUND, lead=LEAD_SOUND, tempo_bpm=TEMPO_BPM, routing=None):
    """Everything boot sends, in order: free the firmware's leftovers, build the synths (with
    the CV routing's filter coefficients), then the space, the bus clipper and volume, then CV."""
    return (cleanup_messages() + pad_messages(PADS[pad], tempo_bpm, routing)
            + lead_messages(LEADS[lead], tempo_bpm, routing) + space_messages(tempo_bpm)
            + output_messages() + cv_messages())
