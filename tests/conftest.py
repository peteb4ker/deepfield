"""sketch.py runs on the board's MicroPython. These tests run it on the desktop
against a stub `amy` (from the patch-book skill's loader) and check what it
would send."""
from pathlib import Path

import pytest

from bench.loader import load

ROOT = Path(__file__).resolve().parents[1]
SKETCH = ROOT / 'sketch.py'


@pytest.fixture(scope='module')
def sk():
    """sketch.py, loaded and booted once against the stub."""
    return load(SKETCH)


@pytest.fixture
def fresh():
    """sketch.py loaded anew, for tests that change its state (MIDI handler, playing sounds)."""
    return load(SKETCH)
