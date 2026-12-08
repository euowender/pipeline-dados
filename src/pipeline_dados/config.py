"""Configuração por variáveis de ambiente, com padrões seguros."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    banco: str = "dados/pipeline.db"
    entrada: str = "dados/exemplo"
    porta: int = 8000
    intervalo_segundos: int = 3600

    @classmethod
    def do_ambiente(cls) -> "Config":
        return cls(
            banco=os.environ.get("DATABASE_URL") or os.environ.get("PIPELINE_BANCO", cls.banco),
            entrada=os.environ.get("PIPELINE_ENTRADA", cls.entrada),
            porta=int(os.environ.get("PIPELINE_PORTA", cls.porta)),
            intervalo_segundos=int(
                os.environ.get("PIPELINE_INTERVALO_SEGUNDOS", cls.intervalo_segundos)
            ),
        )

    @property
    def caminho_banco(self) -> Path:
        return Path(self.banco)
