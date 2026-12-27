"""sketch.py on the desktop AMY engine (the firmware's AMY commit, 9cdf615).

These check behavior a stub can't: that patches sound, release, stay in the
stereo field, follow CV1, glide and echo, plus two engine behaviors that matter
on stage. Levels are checked against the recorded decisions; tone is for the ear to judge.
"""
from pathlib import Path

import numpy as np
import pytest

from bench import analysis, scores
from bench.loader import load
from bench.sim import CV1_CUTOFF, Sim, available

pytestmark = pytest.mark.skipif(not available(), reason='AMY engine not built (uv sync --dev)')

SKETCH = Path(__file__).resolve().parents[1] / 'sketch.py'
SK = load(SKETCH)
PADS, LEADS = list(SK.PADS), list(SK.LEADS)
SR = 44100


def sim(**kw):
    """A Sim. Given CV1 volts, CV1 is routed to the pad cutoff (CV1_CUTOFF), unless a routing is given."""
    if 'cv_volts' in kw:
        kw.setdefault('routing', CV1_CUTOFF)
    return Sim(SKETCH, **kw)


def test_engine_runs_at_the_boards_block_rate():
    s = sim()
    assert (s.sample_rate, s.block_size) == (44100, 256)   # ~172 blocks a second, like the board


def test_renders_are_repeatable():
    a = sim(pad='abyss').play(scores.pad_chord(hold=1, tail=0.5))
    b = sim(pad='abyss').play(scores.pad_chord(hold=1, tail=0.5))
    assert np.array_equal(a, b)


def test_requested_sounds_replace_the_boot_sounds():
    s = sim(pad='glow', lead='saw')
    assert (s.pad, s.lead) == ('glow', 'saw')
    bright = analysis.spectral_centroid(s.play(scores.pad_chord(hold=2, tail=0)), SR)
    dark = analysis.spectral_centroid(sim(pad='abyss').play(scores.pad_chord(hold=2, tail=0)), SR)
    assert bright > dark * 1.5, 'Glow (900 Hz cutoff) should be clearly brighter than Abyss (400 Hz)'


def test_events_land_on_their_block():
    x = sim().play(scores.Score('late', 1.0, [(0.5, 'on', (1, 60, 1.0))]))
    assert len(x) == round(1.0 * SR / 256) * 256
    assert analysis.peak_dbfs(x[:int(0.49 * SR)]) == -np.inf
    assert analysis.peak_dbfs(x[int(0.6 * SR):]) > -40


# ---- every patch ----

@pytest.mark.parametrize('pad', PADS)
def test_pad_sounds_and_releases(pad):
    p = SK.PADS[pad]
    # a chord pad (Dub) has no release_ms: its amp envelope's last time is the release
    release = (int(p['amp_env'].split(',')[-2]) if p['voice'] == 'chord' else p['release_ms']) / 1000
    limit = release * 2 + 1
    if p['voice'] == 'chord':
        limit += 4.0   # plus the echo's tail, which fades into the reverb
    x = sim(pad=pad).play(scores.pad_chord(hold=4, tail=limit + 1))
    # a held pad sounds throughout; a stab (Pluck decays to silence) at least on the strike
    held = x[int(0.05 * SR):int(0.5 * SR)] if p['voice'] == 'chord' else x[int(3 * SR):int(4 * SR)]
    assert np.isfinite(x).all()
    assert analysis.rms_dbfs(held) > -30
    assert analysis.decay_time(x, SR, 4.0) < limit, 'a note is stuck'


@pytest.mark.parametrize('lead', LEADS)
def test_lead_sounds_and_releases(lead):
    x = sim(lead=lead).play(scores.lead_ping(length=0.3, tail=3.0))
    assert analysis.rms_dbfs(x[:int(0.3 * SR)]) > -30
    assert analysis.decay_time(x, SR, 0.3) < 3.0


@pytest.mark.parametrize('kind,key', [('pad', k) for k in PADS] + [('lead', k) for k in LEADS])
def test_patches_are_stereo(kind, key):
    """Stereo first (decided 2026-11-28): the two sides must actually differ.

    The 'pair' lead voice (Sirens, 2026-12-02) is mono at the source by design;
    only its echo and reverb add width, so it just has to be more than mono.
    """
    score = scores.pad_chord(hold=3, tail=0) if kind == 'pad' else scores.lead_phrase(SK.TEMPO_BPM)
    corr = analysis.lr_correlation(sim(**{kind: key}).play(score))
    mono_source = kind == 'lead' and SK.LEADS[key]['voice'] == 'pair'
    assert corr < (0.995 if mono_source else 0.95)


@pytest.mark.parametrize('pad', PADS)
def test_one_pad_note_at_full_velocity_does_not_clip(pad):
    x = sim(pad=pad).play(scores.pad_chord(notes=(57,), hold=4, tail=0))
    assert analysis.clipped_fraction(x) == 0


