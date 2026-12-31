"""Atomic host evidence must survive interrupted writes."""
import json

import pytest

from scripts.build_harness.isolated import fsutil


def test_atomic_json_keeps_old_receipt_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    fsutil.atomic_write_json(path, {"attempt": 1})
    assert path.stat().st_mode & 0o777 == 0o600

    def fail(*args):
        raise OSError("simulated full disk")

    with monkeypatch.context() as patch:
        patch.setattr(fsutil.os, "replace", fail)
        with pytest.raises(OSError):
            fsutil.atomic_write_json(path, {"attempt": 2})
    assert list(tmp_path.iterdir()) == [path]
    assert json.loads(path.read_text()) == {"attempt": 1}
    fsutil.atomic_write_json(path, {"attempt": 3})
    assert json.loads(path.read_text()) == {"attempt": 3}
