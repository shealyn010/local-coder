from dataclasses import replace

import pytest

from local_coder.config import load_config


@pytest.fixture
def cfg(tmp_path):
    return replace(load_config(), state_dir=tmp_path / "state")
