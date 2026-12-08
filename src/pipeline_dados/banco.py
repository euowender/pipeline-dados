"""Camada de banco de dados.

Implementação principal em SQLite (arquivo local, zero dependências). A
camada aceita `DATABASE_URL` no formato ``sqlite:///caminho.db`` ou um
caminho simples. URLs ``postgres://`` são reconhecidas: se um driver
(psycopg ou psycopg2) estiver instalado, ele é usado com o mesmo SQL
(``INSERT ... ON CONFLICT`` é suportado nos dois bancos); sem driver, um
erro claro é levantado em vez de falhar silenciosamente.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterable, Sequence

ESQUEMA = """
CREATE TABLE IF NOT EXISTS dim_clientes (
    id_cliente TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    email TEXT NOT NULL,
    cidade TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL DEFAULT '',
    data_cadastro TEXT,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_produtos (
    id_produto TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    categoria TEXT NOT NULL DEFAULT '',
    preco_centavos INTEGER NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fato_vendas (
    id_pedido TEXT PRIMARY KEY,
    id_cliente TEXT NOT NULL REFERENCES dim_clientes(id_cliente),
    id_produto TEXT NOT NULL REFERENCES dim_produtos(id_produto),
    quantidade INTEGER NOT NULL,
    valor_centavos INTEGER NOT NULL,
    data_pedido TEXT NOT NULL,
    ano_mes TEXT NOT NULL,
    faixa_valor TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fato_pagamentos (
    id_pagamento TEXT PRIMARY KEY,
    id_pedido TEXT NOT NULL REFERENCES fato_vendas(id_pedido),
    valor_centavos INTEGER NOT NULL,
    data_vencimento TEXT NOT NULL,
    data_pagamento TEXT,
    metodo TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execucoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio TEXT NOT NULL,
    fim TEXT,
    status TEXT NOT NULL,
    linhas_lidas INTEGER NOT NULL DEFAULT 0,
    linhas_aceitas INTEGER NOT NULL DEFAULT 0,
    linhas_quarentena INTEGER NOT NULL DEFAULT 0,
    linhas_duplicadas INTEGER NOT NULL DEFAULT 0,
    detalhe TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS quarentena (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execucao_id INTEGER NOT NULL REFERENCES execucoes(id),
    fonte TEXT NOT NULL,
    registro_original TEXT NOT NULL,
    motivo TEXT NOT NULL,
    detalhe TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fato_vendas_ano_mes ON fato_vendas(ano_mes);
CREATE INDEX IF NOT EXISTS idx_fato_vendas_produto ON fato_vendas(id_produto);
CREATE INDEX IF NOT EXISTS idx_fato_pagamentos_pedido ON fato_pagamentos(id_pedido);
CREATE INDEX IF NOT EXISTS idx_quarentena_execucao ON quarentena(execucao_id);
"""


class Banco:
    """Conexão fina sobre DB-API, com SQL portável entre SQLite e PostgreSQL."""

    def __init__(self, destino: str = "dados/pipeline.db") -> None:
        self.destino = destino
        self._postgres = destino.startswith(("postgres://", "postgresql://"))
        if self._postgres:
            self._conn = self._conectar_postgres(destino)
        else:
            caminho = destino.removeprefix("sqlite:///")
            if caminho != ":memory:":
                Path(caminho).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(caminho, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
        self.criar_esquema()

    @staticmethod
    def _conectar_postgres(url: str):  # pragma: no cover - exige driver/servidor
        try:
            import psycopg  # type: ignore

            return psycopg.connect(url)
        except ImportError:
            pass
        try:
            import psycopg2  # type: ignore
            import psycopg2.extras  # type: ignore

            return psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor)
        except ImportError as exc:
            raise RuntimeError(
                "DATABASE_URL PostgreSQL exige o driver psycopg ou psycopg2 instalado "
                "(pip install 'pipeline-dados[postgres]')"
            ) from exc

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self._postgres else sql

    def criar_esquema(self) -> None:
        esquema = ESQUEMA
        if self._postgres:  # pragma: no cover
            esquema = esquema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        cursor = self._conn.cursor()
        for comando in esquema.split(";"):
            comando = comando.strip()
            if comando:
                cursor.execute(comando)
        self._conn.commit()

    def executar(self, sql: str, params: Sequence[Any] = ()) -> None:
        self._conn.cursor().execute(self._sql(sql), tuple(params))

    def executar_muitos(self, sql: str, linhas: Iterable[Sequence[Any]]) -> None:
        self._conn.cursor().executemany(self._sql(sql), [tuple(l) for l in linhas])

    def consultar(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        cursor = self._conn.cursor()
        cursor.execute(self._sql(sql), tuple(params))
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha)) for linha in cursor.fetchall()]

    def consultar_um(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        linhas = self.consultar(sql, params)
        return linhas[0] if linhas else None

    def commit(self) -> None:
        self._conn.commit()

    def fechar(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Banco":
        return self

    def __exit__(self, *args: object) -> None:
        self.fechar()
