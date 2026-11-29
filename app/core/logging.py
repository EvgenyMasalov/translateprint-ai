"""Единая настройка логирования.

До этого модуля приложение писало через ``print()`` и дописывало
``ai_debug.log`` в корень проекта: без ротации, с телами промптов и
переводами пользователей. Теперь всё идёт в один логгер ``lyricai`` с двумя
обработчиками (консоль + ротируемый файл в ``logs/``), а содержимое песен в
логи не попадает — только метрики.
"""
from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

LOGGER_NAME = "lyricai"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "app.log"

MAX_BYTES = 1_000_000      # ~1 МБ на файл
BACKUP_COUNT = 3           # app.log + три архива, дальше старые удаляются
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"

_configured = False


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Настраивает логгер один раз; повторные вызовы не дублируют обработчики."""
    global _configured
    logger = logging.getLogger(LOGGER_NAME)
    if _configured:
        return logger

    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(FORMAT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    # Файл может быть недоступен (read-only ФС) — тогда остаёмся с консолью,
    # чтобы приложение не падало из-за логирования.
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError as exc:  # pragma: no cover - зависит от ФС
        logger.warning("file_logging_disabled error=%s", exc)

    _configured = True
    return logger


log = configure_logging()
