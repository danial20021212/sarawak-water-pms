"""The small .env loader: real environment variables win."""
import pytest

from app import config


def test_env_file_is_loaded_and_real_environment_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\n\nGW_TEST_A=from-file\nGW_TEST_B = \"quoted value\"\nexport GW_TEST_C='single'\n"
                   "GW_TEST_D=from-file\nGW_TEST_E=a=b\n", encoding="utf-8")
    for k in ("GW_TEST_A", "GW_TEST_B", "GW_TEST_C", "GW_TEST_E"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GW_TEST_D", "from-environment")
    config.load_env_file(env)
    import os
    assert os.environ["GW_TEST_A"] == "from-file"
    assert os.environ["GW_TEST_B"] == "quoted value"
    assert os.environ["GW_TEST_C"] == "single"
    assert os.environ["GW_TEST_D"] == "from-environment"
    assert os.environ["GW_TEST_E"] == "a=b"
    for k in ("GW_TEST_A", "GW_TEST_B", "GW_TEST_C", "GW_TEST_E"):
        monkeypatch.delenv(k)


def test_bad_line_names_the_line_but_not_its_content(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OK=1\nsecret-without-equals\n", encoding="utf-8")
    with pytest.raises(config.ConfigError) as exc:
        config.load_env_file(env)
    assert str(exc.value) == ".env, line 2: expected KEY=value."


def test_missing_database_url_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("GATEWAY_DATABASE_URL", "")
    with pytest.raises(config.ConfigError, match="GATEWAY_DATABASE_URL is not set"):
        config.database_url()


def test_defaults(monkeypatch):
    monkeypatch.delenv("SCHEDULE_API_URL", raising=False)
    monkeypatch.delenv("GATEWAY_CORS_ORIGINS", raising=False)
    assert config.schedule_api_url() == "http://localhost:8000"
    assert config.cors_origins() == ["http://localhost:5173"]
