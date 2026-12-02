import os
import stat

import pytest

from robin.cli import build_agent, build_arg_parser, main
from robin.config import ensure_user_config, import_user_config, load_user_config


def test_user_files_created_private_without_overwriting():
    root = ensure_user_config()
    for name in ("config.env", "auth.env"):
        assert stat.S_IMODE((root / name).stat().st_mode) == 0o600
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    (root / "auth.env").write_text("ROBIN_DEEPSEEK_API_KEY=kept\n")
    ensure_user_config()
    assert "kept" in (root / "auth.env").read_text()


def test_import_splits_credentials_preserves_existing_and_has_no_network(tmp_path, capsys):
    source = tmp_path / "source.env"
    source.write_text('ROBIN_PROVIDER=deepseek\nROBIN_DEEPSEEK_MODEL="custom-model"\n'
                      'ROBIN_DEEPSEEK_API_KEY="test-secret"\nBUSINESS_PASSWORD=ignored\n')
    root = ensure_user_config()
    (root / "config.env").write_text("ROBIN_CONTEXT_WINDOW=64000\n")
    assert main(["--import-env", str(source)]) == 0
    assert "test-secret" not in capsys.readouterr().out
    assert "custom-model" in (root / "config.env").read_text()
    assert "64000" in (root / "config.env").read_text()
    assert "test-secret" not in (root / "config.env").read_text()
    assert "test-secret" in (root / "auth.env").read_text()
    assert "BUSINESS" not in (root / "auth.env").read_text()
    assert stat.S_IMODE((root / "auth.env").stat().st_mode) == 0o600


def test_global_config_works_across_workspaces_and_obeys_precedence(tmp_path, monkeypatch):
    source = tmp_path / "source.env"
    source.write_text("ROBIN_PROVIDER=deepseek\nROBIN_DEEPSEEK_MODEL=global-model\n"
                      "ROBIN_DEEPSEEK_API_KEY=global-key\nROBIN_DEEPSEEK_API_BASE=https://example.test/anthropic\n")
    import_user_config(source)
    for name in list(os.environ):
        if name.startswith(("ROBIN_", "DEEPSEEK_")):
            monkeypatch.delenv(name)
    for name in ("project-a", "project-b"):
        project = tmp_path / name
        project.mkdir()
        agent = build_agent(build_arg_parser().parse_args(["--cwd", str(project)]))
        assert agent.model_client.model == "global-model"
        assert agent.model_client.api_key == "global-key"
        assert agent.model_client.base_url == "https://example.test/anthropic"
    monkeypatch.setenv("ROBIN_DEEPSEEK_MODEL", "shell-model")
    load_user_config()
    assert os.environ["ROBIN_DEEPSEEK_MODEL"] == "shell-model"
    (project / ".env").write_text("ROBIN_DEEPSEEK_MODEL=project-model\n")
    args = build_arg_parser().parse_args(["--cwd", str(project)])
    assert build_agent(args).model_client.model == "project-model"
    args.model = "cli-model"
    assert build_agent(args).model_client.model == "cli-model"


def test_invalid_import_does_not_expose_secret_or_overwrite_config(tmp_path):
    root = ensure_user_config()
    before = (root / "auth.env").read_text()
    source = tmp_path / "broken.env"
    source.write_text("private-secret-without-equals\n")
    with pytest.raises(ValueError) as error:
        import_user_config(source)
    assert "private-secret" not in str(error.value)
    assert (root / "auth.env").read_text() == before
