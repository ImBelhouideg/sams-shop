import os
from dataclasses import dataclass
from urllib.parse import urlparse


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class AppConfig:
    app_env: str
    secret_key: str
    port: int
    database_url: str
    redis_url: str
    cache_ttl: int
    session_ttl: int
    cart_ttl: int
    web_concurrency: int
    celery_broker_url: str
    celery_worker_concurrency: int
    celery_task_max_retries: int
    celery_task_retry_delay: int
    celery_visibility_timeout: int
    email_simulation_delay: int
    email_host: str
    email_username: str
    email_password: str
    log_level: str


def parse_database_url(database_url):
    if not isinstance(database_url, str):
        raise ConfigError("DATABASE_URL is required and must be a PostgreSQL URL")
    parsed = urlparse(database_url)
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise ConfigError("DATABASE_URL must use the postgresql:// URL format")
    if not parsed.hostname or not parsed.username or not parsed.path or parsed.path == "/":
        raise ConfigError("DATABASE_URL must include host, user and database name")
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/"),
    }


def parse_redis_url(redis_url):
    if not isinstance(redis_url, str):
        raise ConfigError("REDIS_URL is required")
    parsed = urlparse(redis_url)
    if parsed.scheme not in {"redis", "rediss"}:
        raise ConfigError("REDIS_URL must use redis:// or rediss://")
    if not parsed.hostname:
        raise ConfigError("REDIS_URL must include a Redis host")
    return parsed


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

    try:
        port = int(source.get("PORT", ""))
    except (TypeError, ValueError):
        raise ConfigError("PORT must be an integer between 1 and 65535")
    if not 1 <= port <= 65535:
        raise ConfigError("PORT must be an integer between 1 and 65535")

    database_url = source.get("DATABASE_URL", "")
    if not database_url:
        raise ConfigError("Missing required environment variable: DATABASE_URL")
    parse_database_url(database_url)

    redis_url = source.get("REDIS_URL", "")
    if not redis_url:
        raise ConfigError("Missing required environment variable: REDIS_URL")
    parse_redis_url(redis_url)

    try:
        cache_ttl = int(source.get("CACHE_TTL", "60"))
    except (TypeError, ValueError):
        raise ConfigError("CACHE_TTL must be a positive integer")
    if cache_ttl <= 0:
        raise ConfigError("CACHE_TTL must be a positive integer")

    try:
        session_ttl = int(source.get("SESSION_TTL", "86400"))
        cart_ttl = int(source.get("CART_TTL", "604800"))
        web_concurrency = int(source.get("WEB_CONCURRENCY", "2"))
    except (TypeError, ValueError):
        raise ConfigError("SESSION_TTL, CART_TTL, WEB_CONCURRENCY must be positive integers")
    if session_ttl <= 0 or cart_ttl <= 0:
        raise ConfigError("SESSION_TTL and CART_TTL must be positive integers")
    if not 1 <= web_concurrency <= 64:
        raise ConfigError("WEB_CONCURRENCY must be an integer between 1 and 64")

    celery_broker_url = source.get("CELERY_BROKER_URL", "")
    if not celery_broker_url:
        raise ConfigError("Missing required environment variable: CELERY_BROKER_URL")
    parsed_broker = urlparse(celery_broker_url)
    if parsed_broker.scheme not in {"redis", "rediss"}:
        raise ConfigError("CELERY_BROKER_URL must use redis:// or rediss://")

    try:
        celery_worker_concurrency = int(source.get("CELERY_WORKER_CONCURRENCY", "2"))
        celery_task_max_retries = int(source.get("CELERY_TASK_MAX_RETRIES", "3"))
        celery_task_retry_delay = int(source.get("CELERY_TASK_RETRY_DELAY", "5"))
        celery_visibility_timeout = int(source.get("CELERY_VISIBILITY_TIMEOUT", "300"))
        email_simulation_delay = int(source.get("EMAIL_SIMULATION_DELAY", "5"))
    except (TypeError, ValueError):
        raise ConfigError("Celery numeric configuration values must be integers")
    if celery_worker_concurrency < 1 or celery_task_max_retries < 0:
        raise ConfigError("Invalid Celery worker or retry configuration")
    if celery_task_retry_delay < 1 or celery_visibility_timeout < 30 or email_simulation_delay < 0:
        raise ConfigError("Invalid Celery delay or visibility timeout configuration")

    log_level = source.get("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError("LOG_LEVEL must be one of: DEBUG, INFO, WARNING, ERROR, CRITICAL")

    return AppConfig(
        app_env=app_env,
        secret_key=secret_key,
        port=port,
        database_url=database_url,
        redis_url=redis_url,
        cache_ttl=cache_ttl,
        session_ttl=session_ttl,
        cart_ttl=cart_ttl,
        web_concurrency=web_concurrency,
        celery_broker_url=celery_broker_url,
        celery_worker_concurrency=celery_worker_concurrency,
        celery_task_max_retries=celery_task_max_retries,
        celery_task_retry_delay=celery_task_retry_delay,
        celery_visibility_timeout=celery_visibility_timeout,
        email_simulation_delay=email_simulation_delay,
        email_host=source.get("EMAIL_HOST", ""),
        email_username=source.get("EMAIL_USERNAME", ""),
        email_password=source.get("EMAIL_PASSWORD", ""),
        log_level=log_level,
    )
