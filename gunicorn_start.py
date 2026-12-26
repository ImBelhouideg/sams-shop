import os
import sys

from config import load_config, ConfigError


try:
    config = load_config()
except ConfigError as exc:
    print(f"Configuration error: {exc}", file=sys.stderr)
    raise SystemExit(2)

os.execvp(
    "gunicorn",
    [
        "gunicorn",
        "--config", "gunicorn_conf.py",
        "--bind",
        f"0.0.0.0:{config.port}",
        "--workers",
        str(config.web_concurrency),
        "--graceful-timeout",
        "30",
        "--timeout",
        "30",
        "app:app",
    ],
)
