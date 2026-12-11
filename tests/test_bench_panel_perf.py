"""bench/panel_perf.py (the panel's cost per timer call, desktop) and bench/panel_board.py
(the same on the board) stay runnable."""
import subprocess
import sys
from pathlib import Path

import pytest

from bench import panel_perf

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('name', list(panel_perf.SCENARIOS))
def test_every_scenario_runs_and_redraws(name):
    r = panel_perf.run(name, 30)
    assert r['redraws'] > 0 and r['us_call'] > 0 and r['peak_b'] >= 0


def test_the_board_script_is_valid_micropython(tmp_path):
    exe = Path(sys.executable).with_name('mpy-cross')
    if not exe.exists():
        pytest.skip('mpy-cross not installed (uv sync --dev)')
    result = subprocess.run([str(exe), '-o', str(tmp_path / 'b.mpy'), str(ROOT / 'bench' / 'panel_board.py')],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
