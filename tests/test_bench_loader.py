import sys

import pytest

from bench.loader import AmyStub, Anything, load


def test_stub_names_constants_and_records_sends():
    amy = AmyStub()
    assert amy.SAW_DOWN == 'SAW_DOWN'
    assert isinstance(amy.render_load, Anything)
    amy.send(synth=1, osc=0)
    assert amy.sent == [{'synth': 1, 'osc': 0}]


def test_anything_absorbs_attribute_chains_and_calls():
    assert isinstance(Anything().a.b(1, x=2).c, Anything)


def test_stub_does_not_fake_dunders():
    with pytest.raises(AttributeError):
        AmyStub().__wrapped__


def test_load_runs_the_sketch_against_stubs(tmp_path):
    path = tmp_path / 'sketch.py'
    path.write_text('import amy, amyboard, midi\nX = amy.FILTER_LPF24\namy.send(bus=0, volume=4)\n'
                    'amyboard.cv_in(channel=0)\n')
    module = load(path)
    assert module.X == 'FILTER_LPF24'
    assert module.amy.sent == [{'bus': 0, 'volume': 4}]
    assert module.__file__ == str(path)


def test_load_restores_sys_modules(tmp_path, monkeypatch):
    sentinel = object()
    monkeypatch.setitem(sys.modules, 'amy', sentinel)
    monkeypatch.delitem(sys.modules, 'amyboard', raising=False)
    path = tmp_path / 'sketch.py'
    path.write_text('import amy\n')
    load(path)
    assert sys.modules['amy'] is sentinel
    assert 'amyboard' not in sys.modules


def test_load_restores_sys_modules_when_the_sketch_crashes(tmp_path):
    path = tmp_path / 'sketch.py'
    path.write_text('import amy\nraise RuntimeError("boot failed")\n')
    with pytest.raises(RuntimeError, match='boot failed'):
        load(path)
    assert 'amy' not in sys.modules or not isinstance(sys.modules['amy'], AmyStub)


def test_load_can_boot_into_a_given_amy(tmp_path):
    """The simulator passes the real engine; any module-like object works."""
    import types
    real = types.ModuleType('amy')
    real.SAW_DOWN = 3
    real.calls = []
    real.send = lambda **kw: real.calls.append(kw)
    path = tmp_path / 'sketch.py'
    path.write_text('import amy\namy.send(wave=amy.SAW_DOWN)\n')
    module = load(path, amy=real)
    assert module.amy is real and real.calls == [{'wave': 3}]


def test_patchbook_reexports_the_shared_loader():
    import bench.loader
    import patchbook.sketch
    assert patchbook.sketch.load is bench.loader.load
