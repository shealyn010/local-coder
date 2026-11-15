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