# Wide and close voicings that use every pad voice; the wide one at CV1 0 V is
# the loudest case found (low notes feed the reverb after the clipper).
WORST_CHORDS = [(45, 52, 60, 67, 71, 76), (45, 57, 60, 64, 67, 71)]
CEILING_DBFS = -0.5   # some room for the board to differ from the desktop engine


def chord_and_lead(notes):
    return scores.Score('chord+lead', 5, [(0.0, 'on', (SK.PAD_SYNTH, n, 1.0)) for n in notes]
                        + [(1.0, 'on', (SK.LEAD_SYNTH, 76, 1.0))])


@pytest.mark.parametrize('pad,lead', [(p, l) for p in PADS for l in LEADS])
@pytest.mark.parametrize('cv', [0.0, 5.0])
def test_a_full_chord_plus_the_lead_stays_under_full_scale(pad, lead, cv):
    """Decided 2026-12-02: the bus soft-clipper catches peaks, so nothing hard-clips."""
    for notes in WORST_CHORDS:
        x = sim(pad=pad, lead=lead, cv_volts=cv).play(chord_and_lead(notes))
        assert analysis.clipped_fraction(x) == 0
        assert analysis.peak_dbfs(x) < CEILING_DBFS


def test_without_the_clipper_the_same_chord_clips():
    """The clipper is what keeps the output clean, not low gain."""
    s = sim(pad='abyss', cv_volts=5.0)
    s.sketch.send_all(s.sketch.output_messages(drive=0))
    assert analysis.clipped_fraction(s.play(chord_and_lead(WORST_CHORDS[1]))) > 0


@pytest.mark.parametrize('kind,bank', [('pad', [k for k in PADS if SK.PADS[k]['voice'] != 'chord']), ('lead', LEADS)])
def test_patches_in_a_bank_match_in_loudness(kind, bank):
    """Decided 2026-12-02: switching patches shouldn't jump in level (K-weighted, within 1 dB).
    Dub is left out: a two-voice stab isn't comparable to a held six-voice chord."""
    if kind == 'pad':
        score, part = scores.pad_chord(notes=(57, 60, 64), hold=5, tail=0), slice(3 * SR, 5 * SR)
    else:
        score, part = scores.Score('held', 3, [(0, 'on', (SK.LEAD_SYNTH, 69, 1.0))]), slice(SR, 3 * SR)
    loud = {k: analysis.loudness_lufs(sim(**{kind: k}).play(score)[part], SR) for k in bank}
    assert max(loud.values()) - min(loud.values()) < 1.0, loud


# ---- CV1, glide, echo ----

def test_cv1_brightens_the_pad():
    centroids = []
    for volts in (0.0, 2.5, 5.0):
        x = sim(pad='abyss', cv_volts=volts).play(scores.pad_chord(notes=(57,), vel=SK.VEL_DESIGNED, hold=3, tail=0))
        centroids.append(analysis.spectral_centroid(x[SR:], SR))
    assert centroids[0] < centroids[1] < centroids[2]


def test_sim_holds_cv1_at_the_set_voltage():
    """A pitch with ext0 = 1 oct/V reads the voltage back: 100 Hz * 2^V."""
    s = sim()
    import amy
    s.set_cv(1.5)
    amy.send(osc=100, wave=amy.SINE, freq={'const': 100, 'ext0': 1}, amp=1, vel=1)
    s.render(0.2)
    assert analysis.dominant_hz(s.render(1.0), SR, 50, 1000) == pytest.approx(100 * 2 ** 1.5, rel=0.01)


def plain_lead(s, glide_ms):
    """The lead builder with one clean copy per side, so its pitch is easy to read."""
    p = dict(s.sketch.LEADS[SK.LEAD_SOUND], copies=2, cents=1, layers=1, vibrato_oct=0, glide_ms=glide_ms, drive=0)
    s.sketch.send_all(s.sketch.lead_messages(p))


def test_lead_glides_to_the_new_note():
    s = sim()
    plain_lead(s, 60)
    s.note_on(2, 57)
    s.render(0.5)
    s.note_off(2, 57)
    s.note_on(2, 69)
    early = analysis.dominant_hz(s.render(0.03), SR, 150, 600)
    s.render(0.3)
    settled = analysis.dominant_hz(s.render(0.2), SR, 150, 600)
    assert settled == pytest.approx(440, rel=0.02)
    assert 220 * 1.05 < early < 440 * 0.95, 'still on its way 30 ms in'


@pytest.mark.parametrize('lead', LEADS)
def test_echo_repeats_at_the_tempo_sized_time(lead):
    s = sim(lead=lead)
    x = s.play(scores.lead_ping(length=0.08, tail=2.0))
    ms = SK.echo_ms(SK.SPACE_ECHO_DIV, SK.TEMPO_BPM) / 1000
    first = analysis.onset_between(x, SR, ms * 0.7, ms * 1.4)
    second = analysis.onset_between(x, SR, first + ms * 0.7, first + ms * 1.3)
    assert second - first == pytest.approx(ms, abs=0.03)


# ---- MIDI: engine behavior that matters on stage ----

