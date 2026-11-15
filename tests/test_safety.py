from pathlib import Path

import pytest

from local_coder.safety import PathError, is_denied, resolve_in_root

DENY = [".env", "*.pem", "*.key", ".ssh", "AppData", ".git"]


@pytest.mark.parametrize("rel", ["../x.py", "C:/Windows/x", "a/../../b", ".env", "sub/.ssh/id", "k.pem", "/etc/passwd"])
def test_resolve_rejects(tmp_path, rel):
    with pytest.raises(PathError):
        resolve_in_root(tmp_path, rel, DENY)


def test_resolve_ok(tmp_path):
    assert resolve_in_root(tmp_path, "src/a.py", DENY) == (tmp_path / "src/a.py").resolve()


def test_resolve_inner_dotdot_ok(tmp_path):
    assert resolve_in_root(tmp_path, "src/x/../a.py", DENY) == (tmp_path / "src/a.py").resolve()


def test_is_denied_segments():
    assert is_denied(Path("proj/.git/config"), DENY)
    assert is_denied(Path("C:/Users/u/AppData/x.txt"), DENY)
    assert not is_denied(Path("proj/src/environment.py"), DENY)
