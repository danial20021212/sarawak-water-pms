"""Settings. Each can be overridden with an environment variable."""
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Where uploads and parsed JSON are kept (one folder per import).
STORAGE_DIR = Path(os.environ.get("SCHEDULE_STORAGE_DIR", BASE_DIR / "storage"))

# Upload size limit in megabytes.
MAX_UPLOAD_MB = float(os.environ.get("SCHEDULE_MAX_UPLOAD_MB", "50"))

# Extensions accepted by POST /api/import. MPXJ detects the real format from the content.
ALLOWED_EXTENSIONS = {".xer", ".xml", ".mpp"}

# Origins allowed by CORS (the future React app). Comma-separated in the env var.
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("SCHEDULE_CORS_ORIGINS", "http://localhost:5173").split(",")
    if o.strip()
]


def max_upload_bytes() -> int:
    return int(MAX_UPLOAD_MB * 1024 * 1024)


# Dashboard schedule status: finish slip in calendar days. Placeholders until the client confirms
# them; this is the only place the defaults are set.
DEFAULT_DELAYED_AFTER_DAYS = 0
DEFAULT_CRITICAL_AFTER_DAYS = 30
_INTEGER = re.compile(r"^[0-9]+$")


class ConfigError(ValueError):
    """A setting has a value the service can't use."""


def _days_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    if not _INTEGER.match(raw.strip()):
        raise ConfigError(f"{name}={raw!r} is not valid: it must be a whole number of days, 0 or more.")
    return int(raw.strip())


def status_thresholds() -> tuple[int, int]:
    """(delayed_after_days, critical_after_days) from SCHEDULE_DELAYED_AFTER_DAYS and
    SCHEDULE_CRITICAL_AFTER_DAYS. Raises ConfigError if either is invalid."""
    delayed = _days_env("SCHEDULE_DELAYED_AFTER_DAYS", DEFAULT_DELAYED_AFTER_DAYS)
    critical = _days_env("SCHEDULE_CRITICAL_AFTER_DAYS", DEFAULT_CRITICAL_AFTER_DAYS)
    if critical < delayed:
        raise ConfigError(f"SCHEDULE_CRITICAL_AFTER_DAYS ({critical}) must be greater than or equal to "
                          f"SCHEDULE_DELAYED_AFTER_DAYS ({delayed}).")
    return delayed, critical
