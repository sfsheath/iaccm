"""Logging for IACCM. One ``iaccm`` logger namespace, three sinks: console, a rotating file under
the git-ignored ``index/logs/``, and an in-process ring buffer the UI reads to render a per-turn
trace. The curated trace is just the INFO-level messages the agent/UI emit; the buffer is pinned at
INFO so the panel stays readable even when the file sink is at DEBUG.

The module is named ``log`` (not ``logging``) so the stdlib ``import logging`` here is unaffected.
"""

from __future__ import annotations

import logging
from collections import deque
from logging.handlers import RotatingFileHandler

_ROOT = "iaccm"
_CONFIGURED = False


class _TurnBuffer(logging.Handler):
    """A bounded in-memory handler. ``mark()`` snapshots the current position; ``text_since(mark)``
    returns the message-only lines emitted after it — which is how the UI shows *only the latest
    turn*. A monotonic counter survives the bounded deque dropping old lines. Single-user/sequential
    assumption; the file sink is the authoritative record under concurrency."""

    def __init__(self, capacity: int = 4000) -> None:
        super().__init__()
        self._buf: deque[tuple[int, str]] = deque(maxlen=capacity)
        self._total = 0

    def emit(self, record: logging.LogRecord) -> None:
        # handle() already holds the lock around emit().
        self._buf.append((self._total, self.format(record)))
        self._total += 1

    def mark(self) -> int:
        self.acquire()
        try:
            return self._total
        finally:
            self.release()

    def text_since(self, mark: int) -> str:
        self.acquire()
        try:
            return "\n".join(msg for idx, msg in self._buf if idx >= mark)
        finally:
            self.release()


# Module singleton so any module can log into the same UI-facing buffer.
TURN_BUFFER = _TurnBuffer()


def get_logger(name: str = _ROOT) -> logging.Logger:
    """Return a logger in the ``iaccm`` namespace (e.g. ``iaccm.agent``)."""
    return logging.getLogger(name)


def _level(value: str) -> int:
    lvl = getattr(logging, value.upper(), None)
    return lvl if isinstance(lvl, int) else logging.INFO


def setup_logging(level: str | None = None, *, to_file: bool | None = None) -> None:
    """Configure the ``iaccm`` logger once (idempotent). Console follows ``level``; the rotating
    file is the COMPLETE debugging record (always DEBUG — full model prompts land here); the UI
    buffer is pinned at INFO (curated). A repeat call only updates the console level."""
    global _CONFIGURED
    from .config import get_settings

    settings = get_settings()
    lvl = _level(level or settings.log_level)
    use_file = settings.log_to_file if to_file is None else to_file

    logger = logging.getLogger(_ROOT)
    logger.setLevel(logging.DEBUG)  # handlers do the filtering
    logger.propagate = False

    if _CONFIGURED:  # already wired — only the console follows a new level (file stays full DEBUG)
        for h in logger.handlers:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                h.setLevel(lvl)
        return

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")

    console = logging.StreamHandler()
    console.setLevel(lvl)
    console.setFormatter(fmt)
    logger.addHandler(console)

    if use_file:
        log_dir = settings.log_path
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            log_dir / "iaccm.log", maxBytes=4_000_000, backupCount=3, encoding="utf-8"
        )
        fh.setLevel(logging.DEBUG)  # the file is the COMPLETE debugging record (full prompts etc.)
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    TURN_BUFFER.setLevel(logging.INFO)
    TURN_BUFFER.setFormatter(logging.Formatter("%(message)s"))  # message-only → paste-friendly
    logger.addHandler(TURN_BUFFER)

    _CONFIGURED = True
