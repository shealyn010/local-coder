import pytest

from local_coder import server_mgr as sm


@pytest.mark.slow
def test_start_and_stop_real_server(cfg):
    if sm._health(cfg):
        pytest.skip("a llama-server is already running on the configured port")
    info = sm.ensure_server(cfg)
    print("profile:", info.profile, "|", info.note)
    assert info.owned and sm._health(cfg)
    assert sm.stop_server(cfg)
    assert not sm._health(cfg)
