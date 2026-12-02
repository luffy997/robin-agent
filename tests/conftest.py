"""测试不读取或创建开发者的用户配置。"""

import pytest
import os


@pytest.fixture(autouse=True)
def isolated_user_config(tmp_path, monkeypatch):
    original = dict(os.environ)
    monkeypatch.setattr("robin.config.user_config_dir", lambda: tmp_path / "user-config")
    try:
        yield
    finally:
        monkeypatch.undo()
        os.environ.clear()
        os.environ.update(original)
