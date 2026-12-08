from datetime import date

from pipeline_dados import indicadores
from pipeline_dados.pipeline import executar_fonte_unica


def _carregar(banco, massa):
    for fonte in ("clientes", "produtos", "pedidos", "pagamentos"):
        executar_fonte_unica(banco, fonte, massa[fonte])


def test_resumo_valores_conferidos(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    dados = indicadores.resumo(banco, date(2025, 4, 10))
    assert dados["receita_total"]["centavos"] == 95000
    assert dados["pedidos_concluidos"] == 3
    assert dados["ticket_medio"]["centavos"] == 31666
    assert dados["clientes"] == 2
    assert dados["produtos"] == 2
    assert dados["total_vencido"]["centavos"] == 25000
    assert dados["pagamentos_vencidos"] == 1


def test_receita_por_mes(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    receita = indicadores.receita_por_mes(banco)
    assert [(r["ano_mes"], r["receita"]["centavos"], r["pedidos"]) for r in receita] == [
        ("2025-03", 45000, 2), ("2025-04", 50000, 1)]


def test_receita_ignora_cancelados(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    total = sum(r["receita"]["centavos"] for r in indicadores.receita_por_mes(banco))
    assert total == 95000  # o pedido cancelado de R$ 100 não entra


def test_ticket_medio(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    dados = indicadores.ticket_medio(banco)
    assert dados["ticket_medio"]["centavos"] == 31666
    assert dados["ticket_medio"]["formatado"] == "R$ 316,66"


def test_top_produtos(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    top = indicadores.top_produtos(banco, 5)
    assert top[0]["nome"] == "Teclado"
    assert top[0]["receita"]["centavos"] == 75000
    assert top[0]["itens_vendidos"] == 3
    assert top[1]["nome"] == "Mouse"
    assert top[1]["receita"]["centavos"] == 20000


def test_top_produtos_limite(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    assert len(indicadores.top_produtos(banco, 1)) == 1


def test_inadimplentes_referencia(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    inadimplentes = indicadores.clientes_inadimplentes(banco, date(2025, 4, 10))
    assert len(inadimplentes) == 1
    assert inadimplentes[0]["nome"] == "Bruno Barbosa"
    assert inadimplentes[0]["total_vencido"]["centavos"] == 25000
    assert inadimplentes[0]["dias_atraso_maximo"] == 14


def test_inadimplentes_depois(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    inadimplentes = indicadores.clientes_inadimplentes(banco, date(2025, 5, 1))
    por_nome = {c["nome"]: c for c in inadimplentes}
    assert por_nome["Ana Almeida"]["total_vencido"]["centavos"] == 50000
    assert por_nome["Ana Almeida"]["dias_atraso_maximo"] == 19
    assert por_nome["Bruno Barbosa"]["dias_atraso_maximo"] == 35


def test_inadimplentes_vazio_antes_dos_vencimentos(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    assert indicadores.clientes_inadimplentes(banco, date(2025, 3, 1)) == []


def test_qualidade_ultima_execucao(banco, massa_conhecida):
    _carregar(banco, massa_conhecida)
    qualidade = indicadores.qualidade_ultima_execucao(banco)
    assert qualidade["status"] == "sucesso"
    assert qualidade["taxa_aceitacao"] == 1.0
    assert qualidade["motivos_quarentena"] == {}


def test_qualidade_com_quarentena(banco):
    executar_fonte_unica(banco, "clientes", [
        {"id_cliente": "C1", "nome": "Ana", "email": "ana@exemplo.com", "estado": "SP"},
        {"id_cliente": "C2", "nome": "Bia", "email": "invalido", "estado": "SP"},
    ])
    qualidade = indicadores.qualidade_ultima_execucao(banco)
    assert qualidade["linhas_lidas"] == 2
    assert qualidade["linhas_aceitas"] == 1
    assert qualidade["taxa_aceitacao"] == 0.5
    assert qualidade["motivos_quarentena"] == {"email_invalido": 1}
    assert qualidade["exemplos_quarentena"][0]["registro"]["id_cliente"] == "C2"


def test_banco_vazio(banco):
    dados = indicadores.resumo(banco, date(2025, 1, 1))
    assert dados["receita_total"]["centavos"] == 0
    assert dados["ticket_medio"]["centavos"] == 0
    assert indicadores.receita_por_mes(banco) == []
    assert indicadores.qualidade_ultima_execucao(banco) is None
