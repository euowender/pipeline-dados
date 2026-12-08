"""Logs estruturados em JSON (uma linha por evento)."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone


class FormatadorJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        evento = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": record.getMessage(),
        }
        extras = getattr(record, "extras", None)
        if isinstance(extras, dict):
            evento.update(extras)
        if record.exc_info:
            evento["excecao"] = self.formatException(record.exc_info)
        return json.dumps(evento, ensure_ascii=False)


def obter_logger(nome: str = "pipeline_dados") -> logging.Logger:
    logger = logging.getLogger(nome)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(FormatadorJson())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_evento(logger: logging.Logger, mensagem: str, **extras: object) -> None:
    logger.info(mensagem, extra={"extras": extras})
