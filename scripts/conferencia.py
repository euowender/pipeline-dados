"""Conferência independente dos indicadores.

Recalcula os indicadores direto das tabelas fato/dimensão com SQL e Python
puros (sem reutilizar o módulo de indicadores) e compara com a API HTTP.
Uso: python scripts/conferencia.py [base_url] [banco]
"""

from __future__ import annotations

import json
import sqlite3
import sys
import urllib.request
from datetime import date


def _get(base: str, caminho: str):
    with urllib.request.urlopen(base + caminho, timeout=15) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    caminho_banco = sys.argv[2] if len(sys.argv) > 2 else "dados/pipeline.db"
    referencia = date(2026, 1, 15)

    conn = sqlite3.connect(caminho_banco)
    conn.row_factory = sqlite3.Row

    receita_sql = conn.execute(
        "SELECT COALESCE(SUM(valor_centavos),0) s, COUNT(*) n FROM fato_vendas "
        "WHERE status='concluido'").fetchone()
    meses_sql = {
        linha["ano_mes"]: (linha["s"], linha["n"])
        for linha in conn.execute(
            "SELECT ano_mes, SUM(valor_centavos) s, COUNT(*) n FROM fato_vendas "
            "WHERE status='concluido' GROUP BY ano_mes")
    }
    vencido_sql = conn.execute(
        "SELECT COALESCE(SUM(valor_centavos),0) s, COUNT(*) n FROM fato_pagamentos "
        "WHERE status IN ('pendente','vencido') AND data_pagamento IS NULL "
        "AND data_vencimento < ?", (referencia.isoformat(),)).fetchone()
    top_sql = conn.execute(
        "SELECT p.nome, SUM(v.valor_centavos) s FROM fato_vendas v "
        "JOIN dim_produtos p ON p.id_produto=v.id_produto WHERE v.status='concluido' "
        "GROUP BY p.nome ORDER BY s DESC LIMIT 1").fetchone()

    resumo = _get(base, f"/api/resumo?referencia={referencia.isoformat()}")
    receita_api = _get(base, "/api/receita-mensal")
    top_api = _get(base, "/api/top-produtos?limite=1")

    verificacoes = [
        ("receita total", receita_sql["s"], resumo["receita_total"]["centavos"]),
        ("pedidos concluídos", receita_sql["n"], resumo["pedidos_concluidos"]),
        ("total vencido", vencido_sql["s"], resumo["total_vencido"]["centavos"]),
        ("pagamentos vencidos", vencido_sql["n"], resumo["pagamentos_vencidos"]),
        ("top produto (nome)", top_sql["nome"], top_api[0]["nome"] if top_api else None),
        ("top produto (receita)", top_sql["s"], top_api[0]["receita"]["centavos"] if top_api else None),
    ]
    for linha in receita_api:
        esperado = meses_sql.get(linha["ano_mes"], (None, None))
        verificacoes.append((f"receita {linha['ano_mes']}", esperado[0], linha["receita"]["centavos"]))
        verificacoes.append((f"pedidos {linha['ano_mes']}", esperado[1], linha["pedidos"]))

    falhas = 0
    for nome, esperado, obtido in verificacoes:
        ok = esperado == obtido
        falhas += 0 if ok else 1
        print(f"{'OK ' if ok else 'FALHA'} {nome}: esperado={esperado} api={obtido}")
    print(f"\n{len(verificacoes) - falhas}/{len(verificacoes)} conferências aprovadas")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
