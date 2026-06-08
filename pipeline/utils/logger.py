import logging
import sys
from pathlib import Path


def get_logger(name: str = "pipeline", logfile: str | None = None) -> logging.Logger:
    """
    Return a logger that prints to stdout with timestamps.
    Optionally also writes to a file.
    Each unique (name, logfile) combination gets its own logger instance.
    """
    # Use a unique name so tests with different temp dirs don't share handlers
    unique_name = f"{name}:{logfile}" if logfile else name
    logger = logging.getLogger(unique_name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    logger.addHandler(stream)

    if logfile:
        Path(logfile).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(logfile, encoding="utf-8")
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)

    return logger


def close_logger(logger: logging.Logger) -> None:
    """Close all handlers (important on Windows to release file locks)."""
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)
