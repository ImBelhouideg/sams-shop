from events import configure, emit


def on_starting(server):
    configure("gunicorn")
    emit("process_started")


def on_exit(server):
    emit("process_stopped")


def worker_exit(server, worker):
    emit("worker_stopped")