def test_midi_channels_reach_pad_and_lead():
    for status, synth_note in ((0x90, 60), (0x91, 72)):
        s = sim()
        s.midi([status, synth_note, 100])
        assert analysis.rms_dbfs(s.render(0.5)) > -40


@pytest.mark.parametrize('lead', LEADS)
def test_an_overlapping_lead_note_keeps_sounding(lead):
    """#6: played legato (the next note before the last one's release), the old note's note-off
    releases the old note alone."""
    def level(overlap):
        s = sim(lead=lead)
        s.midi([0x91, 69, 100])
        s.render(0.2)
        if overlap:
            s.midi([0x91, 72, 100])
            s.render(0.05)
            s.midi([0x81, 69, 0])
        else:
            s.midi([0x81, 69, 0])
            s.midi([0x91, 72, 100])
        return analysis.rms_dbfs(s.render(0.6)[int(0.3 * SR):])
    assert level(overlap=True) == pytest.approx(level(overlap=False), abs=1.5)


def test_amy_answers_a_program_change_with_its_own_preset():
    """Why the sketch handles PCs: the firmware's AMY loads a Juno preset over our pad
    (seen on the board too, 2026-12-07). The sketch's on_midi runs after this."""
    import amy
    s = sim()
    before = amy.get_synth_commands(1)
    s.midi([0xC0, 5])
    s.render(0.1)
    assert amy.get_synth_commands(1) != before


def program_change(s, channel, program):
    """A PC as the board handles it: AMY's own preset first, then the sketch's callback."""
    s.midi([0xC0 + channel - 1, program])
    s.sketch.on_midi(bytes([0xC0 + channel - 1, program]))
    s.render(0.1)


@pytest.mark.parametrize('program', [2, 0, len(PADS) + 1])   # Abyss, PC 0, and a PC past the end of the bank
def test_a_program_change_puts_our_pad_back(program):
    import amy
    s = sim(pad='abyss')
    s.render(0.1)
    ours = amy.get_synth_commands(1)
    program_change(s, 1, program)
    assert amy.get_synth_commands(1) == ours


def test_a_program_change_switches_pads():
    import amy
    sim(pad='glow').render(0.1)
    glow_cmds = amy.get_synth_commands(1)
    s = sim(pad='abyss')
    program_change(s, 1, s.sketch.PAD_BANK.index('glow') + 1)
    assert amy.get_synth_commands(1) == glow_cmds


def test_cv1_still_opens_the_pad_after_a_program_change():
    def brightness(volts):
        s = sim(pad='abyss', cv_volts=volts)
        program_change(s, 1, 1)   # Glow
        return analysis.spectral_centroid(s.play(scores.pad_chord(hold=2, tail=0))[int(SR):], SR)
    assert brightness(5) > 1.5 * brightness(0)


def test_a_program_change_puts_our_lead_and_its_bus_back():
    import amy
    s = sim(lead='hook')
    s.render(0.1)
    ours = amy.get_synth_commands(2)
    bus1 = [l for l in amy.dump_state().split('Z') if 'y1' in l and l.lstrip().startswith('G')]
    program_change(s, 2, 2)   # Hook
    assert amy.get_synth_commands(2) == ours
    assert [l for l in amy.dump_state().split('Z') if 'y1' in l and l.lstrip().startswith('G')] == bus1



def cc(s, number, value, channel=2):
    """An expression CC as the board handles it: AMY first (it ignores 74-77), then the sketch."""
    s.midi([0xB0 + channel - 1, number, value])
    s.sketch.on_midi(bytes([0xB0 + channel - 1, number, value]))


@pytest.mark.parametrize('lead', list(SK.LEADS))
def test_grit_adds_dirt_not_loudness(lead):
    def lufs(value):
        s = sim(lead=lead)
        cc(s, 77, value)
        return analysis.loudness_lufs(s.play(scores.lead_phrase(SK.TEMPO_BPM)), SR)
    assert abs(lufs(127) - lufs(0)) < 3


@pytest.mark.parametrize('lead', LEADS)
def test_brightness_opens_and_closes_every_lead(lead):
    def brightness(value):
        s = sim(lead=lead)
        cc(s, 74, value)
        return analysis.spectral_centroid(s.play(scores.lead_phrase(SK.TEMPO_BPM)), SR)
    assert brightness(0) < brightness(64) < brightness(127)


@pytest.mark.parametrize('lead', LEADS)
def test_brightness_at_0_keeps_the_lead_audible(lead):
    """#33: a near-sine lead closes less far, so it gets darker rather than fading out."""
    def level(value):
        s = sim(lead=lead)
        cc(s, 74, value)
        return analysis.rms_dbfs(s.play(scores.lead_phrase(SK.TEMPO_BPM)))
    assert level(0) > level(64) - 8


