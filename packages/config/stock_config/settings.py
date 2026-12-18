"""Typed, environment-driven settings.

Rules
-----
*   Every value comes from the environment or an explicit default.
*   Nothing contains a machine-specific absolute path. The default database
    lives inside the repository under data/ so a fresh clone works immediately
    on any machine.
*   The .env file is actually loaded. The previous implementation documented a
    .env file that nothing ever read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _repo_root() -> Path:
    """Locate the repository root without depending on the current directory."""
    override = os.getenv("STOCK_ASSISTANT_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "apps").is_dir() and (parent / "services").is_dir():
            return parent
    return Path.cwd().resolve()


def sqlite_url_for(path: Path) -> str:
    """Build a SQLAlchemy SQLite URL for a path on any platform."""
    resolved = path.resolve().as_posix()
    if resolved.startswith("/"):
        # POSIX absolute path needs four slashes: sqlite:////abs/path.db
        return f"sqlite:///{resolved}"
    return f"sqlite:///{resolved}"


def _load_dotenv(path: Path) -> None:
    """Load KEY=VALUE pairs from a file without overriding real env vars."""
    if not path.is_file():
        return
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of the process configuration."""

    app_name: str = "stock-assistant-api"
    app_env: str = "dev"
    app_version: str = "0.2.0"
    build_commit_sha: str = "unknown"
    log_level: str = "INFO"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    web_port: int = 3000
    api_base_url: str = "http://api:8000"

    database_url: str = ""
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "stock_assistant"
    postgres_user: str = "stock_user"
    postgres_password: str = "stock_password"
    redis_host: str = "redis"
    redis_port: int = 6379

    market_data_provider: str = "akshare"
    broker_provider: str = "mock"
    llm_provider: str = "mock"
    llm_openai_base_url: str = "https://api.openai.com/v1"
    llm_openai_model: str = "gpt-4o-mini"
    llm_openai_api_key: str = ""

    market_data_universe_limit: int = 50
    market_data_realtime_limit: int = 500
    market_data_request_interval: float = 0.35
    market_data_watchlist: str = ""
    market_data_history_days: int = 120

    market_timezone: str = "Asia/Shanghai"
    trading_session_enabled: bool = False
    require_manual_ack: bool = True
    api_token: str = ""

    repo_root: Path = field(default_factory=_repo_root)

    @property
    def data_dir(self) -> Path:
        return self.repo_root / "data"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite:")

    @property
    def effective_market_data_provider(self) -> str:
        return self.market_data_provider.strip().lower()

    @property
    def watchlist_symbols(self) -> list[str]:
        """Explicit research universe configured by the operator."""
        raw = self.market_data_watchlist.strip()
        if not raw:
            return []
        symbols: list[str] = []
        for item in raw.replace(";", ",").split(","):
            code = item.strip().zfill(6)
            if code.isdigit() and len(code) == 6 and code not in symbols:
                symbols.append(code)
        return symbols


def _build() -> Settings:
    root = _repo_root()
    _load_dotenv(root / ".env")

    default_db = sqlite_url_for(root / "data" / "stock_assistant.db")
    database_url = os.getenv("DATABASE_URL", "").strip() or default_db

    values: dict[str, object] = {
        "app_name": os.getenv("APP_NAME", "stock-assistant-api"),
        "app_env": os.getenv("APP_ENV", "dev"),
        "app_version": os.getenv("APP_VERSION", "0.2.0"),
        "build_commit_sha": os.getenv("GIT_COMMIT_SHA", "").strip() or os.getenv("GITHUB_SHA", "").strip() or "unknown",
        "log_level": os.getenv("LOG_LEVEL", "INFO").upper(),
        "api_host": os.getenv("API_HOST", "0.0.0.0"),
        "api_port": _env_int("API_PORT", 8000),
        "web_port": _env_int("WEB_PORT", 3000),
        "api_base_url": os.getenv("API_BASE_URL", "http://api:8000"),
        "database_url": database_url,
        "postgres_host": os.getenv("POSTGRES_HOST", "postgres"),
        "postgres_port": _env_int("POSTGRES_PORT", 5432),
        "postgres_db": os.getenv("POSTGRES_DB", "stock_assistant"),
        "postgres_user": os.getenv("POSTGRES_USER", "stock_user"),
        "postgres_password": os.getenv("POSTGRES_PASSWORD", "stock_password"),
        "redis_host": os.getenv("REDIS_HOST", "redis"),
        "redis_port": _env_int("REDIS_PORT", 6379),
        "market_data_provider": os.getenv("MARKET_DATA_PROVIDER", "akshare"),
        "broker_provider": os.getenv("BROKER_PROVIDER", "mock"),
        "llm_provider": os.getenv("LLM_PROVIDER", "mock"),
        "llm_openai_base_url": os.getenv("LLM_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        "llm_openai_model": os.getenv("LLM_OPENAI_MODEL", "gpt-4o-mini"),
        "llm_openai_api_key": os.getenv("LLM_OPENAI_API_KEY", ""),
        "market_data_universe_limit": _env_int("MARKET_DATA_UNIVERSE_LIMIT", 50),
        "market_data_realtime_limit": _env_int("MARKET_DATA_REALTIME_LIMIT", 500),
        "market_data_request_interval": _env_float("MARKET_DATA_REQUEST_INTERVAL", 0.35),
        "market_data_watchlist": os.getenv("MARKET_DATA_WATCHLIST", ""),
        "market_data_history_days": _env_int("MARKET_DATA_HISTORY_DAYS", 120),
        "market_timezone": os.getenv("MARKET_TIMEZONE", "Asia/Shanghai"),
        "trading_session_enabled": _env_bool("TRADING_SESSION_ENABLED", False),
        "require_manual_ack": _env_bool("REQUIRE_MANUAL_ACK", True),
        "api_token": os.getenv("API_TOKEN", "").strip(),
        "repo_root": root,
    }
    known = {item.name for item in fields(Settings)}
    return Settings(**{key: value for key, value in values.items() if key in known})


settings = _build()


def get_settings() -> Settings:
    """Return the process-wide settings snapshot."""
    return settings


def reload_settings() -> Settings:
    """Rebuild settings from the current environment (used by tests)."""
    global settings
    settings = _build()
    return settings
