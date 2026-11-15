import sys
import time

import psutil

from local_coder.proc import run_cmd

PY = f'"{sys.executable}"'


def test_exit_code_and_output(tmp_path):
    r = run_cmd(f"{PY} -c \"print('hi'); raise SystemExit(3)\"", tmp_path, 30)
    assert r.exit_code == 3 and "hi" in r.output and not r.timed_out


def test_runs_in_cwd(tmp_path):
    (tmp_path / "marker.txt").write_text("x")
    r = run_cmd(f"{PY} -c \"import os; print(os.path.exists('marker.txt'))\"", tmp_path, 30)
    assert "True" in r.output


def test_timeout_kills_tree(tmp_path):
    pidfile = tmp_path / "child.pid"
    script = tmp_path / "parent.py"
    script.write_text(
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        f"open(r'{pidfile}', 'w').write(str(p.pid))\n"
        "time.sleep(30)\n"
    )
    t0 = time.time()
    r = run_cmd(f'{PY} "{script}"', tmp_path, 3)
    assert r.timed_out and r.exit_code is None
    assert time.time() - t0 < 15
    child = int(pidfile.read_text())
    time.sleep(1)
    assert not psutil.pid_exists(child) or psutil.Process(child).status() == psutil.STATUS_ZOMBIE


def test_gbk_output(tmp_path):
    r = run_cmd(f"{PY} -c \"import sys; sys.stdout.buffer.write('失败'.encode('gbk'))\"", tmp_path, 30)
    assert "失败" in r.output


def test_garbage_bytes_no_crash(tmp_path):
    r = run_cmd(f"{PY} -c \"import sys; sys.stdout.buffer.write(bytes([255, 254, 0, 129]))\"", tmp_path, 30)
    assert isinstance(r.output, str)


def test_stderr_merged(tmp_path):
    r = run_cmd(f"{PY} -c \"import sys; sys.stderr.write('ERRMSG')\"", tmp_path, 30)
    assert "ERRMSG" in r.output