@pytest.mark.parametrize('kind,key', [('pad', 'glow'), ('pad', 'abyss'), ('pad', 'pluck'), ('lead', 'saw'), ('lead', 'hook')])
def test_a_harder_note_is_brighter(kind, key):
    """Above 1 kHz, against the whole sound: a harder note has a bigger share, not just more level."""
    def share(vel):
        synth, note = (SK.PAD_SYNTH, 57) if kind == 'pad' else (SK.LEAD_SYNTH, 69)
        x = sim(**{kind: key}).play(scores.Score('note', 3, [(0, 'on', (synth, note, vel))]))
        power = np.abs(np.fft.rfft(analysis.mono(x))) ** 2
        return power[np.fft.rfftfreq(len(x), 1 / SR) > 1000].sum() / power.sum()
    assert share(0.3) * 1.5 < share(1.0)


def test_echo_throw_lengthens_the_tail_and_dies_away():
    def tail(value, seconds):
        s = sim(lead='hook')
        cc(s, 75, value)
        x = s.play(scores.lead_phrase(SK.TEMPO_BPM, tail=seconds))
        return analysis.rms_dbfs(x[-SR:])
    assert tail(127, 4) > tail(0, 4) + 20
    assert tail(127, 20) < tail(127, 4) - 20     # feedback < 1: the throw fades out


# ---- Dub, the chord pad (pad synth 1, MIDI ch 1, pad bus 0) ----

def spectrum_peak(x, near_hz, tol=0.03):
    """(frequency, magnitude) of the strongest FFT bin within `tol` of `near_hz`."""
    seg = analysis.mono(x)
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)
    mags = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    band = (freqs > near_hz * (1 - tol)) & (freqs < near_hz * (1 + tol))
    i = np.argmax(np.where(band, mags, 0))
    return float(freqs[i]), float(mags[i])


