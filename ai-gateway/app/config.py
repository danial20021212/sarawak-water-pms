"""Settings from environment variables.

ai-gateway/.env is read once, when this module is imported. A variable that is already set in the
real environment wins over the same name in .env. Settings are read when they are needed, so tests
can change them.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
DEFAULT_SCHEDULE_API_URL = "http://localhost:8000"
DEFAULT_CORS_ORIGINS = "http://localhost:5173"
DEFAULT_MODEL = "claude-opus-5-5"


class ConfigError(ValueError):
    """A setting is missing or can't be used. The message never contains a setting's value."""


def load_env_file(path: Path = ENV_FILE) -> None:
    """KEY=value lines; blank lines and # comments are skipped; one pair of surrounding quotes is
    removed. Existing environment variables are not overwritten."""
    if not path.is_file():
        return
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key:
            # Don't echo the line: it may hold a secret.
            raise ConfigError(f"{path.name}, line {number}: expected KEY=value.")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def database_url() -> str:
    url = os.environ.get("GATEWAY_DATABASE_URL", "").strip()
    if not url:
        raise ConfigError("GATEWAY_DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def schedule_api_url() -> str:
    return (os.environ.get("SCHEDULE_API_URL", "").strip() or DEFAULT_SCHEDULE_API_URL).rstrip("/")


def gateway_model() -> str:
    return os.environ.get("GATEWAY_MODEL", "").strip() or DEFAULT_MODEL


def cors_origins() -> list[str]:
    raw = os.environ.get("GATEWAY_CORS_ORIGINS", "").strip() or DEFAULT_CORS_ORIGINS
    return [o.strip() for o in raw.split(",") if o.strip()]


load_env_file()
