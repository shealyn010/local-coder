from local_coder.jobs import Edit, Job, NewFile

DENY = [".env", "*.pem", "*.key", ".ssh", "AppData", ".git"]


def mk(tmp_path, name, text):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="")
    return p


def test_apply_unique_edit_and_diff(tmp_path):
    p = mk(tmp_path, "a.py", "x = 1\ny = 2\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    assert job.apply([Edit("a.py", "x = 1", "x = 42")], []) == []
    assert p.read_text(encoding="utf-8") == "x = 42\ny = 2\n"
    d = job.diff()
    assert "-x = 1" in d and "+x = 42" in d


def test_ambiguous_search_rejected(tmp_path):
    p = mk(tmp_path, "a.py", "x = 1\nx = 1\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    errs = job.apply([Edit("a.py", "x = 1", "x = 2")], [])
    assert errs and "matches 2 times" in errs[0]
    assert p.read_text(encoding="utf-8") == "x = 1\nx = 1\n"


def test_missing_search_rejected(tmp_path):
    p = mk(tmp_path, "a.py", "x = 1\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    errs = job.apply([Edit("a.py", "nope", "x")], [])
    assert errs and "not found" in errs[0]
    assert p.read_text(encoding="utf-8") == "x = 1\n"


def test_edit_outside_allowlist_rejected(tmp_path):
    mk(tmp_path, "a.py", "x = 1\n")
    p = mk(tmp_path, "b.py", "y = 1\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    errs = job.apply([Edit("b.py", "y = 1", "y = 2")], [])
    assert errs and "not allowed" in errs[0]
    assert p.read_text(encoding="utf-8") == "y = 1\n"


def test_traversal_rejected(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    job = Job.create(proj, ["a.py"], DENY)
    errs = job.apply([], [NewFile("../evil.py", "boom")])
    assert errs
    assert not (tmp_path / "evil.py").exists()


def test_batch_atomic(tmp_path):
    a = mk(tmp_path, "a.py", "x = 1\n")
    b = mk(tmp_path, "b.py", "y = 1\n")
    job = Job.create(tmp_path, ["a.py", "b.py"], DENY)
    errs = job.apply([Edit("a.py", "x = 1", "x = 2"), Edit("b.py", "zzz", "y = 2")], [])
    assert len(errs) == 1
    assert a.read_text(encoding="utf-8") == "x = 1\n"
    assert b.read_text(encoding="utf-8") == "y = 1\n"


def test_crlf_preserved(tmp_path):
    p = tmp_path / "a.py"
    p.write_bytes(b"x = 1\r\ny = 2\r\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    assert job.apply([Edit("a.py", "x = 1\ny = 2", "x = 3\ny = 2")], []) == []
    assert p.read_bytes() == b"x = 3\r\ny = 2\r\n"


def test_new_file_and_revert(tmp_path):
    a = mk(tmp_path, "a.py", "x = 1\n")
    job = Job.create(tmp_path, ["a.py", "pkg/new.py"], DENY)
    assert job.apply([Edit("a.py", "x = 1", "x = 9")], [NewFile("pkg/new.py", "z = 0\n")]) == []
    assert (tmp_path / "pkg/new.py").exists()
    assert "+z = 0" in job.diff()
    job.revert()
    assert a.read_text(encoding="utf-8") == "x = 1\n"
    assert not (tmp_path / "pkg/new.py").exists()


def test_load_existing_job(tmp_path):
    a = mk(tmp_path, "a.py", "x = 1\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    job.apply([Edit("a.py", "x = 1", "x = 5")], [])
    Job.load(tmp_path, job.job_id, DENY).revert()
    assert a.read_text(encoding="utf-8") == "x = 1\n"


def test_gitignore_created(tmp_path):
    Job.create(tmp_path, [], DENY)
    assert (tmp_path / ".local-coder/.gitignore").read_text(encoding="utf-8").strip() == "*"


def test_dot_slash_paths_normalized(tmp_path):
    p = mk(tmp_path, ".cfg/a.py", "x = 1\n")
    job = Job.create(tmp_path, ["./.cfg/a.py"], DENY)
    assert job.apply([Edit(r".cfg\a.py","x = 1", "x = 2")], []) == []
    assert p.read_text(encoding="utf-8") == "x = 2\n"


def test_directory_in_files_rejected(tmp_path):
    import pytest
    from local_coder.safety import PathError
    (tmp_path / "src").mkdir()
    with pytest.raises(PathError):
        Job.create(tmp_path, ["src"], DENY)


def test_empty_search_on_missing_file_creates_it(tmp_path):
    job = Job.create(tmp_path, ["pkg/new.py"], DENY)
    assert job.apply([Edit("pkg/new.py", "", "z = 1\n")], []) == []
    assert (tmp_path / "pkg/new.py").read_text(encoding="utf-8") == "z = 1\n"


def test_empty_search_on_existing_file_rejected(tmp_path):
    mk(tmp_path, "a.py", "x = 1\n")
    job = Job.create(tmp_path, ["a.py"], DENY)
    errs = job.apply([Edit("a.py", "", "y")], [])
    assert errs and "empty" in errs[0]
