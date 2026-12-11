import types
from pathlib import Path

import pytest

from bench import __main__ as cli
from bench import live, scores
from bench.sim import Sim, available

SKETCH = Path(__file__).resolve().parents[1] / 'sketch.py'


def test_parse_args():
    a = cli.parse_args(['audition', 'abyss', '--out', 'x'])
    assert (a.command, a.patches, a.out, a.sketch) == ('audition', ['abyss'], 'x', 'sketch.py')
    lv = cli.parse_args(['live', '--pad', 'glow', '--cv', '3.5', '--score', 'chord'])
    assert (lv.pad, lv.cv, lv.score, lv.port) == ('glow', 3.5, 'chord', None)
    assert cli.parse_args(['live', '--pad', 'dub', '--score', 'stabs']).score == 'stabs'
    with pytest.raises(SystemExit):
        cli.parse_args([])


def test_ports_command(monkeypatch, capsys):
    monkeypatch.setattr(live, 'input_ports', lambda: ['USB Sequencer', 'IAC Bus'])
    cli.main(['ports'])
    assert capsys.readouterr().out.splitlines() == ['USB Sequencer', 'IAC Bus']


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_audition_command(tmp_path, capsys):
    results = cli.main(['--sketch', str(SKETCH), 'audition', 'hook', '--out', str(tmp_path)])
    out = capsys.readouterr().out
    assert len(results) == 1 and (tmp_path / 'hook-phrase.wav').exists()
    assert 'hook' in out and str(tmp_path) in out


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_audition_command_plays_dub_the_stab_pattern(tmp_path, capsys):
    results = cli.main(['--sketch', str(SKETCH), 'audition', 'dub', '--out', str(tmp_path)])
    assert [(r.kind, r.patch, r.score) for r in results] == [('pad', 'dub', 'stabs')]
    assert (tmp_path / 'dub-stabs.wav').exists()


def test_choose_port():
    assert live.choose_port(['IAC Bus', 'USB Sequencer MKII'], 'sequencer') == 'USB Sequencer MKII'
    assert live.choose_port(['IAC Bus', 'USB Sequencer'], None) == 'IAC Bus'
    with pytest.raises(SystemExit, match='No MIDI input matching'):
        live.choose_port(['IAC Bus'], 'sequencer')
    with pytest.raises(SystemExit, match='No MIDI input ports'):
        live.choose_port([], None)


def test_forward_sends_the_message_bytes():
    sent = []
    fake_sim = types.SimpleNamespace(midi=sent.append)
    live.forward(types.SimpleNamespace(bytes=lambda: [0x91, 72, 100]), fake_sim)
    assert sent == [[0x91, 72, 100]]


class FakeSim:
    """Stands in for a live Sim so tests never open the speakers."""
    made = []

    def __init__(self, sketch_path, pad=None, lead=None, cv_volts=None, live=False, routing=None):
        self.args = (sketch_path, pad, lead, cv_volts, live)
        self.routing = routing
        self.pad, self.lead, self.cv = pad or 'abyss', lead or 'hook', 2.5 if cv_volts is None else cv_volts
        self.sketch = types.SimpleNamespace(TEMPO_BPM=124)
        self.played = []
        FakeSim.made.append(self)

    def play_live(self, score):
        self.played.append(score.name)


@pytest.mark.parametrize('name', ['chord', 'sweep', 'phrase', 'stabs'])
def test_live_plays_a_score(monkeypatch, capsys, name):
    monkeypatch.setattr(live, 'Sim', FakeSim)
    s = live.run('sketch.py', pad='glow', cv=3.0, score=name)
    assert s.args == ('sketch.py', 'glow', None, 3.0, True) and s.played == [name]
    assert 'glow pad + hook lead, CV1 3.00 V' in capsys.readouterr().out


def test_live_listens_to_midi_until_interrupted(monkeypatch, capsys):
    import mido
    monkeypatch.setattr(live, 'Sim', FakeSim)
    monkeypatch.setattr(live, 'input_ports', lambda: ['USB Sequencer'])
    opened = {}

    class Port:
        def __init__(self, name, callback):
            opened.update(name=name, callback=callback)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            opened['closed'] = True

    monkeypatch.setattr(mido, 'open_input', Port)

    def sleep(_):
        raise KeyboardInterrupt

    s = live.run('sketch.py', sleep=sleep)
    s.midi = lambda data: opened.setdefault('got', data)
    opened['callback'](mido.Message('note_on', channel=1, note=72, velocity=100))
    assert opened['name'] == 'USB Sequencer' and opened['closed'] and opened['got'] == [0x91, 72, 100]
    assert 'Listening on MIDI input: USB Sequencer' in capsys.readouterr().out


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_play_live_keeps_time(monkeypatch):
    """Timing logic only: an offline Sim with a fake clock, so nothing reaches the speakers."""
    s = Sim(SKETCH)
    applied, now, slept = [], [0.0], []
    monkeypatch.setattr(s, 'apply', lambda action, args: applied.append((now[0], action)))

    def sleep(dt):
        slept.append(dt)
        now[0] += dt

    s.play_live(scores.Score('x', 2.0, [(0.5, 'on', (1, 60, 1)), (1.0, 'off', (1, 60))]),
                sleep=sleep, clock=lambda: now[0])
    assert applied == [(0.5, 'on'), (1.0, 'off')] and sum(slept) == pytest.approx(2.0)


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_live_sim_refuses_to_render_arrays():
    s = Sim(SKETCH)
    s.live = True
    with pytest.raises(RuntimeError, match='speakers'):
        s.render(0.1)


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_unknown_score_action():
    with pytest.raises(ValueError):
        Sim(SKETCH).apply('wiggle', None)


def test_sim_explains_a_missing_engine(monkeypatch):
    import bench.sim
    monkeypatch.setattr(bench.sim, 'c_amy', None)
    assert not bench.sim.available()
    with pytest.raises(RuntimeError, match='uv sync --dev'):
        bench.sim.Sim(SKETCH)
