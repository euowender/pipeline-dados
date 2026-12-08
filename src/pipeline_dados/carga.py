"""Etapa de carga: modelo dimensional com upsert idempotente."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .banco import Banco


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ids_existentes(banco: Banco, tabela: str, coluna: str) -> set[str]:
    return {str(linha[coluna]) for linha in banco.consultar(f"SELECT {coluna} FROM {tabela}")}


def carregar_clientes(banco: Banco, registros: list[dict[str, Any]]) -> dict[str, int]:
    existentes = _ids_existentes(banco, "dim_clientes", "id_cliente")
    agora = _agora()
    banco.executar_muitos(
        """
        INSERT INTO dim_clientes (id_cliente, nome, email, cidade, estado, data_cadastro, atualizado_em)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id_cliente) DO UPDATE SET
            nome = excluded.nome, email = excluded.email, cidade = excluded.cidade,
            estado = excluded.estado, data_cadastro = excluded.data_cadastro,
            atualizado_em = excluded.atualizado_em
        """,
        [(r["id_cliente"], r["nome"], r["email"], r["cidade"], r["estado"],
          r["data_cadastro"], agora) for r in registros],
    )
    return _contar(registros, existentes, "id_cliente")


def carregar_produtos(banco: Banco, registros: list[dict[str, Any]]) -> dict[str, int]:
    existentes = _ids_existentes(banco, "dim_produtos", "id_produto")
    agora = _agora()
    banco.executar_muitos(
        """
        INSERT INTO dim_produtos (id_produto, nome, categoria, preco_centavos, atualizado_em)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id_produto) DO UPDATE SET
            nome = excluded.nome, categoria = excluded.categoria,
            preco_centavos = excluded.preco_centavos, atualizado_em = excluded.atualizado_em
        """,
        [(r["id_produto"], r["nome"], r["categoria"], r["preco_centavos"], agora) for r in registros],
    )
    return _contar(registros, existentes, "id_produto")


def carregar_vendas(banco: Banco, registros: list[dict[str, Any]]) -> dict[str, int]:
    existentes = _ids_existentes(banco, "fato_vendas", "id_pedido")
    banco.executar_muitos(
        """
        INSERT INTO fato_vendas (id_pedido, id_cliente, id_produto, quantidade,
            valor_centavos, data_pedido, ano_mes, faixa_valor, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id_pedido) DO UPDATE SET
            id_cliente = excluded.id_cliente, id_produto = excluded.id_produto,
            quantidade = excluded.quantidade, valor_centavos = excluded.valor_centavos,
            data_pedido = excluded.data_pedido, ano_mes = excluded.ano_mes,
            faixa_valor = excluded.faixa_valor, status = excluded.status
        """,
        [(r["id_pedido"], r["id_cliente"], r["id_produto"], r["quantidade"],
          r["valor_centavos"], r["data_pedido"], r["ano_mes"], r["faixa_valor"],
          r["status"]) for r in registros],
    )
    return _contar(registros, existentes, "id_pedido")


def carregar_pagamentos(banco: Banco, registros: list[dict[str, Any]]) -> dict[str, int]:
    existentes = _ids_existentes(banco, "fato_pagamentos", "id_pagamento")
    banco.executar_muitos(
        """
        INSERT INTO fato_pagamentos (id_pagamento, id_pedido, valor_centavos,
            data_vencimento, data_pagamento, metodo, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id_pagamento) DO UPDATE SET
            id_pedido = excluded.id_pedido, valor_centavos = excluded.valor_centavos,
            data_vencimento = excluded.data_vencimento,
            data_pagamento = excluded.data_pagamento, metodo = excluded.metodo,
            status = excluded.status
        """,
        [(r["id_pagamento"], r["id_pedido"], r["valor_centavos"], r["data_vencimento"],
          r["data_pagamento"], r["metodo"], r["status"]) for r in registros],
    )
    return _contar(registros, existentes, "id_pagamento")


def _contar(registros: list[dict[str, Any]], existentes: set[str], chave: str) -> dict[str, int]:
    atualizados = sum(1 for r in registros if str(r[chave]) in existentes)
    return {"inseridos": len(registros) - atualizados, "atualizados": atualizados}


CARREGADORES = {
    "clientes": carregar_clientes,
    "produtos": carregar_produtos,
    "pedidos": carregar_vendas,
    "pagamentos": carregar_pagamentos,
}
