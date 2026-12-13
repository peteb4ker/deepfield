import pytest

from bench import scores


def ons(score):
    return [e for e in score.sorted_events() if e[1] == 'on']


def test_pad_chord():
    s = scores.pad_chord(hold=6, tail=9)
    assert (s.name, s.duration) == ('chord', 15)
    assert [e[2] for e in ons(s)] == [(1, n, 1.0) for n in scores.AM7]
    assert {e[0] for e in s.events if e[1] == 'off'} == {6}


def test_pad_sweep_ramps_cv_up_and_back():
    s = scores.pad_sweep(hold=10, top_volts=5, step=0.1)
    cv = [(t, v) for t, a, v in s.sorted_events() if a == 'cv']
    assert cv[0] == (0.0, 0.0) and cv[-1][1] == pytest.approx(0)
    assert max(v for _, v in cv) == pytest.approx(5)
    assert dict(cv)[5.0] == pytest.approx(5)
    assert all(0 <= v <= 5 for _, v in cv)


def test_sorted_events_put_cv_then_releases_before_new_notes():
    s = scores.Score('x', 1, [(0.5, 'on', (1, 60, 1)), (0.5, 'off', (1, 59)), (0.5, 'cv', 1.0)])
    assert [e[1] for e in s.sorted_events()] == ['cv', 'off', 'on']


def note_spans(score):
    """[(on time, off time, note)], pairing each note-on with its own release."""
    spans, open_notes = [], {}
    for t, action, args in score.sorted_events():
        if action == 'on':
            open_notes.setdefault(args[1], []).append(t)
        elif action == 'off':
            spans.append((open_notes[args[1]].pop(0), t, args[1]))
    return sorted(spans)


def test_lead_phrase_plays_the_phrase_detached_at_tempo():
    s = scores.lead_phrase(120)
    beat = 0.5
    spans = note_spans(s)
    starts, b = [], 0.0
    for n, beats in scores.PHRASE:
        if n is not None:
            starts.append((b * beat, n))
        b += beats
    assert [on for on, _off, _n in spans] == pytest.approx([t for t, _n in starts])
    assert [n for *_t, n in spans] == [n for _t, n in starts]
    for (on, off, _n), (next_on, _o, _m) in zip(spans, spans[1:]):
        assert off <= next_on, 'overlapping notes trip the mono-lead release bug'
    last_on, last_off, _ = spans[-1]
    assert last_off - last_on == pytest.approx(scores.PHRASE[-1][1] * beat)
    assert s.duration == pytest.approx(last_off + 4.0)


def test_lead_phrase_softens_off_beat_notes():
    vels = {round(t, 6): args[2] for t, action, args in scores.lead_phrase(120).events if action == 'on'}
    assert vels[0.0] == 1.0
    assert scores.ACCENT in vels.values()


def test_phrase_notes_are_distinct_enough_to_glide():
    assert len({n for n, _b in scores.PHRASE if n is not None}) > 3


def test_lead_ping():
    s = scores.lead_ping(length=0.08, tail=3)
    assert [e[1] for e in s.sorted_events()] == ['on', 'off'] and s.duration == pytest.approx(3.08)


def test_scores_for():
    assert [s.name for s in scores.scores_for('pad', 124)] == ['chord', 'sweep']
    assert [s.name for s in scores.scores_for('lead', 124)] == ['phrase']
    assert [s.name for s in scores.scores_for('pad', 124, 'unison')] == ['chord', 'sweep']
    assert [s.name for s in scores.scores_for('pad', 124, 'chord')] == ['stabs']
    assert [s.name for s in scores.scores_for('lead', 124, 'pair')] == ['phrase']


def test_stab_pattern_is_off_beat_sixteenths_on_the_root():
    s = scores.stab_pattern(120, bars=2, tail=5)
    beat = 0.5
    spans = note_spans(s)
    assert len(spans) == 8 and {n for *_t, n in spans} == {57}
    assert [on for on, _o, _n in spans] == pytest.approx([i * beat + beat / 2 for i in range(8)])
    assert all(off - on == pytest.approx(beat / 4) for on, off, _n in spans)
    assert {e[2][0] for e in s.events} == {scores.PAD_SYNTH} == {1}
    assert {e[2][2] for e in ons(s)} == {1.0}
    assert s.duration == pytest.approx(8 * beat + 5)
