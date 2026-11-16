import subprocess
import sys
import time

import pytest

from local_coder.state import Busy, job_lock, read_last_used, touch_last_used


def test_lock_second_holder_busy(tmp_path):
    with job_lock(tmp_path):
        with pytest.raises(Busy):
            with job_lock(tmp_path):
                pass


def test_lock_released_after_exit(tmp_path):
    with job_lock(tmp_path):
        pass
    with job_lock(tmp_path):
        pass


def test_lock_cross_process(tmp_path):
    code = (
        "import sys, time; sys.path.insert(0, r'src');"
        "from local_coder.state import job_lock;"
        f"cm = job_lock(__import__('pathlib').Path(r'{tmp_path}')); cm.__enter__();"
        "print('locked', flush=True); time.sleep(4)"
    )
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "locked"
        t0 = time.time()
        with pytest.raises(Busy):
            with job_lock(tmp_path):
                pass
        assert time.time() - t0 < 1
    finally:
        p.kill()


def test_last_used_roundtrip(tmp_path):
    assert read_last_used(tmp_path) == 0.0
    touch_last_used(tmp_path)
    assert abs(read_last_used(tmp_path) - time.time()) < 5


def test_unreadable_last_used_counts_as_recent(tmp_path):
    """A half-written/empty last_used must never look like 'idle since 1970' (that stops a busy server)."""
    (tmp_path / "last_used").write_text("", encoding="utf-8")
    assert abs(read_last_used(tmp_path) - time.time()) < 5


def test_missing_last_used_is_zero(tmp_path):
    assert read_last_used(tmp_path) == 0.0


def test_touch_last_used_leaves_no_temp_files(tmp_path):
    for _ in range(20):
        touch_last_used(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["last_used"]
