"""Indicadores analíticos sobre o modelo dimensional.

Receita considera apenas pedidos com status ``concluido``. Inadimplência
considera pagamentos não pagos (pendente ou vencido) com vencimento anterior
à data de referência.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from .banco import Banco
from .transformacao import formatar_reais


def _com_reais(centavos: int) -> dict[str, Any]:
    return {"centavos": centavos, "formatado": formatar_reais(centavos)}


def resumo(banco: Banco, referencia: date | None = None) -> dict[str, Any]:
    referencia = referencia or date.today()
    receita = banco.consultar_um(
        "SELECT COALESCE(SUM(valor_centavos), 0) AS total, COUNT(*) AS pedidos "
        "FROM fato_vendas WHERE status = 'concluido'") or {}
    total = int(receita.get("total") or 0)
    pedidos = int(receita.get("pedidos") or 0)
    clientes = banco.consultar_um("SELECT COUNT(*) AS n FROM dim_clientes") or {}
    produtos = banco.consultar_um("SELECT COUNT(*) AS n FROM dim_produtos") or {}
    vencidos = banco.consultar_um(
        "SELECT COALESCE(SUM(valor_centavos), 0) AS total, COUNT(*) AS n "
        "FROM fato_pagamentos WHERE status IN ('pendente', 'vencido') "
        "AND data_pagamento IS NULL AND data_vencimento < ?",
        (referencia.isoformat(),)) or {}
    return {
        "receita_total": _com_reais(total),
        "pedidos_concluidos": pedidos,
        "ticket_medio": _com_reais(total // pedidos if pedidos else 0),
        "clientes": int(clientes.get("n") or 0),
        "produtos": int(produtos.get("n") or 0),
        "total_vencido": _com_reais(int(vencidos.get("total") or 0)),
        "pagamentos_vencidos": int(vencidos.get("n") or 0),
        "referencia": referencia.isoformat(),
    }


def receita_por_mes(banco: Banco) -> list[dict[str, Any]]:
    linhas = banco.consultar(
        """
        SELECT ano_mes, SUM(valor_centavos) AS receita, COUNT(*) AS pedidos,
               SUM(quantidade) AS itens
        FROM fato_vendas WHERE status = 'concluido'
        GROUP BY ano_mes ORDER BY ano_mes
        """)
    return [{
        "ano_mes": linha["ano_mes"],
        "receita": _com_reais(int(linha["receita"])),
        "pedidos": int(linha["pedidos"]),
        "itens": int(linha["itens"]),
        "ticket_medio": _com_reais(int(linha["receita"]) // int(linha["pedidos"])),
    } for linha in linhas]


def _receita_agrupada(banco: Banco, dimensao: str) -> list[dict[str, Any]]:
    """Receita de pedidos concluídos agrupada por categoria ou estado.

    A participação percentual é calculada sobre a receita total concluída,
    com duas casas decimais. Categoria ou estado vazio recebe um rótulo
    explícito, em vez de sumir do relatório.
    """
    if dimensao == "categoria":
        rotulo = "CASE WHEN p.categoria = '' THEN 'sem categoria' ELSE p.categoria END"
        juncao = "JOIN dim_produtos p ON p.id_produto = v.id_produto"
    elif dimensao == "estado":
        rotulo = "CASE WHEN c.estado = '' THEN 'sem estado' ELSE c.estado END"
        juncao = "JOIN dim_clientes c ON c.id_cliente = v.id_cliente"
    else:
        raise ValueError(f"dimensão desconhecida: {dimensao}")
    linhas = banco.consultar(
        f"""
        SELECT {rotulo} AS grupo, SUM(v.valor_centavos) AS receita,
               COUNT(*) AS pedidos, SUM(v.quantidade) AS itens
        FROM fato_vendas v {juncao}
        WHERE v.status = 'concluido'
        GROUP BY grupo ORDER BY receita DESC, grupo
        """)
    total = sum(int(linha["receita"]) for linha in linhas)
    return [{
        dimensao: linha["grupo"],
        "receita": _com_reais(int(linha["receita"])),
        "pedidos": int(linha["pedidos"]),
        "itens": int(linha["itens"]),
        "ticket_medio": _com_reais(int(linha["receita"]) // int(linha["pedidos"])),
        "participacao_percentual": (
            round(int(linha["receita"]) * 100 / total, 2) if total else 0.0),
    } for linha in linhas]


def receita_por_categoria(banco: Banco) -> list[dict[str, Any]]:
    return _receita_agrupada(banco, "categoria")


def receita_por_estado(banco: Banco) -> list[dict[str, Any]]:
    return _receita_agrupada(banco, "estado")


def ticket_medio(banco: Banco) -> dict[str, Any]:
    dados = resumo(banco)
    return {
        "ticket_medio": dados["ticket_medio"],
        "receita_total": dados["receita_total"],
        "pedidos_concluidos": dados["pedidos_concluidos"],
    }


def top_produtos(banco: Banco, limite: int = 5) -> list[dict[str, Any]]:
    linhas = banco.consultar(
        """
        SELECT p.id_produto, p.nome, p.categoria,
               SUM(v.valor_centavos) AS receita, SUM(v.quantidade) AS itens,
               COUNT(*) AS pedidos
        FROM fato_vendas v JOIN dim_produtos p ON p.id_produto = v.id_produto
        WHERE v.status = 'concluido'
        GROUP BY p.id_produto, p.nome, p.categoria
        ORDER BY receita DESC, itens DESC
        LIMIT ?
        """, (limite,))
    return [{
        "id_produto": linha["id_produto"], "nome": linha["nome"],
        "categoria": linha["categoria"],
        "receita": _com_reais(int(linha["receita"])),
        "itens_vendidos": int(linha["itens"]), "pedidos": int(linha["pedidos"]),
    } for linha in linhas]


def clientes_inadimplentes(banco: Banco, referencia: date | None = None,
                           limite: int = 20) -> list[dict[str, Any]]:
    referencia = referencia or date.today()
    linhas = banco.consultar(
        """
        SELECT c.id_cliente, c.nome, c.email,
               SUM(p.valor_centavos) AS total_vencido, COUNT(*) AS pagamentos,
               MIN(p.data_vencimento) AS vencimento_mais_antigo
        FROM fato_pagamentos p
        JOIN fato_vendas v ON v.id_pedido = p.id_pedido
        JOIN dim_clientes c ON c.id_cliente = v.id_cliente
        WHERE p.status IN ('pendente', 'vencido') AND p.data_pagamento IS NULL
          AND p.data_vencimento < ?
        GROUP BY c.id_cliente, c.nome, c.email
        ORDER BY total_vencido DESC
        LIMIT ?
        """, (referencia.isoformat(), limite))
    resultado = []
    for linha in linhas:
        mais_antigo = date.fromisoformat(linha["vencimento_mais_antigo"])
        resultado.append({
            "id_cliente": linha["id_cliente"], "nome": linha["nome"],
            "email": linha["email"],
            "total_vencido": _com_reais(int(linha["total_vencido"])),
            "pagamentos_vencidos": int(linha["pagamentos"]),
            "vencimento_mais_antigo": linha["vencimento_mais_antigo"],
            "dias_atraso_maximo": (referencia - mais_antigo).days,
        })
    return resultado


def _execucao_publica(linha: dict[str, Any]) -> dict[str, Any]:
    try:
        detalhe = json.loads(linha.get("detalhe") or "{}")
    except json.JSONDecodeError:
        detalhe = {}
    return {
        "id": int(linha["id"]), "inicio": linha["inicio"], "fim": linha["fim"],
        "status": linha["status"],
        "linhas_lidas": int(linha["linhas_lidas"]),
        "linhas_aceitas": int(linha["linhas_aceitas"]),
        "linhas_quarentena": int(linha["linhas_quarentena"]),
        "linhas_duplicadas": int(linha["linhas_duplicadas"]),
        "detalhe": detalhe,
    }


def historico_execucoes(banco: Banco, limite: int = 10) -> list[dict[str, Any]]:
    linhas = banco.consultar(
        "SELECT * FROM execucoes ORDER BY id DESC LIMIT ?", (limite,))
    return [_execucao_publica(linha) for linha in linhas]


def qualidade_ultima_execucao(banco: Banco) -> dict[str, Any] | None:
    linha = banco.consultar_um("SELECT * FROM execucoes ORDER BY id DESC LIMIT 1")
    if linha is None:
        return None
    execucao = _execucao_publica(linha)
    motivos = banco.consultar(
        "SELECT motivo, COUNT(*) AS n FROM quarentena WHERE execucao_id = ? "
        "GROUP BY motivo ORDER BY n DESC", (execucao["id"],))
    exemplos = banco.consultar(
        "SELECT fonte, motivo, detalhe, registro_original FROM quarentena "
        "WHERE execucao_id = ? ORDER BY id LIMIT 5", (execucao["id"],))
    lidas = execucao["linhas_lidas"]
    execucao["taxa_aceitacao"] = round(execucao["linhas_aceitas"] / lidas, 4) if lidas else 0.0
    execucao["motivos_quarentena"] = {m["motivo"]: int(m["n"]) for m in motivos}
    execucao["exemplos_quarentena"] = [{
        "fonte": e["fonte"], "motivo": e["motivo"], "detalhe": e["detalhe"],
        "registro": json.loads(e["registro_original"]),
    } for e in exemplos]
    return execucao
