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


def test_check_root_ok(tmp_path):
    from local_coder.safety import check_root
    assert check_root(tmp_path) == tmp_path.resolve()


def test_check_root_missing(tmp_path):
    from local_coder.safety import check_root
    with pytest.raises(PathError, match="does not exist"):
        check_root(tmp_path / "nope")


@pytest.mark.parametrize("raw", [
    r"C:\Users\u\AppData\Local\Packages\OpenAI.Codex_2p2nqsd0c76g0\AC\#!sandbox.{76a680d0}\Temp\proj",
    "C:/Users/u/AppData/Local/Packages/openai.codex_x/ac/#!sandbox.{1}/temp/p",
])
def test_check_root_rejects_codex_sandbox(raw):
    from local_coder.safety import check_root
    with pytest.raises(PathError, match="sandbox"):
        check_root(Path(raw))