def test_dub_plays_an_in_tune_minor_seventh_from_one_note():
    s = sim(pad='dub')
    s.note_on(SK.PAD_SYNTH, 57)
    x = s.render(2.0)[SR // 2:]
    floor = np.median(np.abs(np.fft.rfft(analysis.mono(x) * np.hanning(len(x)))))
    for note in (57, 60, 64, 67):   # A3 C4 E4 G4: 220, 261.6, 329.6, 392 Hz
        target = 440 * 2 ** ((note - 69) / 12)
        hz, mag = spectrum_peak(x, target)
        assert hz == pytest.approx(target, rel=0.01), note
        assert mag > 50 * floor, 'a chord tone is missing: %d' % note
    # the intervals stack as played: nothing strong a semitone away from the chord tones
    assert spectrum_peak(x, 277.2, 0.01)[1] < 0.1 * spectrum_peak(x, 261.6)[1]


def test_dub_releases_and_channel_3_is_ignored():
    s = sim(pad='dub')
    s.midi([0x90, 57, 100])
    s.render(0.1)
    s.midi([0x80, 57, 0])
    assert analysis.decay_time(s.render(3.0), SR, 0.0) < 3.0, 'a Dub note is stuck'
    s = sim(pad='dub')
    s.midi([0x92, 57, 100])      # ch 3: nothing listens
    assert analysis.rms_dbfs(s.render(0.5)) == -np.inf


def dub_levels(echo_on):
    """Dub's level over time, the space echo thrown (CC 75 at 127) or off."""
    s = sim(pad='dub')
    if echo_on:
        cc(s, 75, 127)
    else:
        import amy
        amy.send(bus=SK.SPACE_BUS, echo='0')
    s.note_on(SK.PAD_SYNTH, 57)
    head = s.render(0.12)   # a 16th at 124 BPM
    s.note_off(SK.PAD_SYNTH, 57)
    x = np.concatenate([head, s.render(3.5)])
    return lambda lo, hi: analysis.rms_dbfs(x[int(lo * SR):int(hi * SR)])


def test_the_space_echo_repeats_a_stab_at_the_tempo_sized_time():
    ms = SK.echo_ms(SK.SPACE_ECHO_DIV, SK.TEMPO_BPM) / 1000
    on, off = dub_levels(True), dub_levels(False)
    for k in (2, 3, 4):   # three repeats (the first one lands inside the note's own release), each one echo time apart
        t = k * ms   # measured from the note-on
        assert on(t - 0.2, t + 0.2) > off(t - 0.2, t + 0.2) + 10, 'repeat %d is missing' % k
    # the repeat arrives on the grid: quiet just before it, loud just after
    assert on(2 * ms + 0.02, 2 * ms + 0.1) > on(2 * ms - 0.1, 2 * ms - 0.02) + 6
    assert on(2.2, 3.0) > off(2.2, 3.0) + 6, 'the tail should still be going well after the note'


def test_a_program_change_to_dub_puts_our_pad_and_its_bus_back():
    import amy
    s = sim(pad='dub')
    s.render(0.1)
    ours = amy.get_synth_commands(SK.PAD_SYNTH)

    def bus_state():
        return [l for l in amy.dump_state().split('Z') if 'y%d' % SK.SPACE_BUS in l and l.lstrip().startswith('y')]
    bus = bus_state()
    for program in (3, 0, len(PADS) + 1):   # Dub, PC 0, and a PC past the end of the bank
        program_change(s, 1, program)
        assert amy.get_synth_commands(SK.PAD_SYNTH) == ours
        assert bus_state() == bus


def test_pc_3_on_ch_1_switches_from_glow_to_dub_and_back():
    import amy

    def synth_only():   # the bus line keeps stale echo fields once the echo is off (level 0), so leave it out
        return [l for l in amy.get_synth_commands(SK.PAD_SYNTH).split('\n') if not l.startswith('GC')]
    sim(pad='dub').render(0.1)
    dub_cmds = synth_only()
    s = sim(pad='glow')
    s.render(0.1)
    glow_cmds = synth_only()
    program_change(s, 1, 3)
    assert synth_only() == dub_cmds != glow_cmds
    program_change(s, 1, 1)
    assert synth_only() == glow_cmds


def test_a_dub_program_change_leaves_the_lead_alone():
    import amy
    s = sim()
    s.render(0.1)
    lead = amy.get_synth_commands(SK.LEAD_SYNTH)
    program_change(s, 1, 3)
    assert amy.get_synth_commands(SK.LEAD_SYNTH) == lead


def test_cv1_sweeps_dubs_cutoff():
    def brightness(volts):
        x = sim(pad='dub', cv_volts=volts).play(scores.stab_pattern(SK.TEMPO_BPM, bars=1, tail=0.5))
        return analysis.spectral_centroid(x, SR)
    low, mid, high = brightness(0.0), brightness(2.5), brightness(5.0)
    assert low < mid < high
    assert high > 1.5 * low


@pytest.mark.parametrize('pad', [k for k in PADS if SK.PADS[k]['voice'] == 'chord'])
def test_cc_76_lengthens_a_stab_and_opens_its_sweep(pad):
    def stab(value):
        s = sim(pad=pad)
        import amy
        for fx in ('echo', 'reverb'):     # the stab itself, not the space's tail
            amy.send(bus=SK.SPACE_BUS, **{fx: '0'})
        cc(s, 76, value, channel=1)
        s.note_on(SK.PAD_SYNTH, 57)
        head = s.render(0.12)
        s.note_off(SK.PAD_SYNTH, 57)
        return np.concatenate([head, s.render(1.5)])
    def length(x, floor_db=-40):
        t, level = analysis.envelope_db(x, SR, 0.01)
        return float(t[np.nonzero(level > level.max() + floor_db)[0][-1]])
    short, designed, long = stab(0), stab(64), stab(127)
    assert length(short) < length(designed) < length(long)
    head = slice(0, int(0.1 * SR))
    assert (analysis.spectral_centroid(short[head], SR) < analysis.spectral_centroid(designed[head], SR)
            < analysis.spectral_centroid(long[head], SR))


def test_the_lead_ccs_work_while_a_stab_plays():
    def brightness(value):
        t = sim(pad='dub', lead='hook')
        cc(t, 74, value)
        return analysis.spectral_centroid(t.play(scores.lead_phrase(SK.TEMPO_BPM)), SR)
    assert brightness(0) < brightness(127)


# ---- following the clock ----

def echo_fields(s, bus):
    """The bus's echo settings as AMY holds them: (level, delay ms, feedback, filter coefficient)."""
    import amy
    import re
    s.render(0.02)   # queued messages land on the next block
    state = amy.dump_state()
    m = re.search(r'y%dV[^M]*M([\d.]*),([\d.]*),([\d.]*),([\d.]*),([\d.]*)k' % bus, state)
    level, delay, _max, feedback, filt = (float(v) if v else None for v in m.groups())
    return level, delay, feedback, filt


PLAYING = {'pad': 'dub', 'lead': 'hook'}


def test_the_engine_counts_48_ticks_a_beat_on_either_clock():
    """What amy.sequencer_ticks() counts at the firmware's AMY commit: 48 a beat on its own
    clock, and 2 per MIDI clock byte (24 a beat) when following one: also 48 a beat, as the
    board confirmed (the test rig's OXI at 136 read 130 when the sketch assumed 50)."""
    import amy
    s = sim()
    amy.send(tempo=SK.TEMPO_BPM)
    t0 = amy.sequencer_ticks()
    s.render(10)
    per_beat = (amy.sequencer_ticks() - t0) / (s.blocks * 256 / SR) * 60 / SK.TEMPO_BPM
    assert per_beat == pytest.approx(SK.SEQ_TICKS_PER_BEAT, rel=0.005)
    try:
        amy.send(external_midi_sync=1)
        s.midi(bytes([0xFA]))
        t0 = amy.sequencer_ticks()
        for _ in range(48):                 # two beats of clock, one byte a block
            s.midi(bytes([0xF8]))
            s.render_blocks(1)
        assert amy.sequencer_ticks() - t0 == 96
    finally:
        amy.send(external_midi_sync=0)      # back to the engine's own clock for later tests


def test_a_tempo_change_keeps_the_echo_level_and_feedback():
    s = sim(pad='dub', lead='hook')
    before = {b: echo_fields(s, b) for b in (SK.SPACE_BUS,)}
    s.sketch.send_all(s.sketch.tempo_messages(100, PLAYING))
    after = {b: echo_fields(s, b) for b in (SK.SPACE_BUS,)}
    for bus in before:
        (lv0, _t0, fb0, f0), (lv1, t1, fb1, f1) = before[bus], after[bus]
        assert (lv1, fb1, f1) == (lv0, fb0, f0), 'the partial echo update reset bus %d' % bus
        assert t1 == pytest.approx(450, abs=1)   # a dotted 8th at 100 BPM


def test_a_tempo_change_mid_tail_keeps_the_lead_echo_going_on_the_new_grid():
    new_ms = SK.echo_ms(SK.SPACE_ECHO_DIV, 100) / 1000

    def render(tempo_at, early):
        s = sim(lead='soft')   # a near-sine: a 16-saw stack's beating trips the onset finder
        cc(s, 75, 96)       # most of the way to a throw: repeats loud enough to time
        if early:   # the control: the new tempo from the start
            s.sketch.send_all(s.sketch.tempo_messages(100, PLAYING))
        s.note_on(SK.LEAD_SYNTH, 69)
        parts = [s.render(0.08)]
        s.note_off(SK.LEAD_SYNTH, 69)
        parts.append(s.render(tempo_at - 0.08))
        if not early:
            s.sketch.send_all(s.sketch.tempo_messages(100, PLAYING))
        parts.append(s.render(3.0 - tempo_at))
        return np.concatenate(parts)
    control = render(0.15, early=True)
    changed = render(0.15, early=False)   # retimed before the first repeat lands
    late = render(0.5, early=False)       # retimed after the first repeat, with feedback in the line
    for x in (changed, late):
        assert np.isfinite(x).all()
    # the repeats land one new echo time apart, and fade like the control's
    first = analysis.onset_between(changed, SR, 0.08 + new_ms * 0.8, 0.08 + new_ms * 1.2)
    second = analysis.onset_between(changed, SR, first + new_ms * 0.8, first + new_ms * 1.2)
    assert second - first == pytest.approx(new_ms, abs=0.03)
    for lo, hi in ((0.4, 1.0), (1.0, 1.8), (1.8, 2.6)):
        a, b = changed[int(lo * SR):int(hi * SR)], control[int(lo * SR):int(hi * SR)]
        assert analysis.rms_dbfs(a) == pytest.approx(analysis.rms_dbfs(b), abs=2.0), (lo, hi)
    # Retimed with a repeat already in the feedback loop: the line jumps to the new read point, so
    # one extra repeat can land (heard, not harmful), but the tail is not cut and, once it settles,
    # the repeats step by the new time.
    assert analysis.rms_dbfs(late[int(1.0 * SR):int(2.0 * SR)]) > analysis.rms_dbfs(control[int(1.0 * SR):int(2.0 * SR)]) - 4
    onsets = repeat_onsets(late, after_s=0.7)
    assert len(onsets) >= 3, onsets
    assert (onsets[-1] - onsets[0]) / (len(onsets) - 1) == pytest.approx(new_ms, abs=0.03), onsets


def repeat_onsets(x, after_s, rise_db=8.0):
    """Times (s) where the level jumps up by `rise_db` within 40 ms: the start of each echo repeat."""
    t, level = analysis.envelope_db(x, SR, 0.02)
    onsets = []
    for i in range(2, len(t)):
        if t[i] > after_s and level[i] - level[i - 2] > rise_db and (not onsets or t[i] - onsets[-1] > 0.2):
            onsets.append(float(t[i]))
    return onsets


# ---- the pad drifts, with the pan drift a quarter cycle behind ----

def drift_phase_difference(phase, secs=34.0, tempo=124):
    """Degrees by which the stereo-width drift lags the filter drift, from sine fits at the drift
    rate. The voice plays dry: the space's chorus and echo move the measured phases."""
    import amy
    fits = {}
    for kind in ('width', 'filter'):
        s = sim(pad='glow')
        for fx in ('chorus', 'echo', 'reverb'):
            amy.send(bus=SK.SPACE_BUS, **{fx: '0'})
        s.sketch.PAN_DRIFT_PHASE = phase
        p = dict(s.sketch.PADS['glow'], **({'lfo_oct': 0} if kind == 'width' else {'pan_lfo_depth': 0}))
        s.sketch.send_all(s.sketch.pad_messages(p, tempo))
        s.note_on(SK.PAD_SYNTH, 57)
        s.note_on(SK.PAD_SYNTH, 64)
        x = s.render(secs)
        win = SR // 4
        series = []
        for i in range(len(x) // win):
            seg = x[i * win:(i + 1) * win]
            if kind == 'width':   # side energy over mid energy: the pan drift leans the sides in and out
                series.append(10 * np.log10(((seg[:, 0] - seg[:, 1]) ** 2).mean() / ((seg[:, 0] + seg[:, 1]) ** 2).mean()))
            else:
                series.append(analysis.spectral_centroid(seg, SR))
        t = (np.arange(len(series)) + 0) * 0.25
        keep = t >= 10   # past the attack and filter-envelope decay
        f = s.sketch.drift_hz(tempo)
        basis = np.c_[np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t), np.ones_like(t), t][keep]
        c = np.linalg.lstsq(basis, np.array(series)[keep], rcond=None)[0]
        fits[kind] = (np.degrees(np.arctan2(c[1], c[0])), np.hypot(c[0], c[1]))
    assert fits['width'][1] > 1.0 and fits['filter'][1] > 5, 'both drifts should be clearly present: %s' % fits
    return (fits['width'][0] - fits['filter'][0]) % 360


def test_the_pan_drift_starts_a_quarter_cycle_after_the_filter_drift():
    """PAN_DRIFT_PHASE moves the pan drift a quarter cycle against the filter drift. The
    measured phases carry a fixed offset of their own (the brightness fit sits ~55 degrees off
    the width fit with the phase at 0, at any drift depth), so the test checks the shift."""
    assert SK.PAN_DRIFT_PHASE == 0.25
    shift = (drift_phase_difference(SK.PAN_DRIFT_PHASE) - drift_phase_difference(0.0)) % 360
    assert shift == pytest.approx(90, abs=20) or shift == pytest.approx(270, abs=20), shift


# ---- Dub and the lead together ----

def dub_band(tempo=None):
    """Dub stabbing two chord roots (Am7 and Em7 voicings) under a lead phrase."""
    tempo = tempo or SK.TEMPO_BPM
    events = []
    for note in (57, 52):
        events += scores.stab_pattern(tempo, note=note).events
    lead = scores.lead_phrase(tempo)
    events += [(1.0 + t, a, args) for t, a, args in lead.events]
    return scores.Score('band', 8.0, events)


@pytest.mark.parametrize('cv', [0.0, 5.0])
@pytest.mark.parametrize('lead', LEADS)
def test_dub_plus_each_lead_stays_under_full_scale(lead, cv):
    x = sim(pad='dub', lead=lead, cv_volts=cv).play(dub_band())
    assert analysis.clipped_fraction(x) == 0
    assert analysis.peak_dbfs(x) < CEILING_DBFS, (lead, cv)


# ---- CPU layout: the lead split into one synth per stereo side ----

def one_synth_lead_messages(sk, p):
    """The v0.11 unison lead (both sides in one synth), rebuilt here as the reference sound."""
    msgs = [dict(synth=sk.LEAD_R_SYNTH, num_voices=0), dict(synth=2, num_voices=0),
            dict(synth=2, num_voices=sk.LEAD_VOICES, oscs_per_voice=3, bus=sk.SPACE_BUS),
            dict(synth=2, osc=2, wave=amy_mod().SINE, freq=p['vibrato_hz'], amp=1)]
    drive = dict(dist_clip=1, dist_drive=sk.lead_drive(p))
    msgs += sk.stereo_unison(2, p['copies'], p['cents'], p['width'], sk.OSC_AMP, sk.LEAD_VEL_SENS,
                             layers=p['layers'], layer_oct=p['layer_oct'], bp0=p['amp_env'], bp1=p['filter_env'],
                             filter_type=amy_mod().FILTER_LPF24, resonance=p['resonance'],
                             filter_freq=sk.lead_filter(p, None),
                             freq={'mod0': p['vibrato_oct']}, mod_source=2, **drive)
    sk.set_waves(msgs[-2:], p)
    return msgs + [dict(synth=2, portamento=p['glide_ms']), dict(synth=2, synth_level=p['level'])]


def amy_mod():
    import amy
    return amy


def midi_phrase(s, notes=(69, 72, 76, 74, 81), vel=110):
    out = []
    for n in notes:
        s.midi([0x91, n, vel])
        out.append(s.render(0.25))
        s.midi([0x81, n, 0])
        out.append(s.render(0.05))
    return np.concatenate(out + [s.render(1.0)])


@pytest.mark.parametrize('lead', [k for k in LEADS if SK.LEADS[k]['voice'] == 'unison'])
def test_the_split_lead_sounds_like_the_one_synth_lead(lead):
    """Played from MIDI ch 2, the two-synth lead renders sample for sample like v0.11's one synth.
    Glide and vibrato are off here: v0.11's two oscs stepped one vibrato LFO, which shifts the
    vibrato's phase a little with glide or when a voice restarts; nothing else differs."""
    split = sim(lead=lead)             # one engine: render each before starting the next
    p = dict(split.sketch.LEADS[lead], glide_ms=0, vibrato_oct=0)   # the engine's own wave numbers, not SK's stub names
    split.sketch.send_all(split.sketch.lead_messages(p))
    a = midi_phrase(split)
    one = sim(lead=lead)
    one.sketch.send_all(one_synth_lead_messages(one.sketch, p))
    b = midi_phrase(one)
    assert analysis.rms_dbfs(a) > -40
    assert np.array_equal(a, b)


def test_ch_2_plays_both_sides_of_the_lead():
    s = sim(lead='hook')                  # width 1.0: the left side is all left, the right all right
    x = midi_phrase(s)
    assert analysis.rms_dbfs(x[:, 0]) > -40 and analysis.rms_dbfs(x[:, 1]) > -40
    assert abs(analysis.rms_dbfs(x[:, 0]) - analysis.rms_dbfs(x[:, 1])) < 1


def midi_and_sketch(s, data):
    """MIDI as the board sees it: AMY acts on it first, then the sketch's callback."""
    s.midi(data)
    s.sketch.on_midi(bytes(data))


def lead_after(ending, pedal=0):
    """Hook (hard-panned: left side left, right side right) 0.6 s after `ending` a held note."""
    s = sim(lead='hook')
    s.midi([0xB1, 64, pedal])
    midi_and_sketch(s, [0x91, 69, 110])
    s.render(0.3)
    if ending == 'note off':
        s.midi([0x81, 69, 0])
    elif ending == 'all notes off':
        midi_and_sketch(s, [0xB1, 123, 0])
    s.render(0.6)                         # Hook's release is 200 ms; its echo keeps ringing
    x = s.render(0.3)
    return [analysis.rms_dbfs(x[:, ch]) for ch in (0, 1)]


def test_all_notes_off_on_ch_2_releases_both_sides():
    """AMY frees the voices on CC 123 without releasing them; the sketch rebuilds the part."""
    held, off, all_off = lead_after('hold'), lead_after('note off'), lead_after('all notes off')
    for ch in (0, 1):
        assert all_off[ch] < held[ch] - 6
        # 0.6 s on, both are echo tails near -40 dB; a side left sounding would sit ~20 dB up
        assert all_off[ch] < off[ch] + 2


@pytest.mark.parametrize('pad', ['glow', 'strings'])
@pytest.mark.parametrize('cc_number', [120, 123])
@pytest.mark.parametrize('pedal', [0, 127])
def test_all_notes_off_on_ch_1_silences_a_held_pad(pad, cc_number, pedal):
    def level(cut):
        s = sim(pad=pad)
        midi_and_sketch(s, [0xB0, 64, pedal])
        midi_and_sketch(s, [0x90, 57, 100])
        s.render(0.5)
        if pedal:
            midi_and_sketch(s, [0x80, 57, 0])      # the pedal alone holds it now
        if cut:
            midi_and_sketch(s, [0xB0, cc_number, 0])
        s.render(1.0)
        return analysis.rms_dbfs(s.render(0.3))
    assert level(cut=True) < level(cut=False) - 15


def test_the_sustain_pedal_holds_both_sides_of_the_lead():
    held, down, up = lead_after('hold'), lead_after('note off', pedal=127), lead_after('note off')
    for ch in (0, 1):
        assert down[ch] == pytest.approx(held[ch], abs=0.5)
        assert up[ch] < held[ch] - 6


def test_sirens_after_hook_plays_on_synth_2_alone():
    import amy
    s = sim(lead='hook')
    program_change(s, 2, SK.LEAD_BANK.index('sirens') + 1)
    assert amy.get_synth_commands(SK.LEAD_R_SYNTH) in ('', None) or 'iv' not in amy.get_synth_commands(SK.LEAD_R_SYNTH)
    assert 'io' not in amy.get_synth_commands(SK.LEAD_SYNTH), 'the note map went with the rebuild'
    assert analysis.rms_dbfs(midi_phrase(s)) > -40


def test_boot_frees_the_firmwares_drum_kit():
    """The board boots with the GM kit on ch 10 (amyboard.py sends i10K384iv1); the sketch frees it."""
    import amy
    def ch_10_note(cleanup):
        s = sim()
        amy.send_raw('i10K384iv1Z')
        if cleanup:
            s.sketch.send_all(s.sketch.cleanup_messages())
        s.render(0.1)
        quiet = s.render(0.3)
        s.midi([0x99, 36, 120])
        return analysis.rms_dbfs(quiet), analysis.rms_dbfs(s.render(0.3)), amy.get_synth_commands(10)
    _, kit, _ = ch_10_note(False)
    quiet, freed, left = ch_10_note(True)
    assert kit > -50, 'the kit plays before the sketch frees it'
    assert freed == quiet and 'iv' not in (left or '')
    s = sim()
    s.sketch.send_all(s.sketch.cleanup_messages())   # already gone (the sim boots without it): still fine
    assert analysis.rms_dbfs(midi_phrase(s)) > -40


def test_with_nothing_routed_cv1_changes_nothing():
    """CV routing (#26): with no routing saved, CV does nothing."""
    a = sim(pad='abyss', cv_volts=0.0, routing={}).play(scores.pad_chord(notes=(57,), hold=1, tail=0))
    b = sim(pad='abyss', cv_volts=5.0, routing={}).play(scores.pad_chord(notes=(57,), hold=1, tail=0))
    assert np.array_equal(a, b)
