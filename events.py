"""Only structured, application-selected fields cross the log boundary."""
import json
import logging
import os
import re
import socket
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

trace = ContextVar("trace", default=None)
identifier = re.compile(r"[a-f0-9]{32}")
fields = {"request_id", "correlation_id", "order_id", "notification_id", "task_id",
          "method", "path", "status_code", "duration_ms", "error_type", "revision",
          "attempt", "operation", "dependency"}


def request_id(value):
    return value if isinstance(value, str) and identifier.fullmatch(value) else uuid.uuid4().hex


class JsonFormatter(logging.Formatter):
    def __init__(self, service, instance=None):
        super().__init__()
        self.service = service
        self.instance = instance

    def format(self, record):
        # Never interpolate third-party message arguments, tracebacks or URLs.
        event = getattr(record, "shop_event", "runtime_" + record.levelname.lower())
        data = dict(timestamp=datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                    level=record.levelname, service=self.service,
                    instance_id=self.instance or f"{socket.gethostname()}-{record.process}",
                    event=event, message=event.replace("_", " "))
        if trace.get():
            data.update(request_id=trace.get(), correlation_id=trace.get())
        for key, value in getattr(record, "shop_fields", {}).items():
            if key not in fields or value is None:
                continue
            if key in ("notification_id", "task_id", "correlation_id", "request_id"):
                if not re.fullmatch(r"(?:notification-)?[a-f0-9-]{32,64}", str(value)):
                    continue
            data[key] = value
        return json.dumps(data, separators=(",", ":"))


def configure(service, instance=None):
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service, instance))
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    handler.setLevel(level)
    logging.basicConfig(handlers=[handler], level=logging.WARNING, force=True)
    logging.getLogger("shop").setLevel(level)
    for name in ("gunicorn.error", "gunicorn.access", "celery", "celery.task",
                 "kombu", "amqp", "alembic", "sqlalchemy", "redis", "werkzeug"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(logging.WARNING)


def emit(event, level="INFO", **values):
    logging.getLogger("shop").log(getattr(logging, level), event,
                                   extra={"shop_event": event, "shop_fields": values})
