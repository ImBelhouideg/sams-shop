import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class AppConfig:
    app_env: str
    secret_key: str
    port: int
    database_url: str
    database_path: str
    email_host: str
    email_username: str
    email_password: str
    log_level: str


def parse_database_url(database_url):
    if not isinstance(database_url, str) or not database_url.startswith("sqlite:"):
        raise ConfigError("DATABASE_URL must use the sqlite:// URL format")

    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ConfigError("DATABASE_URL must use the sqlite:/// URL format")

    path = database_url[len(prefix):]
    if not path:
        raise ConfigError("DATABASE_URL must include a SQLite database path")

    if path == "/" or path.startswith("/"):
        return path
    if path.startswith("./"):
        return os.path.abspath(path)
    return os.path.abspath(path)


def load_config(environ=None):
    source = os.environ if environ is None else environ

    app_env = source.get("APP_ENV", "").strip().lower()
    if app_env not in {"dev", "test", "prod"}:
        raise ConfigError("APP_ENV must be one of: dev, test, prod")

    secret_key = source.get("SECRET_KEY", "")
    if not secret_key:
        raise ConfigError("Missing required environment variable: SECRET_KEY")
    if app_env == "prod" and len(secret_key) < 32:
        raise ConfigError("SECRET_KEY must contain at least 32 characters in prod")

    raw_port = source.get("PORT", "")
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        raise ConfigError("PORT must be an integer between 1 and 65535")
    if not 1 <= port <= 65535:
        raise ConfigError("PORT must be an integer between 1 and 65535")

    database_url = source.get("DATABASE_URL", "")
    if not database_url:
        raise ConfigError("Missing required environment variable: DATABASE_URL")
    database_path = parse_database_url(database_url)

    log_level = source.get("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError("LOG_LEVEL must be one of: DEBUG, INFO, WARNING, ERROR, CRITICAL")

    return AppConfig(
        app_env=app_env,
        secret_key=secret_key,
        port=port,
        database_url=database_url,
        database_path=database_path,
        email_host=source.get("EMAIL_HOST", ""),
        email_username=source.get("EMAIL_USERNAME", ""),
        email_password=source.get("EMAIL_PASSWORD", ""),
        log_level=log_level,
    )
