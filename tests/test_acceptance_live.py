"""End-to-end checks against the real local model. Run: uv run pytest -m slow -q"""
import shutil
import sys
from pathlib import Path

import pytest

from local_coder.config import load_config
from local_coder.jobs import Job
from local_coder.llm import LlamaClient
from local_coder.memory import MemoryStore
from local_coder.tools.digest import digest
from local_coder.tools.implement import implement
from local_coder.tools.read import read

pytestmark = pytest.mark.slow
FIXTURE = Path(__file__).parent / "fixtures" / "sample_proj"
QWEN_PY = Path(r"D:\PythonProject\llm_token_controller\qwen.py")
PYTEST = f'"{sys.executable}" -m pytest -q -p no:cacheprovider --noconftest -c NUL --rootdir .'


@pytest.fixture(scope="module")
def live():
    cfg = load_config()
    return cfg, LlamaClient(cfg)


@pytest.fixture
def proj(tmp_path):
    dst = tmp_path / "proj"
    shutil.copytree(FIXTURE, dst)
    return dst


def test_implement_fixes_merge_bug(live, proj):
    cfg, client = live
    spec = ("merge_intervals in merge.py has bugs: it must sort the input by start, merge intervals that overlap "
            "OR touch (start == previous end), return new lists and never mutate the input. Fix it.")
    r = implement(client, cfg, proj, spec, ["merge.py"], f"{PYTEST} tests/test_merge.py",
                  memory=MemoryStore(proj, cfg.deny_patterns))
    print(r["status"], r["attempts"], r["profile"], r["local_tokens"])
    assert r["status"] == "passed", r


def test_impossible_spec_fails_and_reverts(live, proj):
    cfg, client = live
    original = (proj / "merge.py").read_bytes()
    spec = "Change merge_intervals so that it returns the input list unchanged, without sorting or merging."
    r = implement(client, cfg, proj, spec, ["merge.py"], f"{PYTEST} tests/test_merge.py", max_attempts=1)
    assert r["status"] == "failed"
    Job.load(proj, r["job_id"], cfg.deny_patterns).revert()
    assert (proj / "merge.py").read_bytes() == original


@pytest.mark.skipif(not QWEN_PY.is_file(), reason="reference file not present")
def test_read_lists_top_level_names(live, tmp_path):
    import ast
    cfg, client = live
    shutil.copy(QWEN_PY, tmp_path / "qwen.py")
    names = [n.name for n in ast.parse(QWEN_PY.read_text(encoding="utf-8")).body
             if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    r = read(client, cfg, tmp_path, ["qwen.py"], "List every top-level function and class name in this file.",
             max_answer_words=400)
    found = sum(1 for n in names if n in r["answer"])
    print(found, "/", len(names))
    assert found >= len(names) - 2


def test_digest_failing_pytest(live, proj):
    from dataclasses import replace
    cfg, client = live
    cfg = replace(cfg, digest_passthrough_tokens=10)
    r = digest(client, cfg, proj, cmd=f"{PYTEST} tests/test_duration.py")
    assert r["passthrough"] is False
    assert len(r["result"]["failures"]) == 5, r["result"]
