"""Agendamento simples do pipeline, sem dependências externas."""

from __future__ import annotations

import time
from typing import Callable

from .logs import log_evento, obter_logger

logger = obter_logger()


def executar_agendado(funcao: Callable[[], object], intervalo_segundos: int,
                      max_execucoes: int | None = None,
                      dormir: Callable[[float], None] = time.sleep) -> int:
    """Executa ``funcao`` em intervalos fixos. Retorna o nº de execuções.

    ``max_execucoes=None`` mantém o laço até interrupção (Ctrl+C). Falhas de
    uma execução são registradas e não interrompem o agendamento.
    """
    if intervalo_segundos <= 0:
        raise ValueError("intervalo_segundos deve ser positivo")
    execucoes = 0
    while max_execucoes is None or execucoes < max_execucoes:
        try:
            funcao()
        except KeyboardInterrupt:
            log_evento(logger, "agendamento interrompido")
            break
        except Exception as exc:  # noqa: BLE001 - agendador deve sobreviver à falha
            log_evento(logger, "execução agendada falhou", erro=str(exc))
        execucoes += 1
        if max_execucoes is None or execucoes < max_execucoes:
            dormir(intervalo_segundos)
    return execucoes
