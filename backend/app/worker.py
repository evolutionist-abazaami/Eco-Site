"""Standalone worker: ``python -m app.worker``. Run as many as needed."""
import logging
import signal
import threading

from .services.runner import work_forever

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    work_forever(stop)
