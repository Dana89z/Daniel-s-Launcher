import logging
import logging.handlers
import os
import sys
import threading

LOG_FILE_NAME = "launcher.log"
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 3
LOG_FORMAT = "[%(asctime)s] [%(levelname)s] [%(threadName)s] %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

log = logging.getLogger("daniels_launcher")
log.setLevel(logging.DEBUG)
log.propagate = False

_lock = threading.Lock()
_file_handler = None
_current_path = None

LEVEL_ALIASES = {
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "INFO": logging.INFO,
    "DEBUG": logging.DEBUG,
    "CRITICAL": logging.CRITICAL,
}


def configure(log_dir, debug=False):
    global _file_handler, _current_path
    path = os.path.join(log_dir, LOG_FILE_NAME)
    with _lock:
        if _file_handler is not None and _current_path == path:
            _file_handler.setLevel(logging.DEBUG if debug else logging.INFO)
            return path
        try:
            os.makedirs(log_dir, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                path,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
                errors="replace",
                delay=True,
            )
        except OSError:
            return _current_path
        handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))
        handler.setLevel(logging.DEBUG if debug else logging.INFO)
        if _file_handler is not None:
            log.removeHandler(_file_handler)
            _file_handler.close()
        log.addHandler(handler)
        _file_handler = handler
        _current_path = path
    return path


def current_log_path():
    return _current_path


def event(level, msg):
    log.log(LEVEL_ALIASES.get(str(level).upper(), logging.INFO), "%s", msg)


def swallowed(context, expected=False):
    exc = sys.exc_info()[1]
    if expected:
        log.debug("%s: %r", context, exc)
    else:
        log.warning("%s: %r", context, exc, exc_info=exc is not None)
