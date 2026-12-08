import json

from pipeline_dados import indicadores
from pipeline_dados.pipeline import executar_fonte_unica, executar_pipeline


def _executar_massa(banco, massa):
    for fonte in ("clientes", "produtos", "pedidos", "pagamentos"):
        executar_fonte_unica(banco, fonte, massa[fonte])


def test_carga_modelo_dimensional(banco, massa_conhecida):
    _executar_massa(banco, massa_conhecida)
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM dim_clientes")["n"] == 2
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM dim_produtos")["n"] == 2
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM fato_vendas")["n"] == 4
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM fato_pagamentos")["n"] == 3


def test_carga_idempotente(banco, massa_conhecida):
    _executar_massa(banco, massa_conhecida)
    _executar_massa(banco, massa_conhecida)
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM fato_vendas")["n"] == 4
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM dim_clientes")["n"] == 2
    soma = banco.consultar_um("SELECT SUM(valor_centavos) AS s FROM fato_vendas")
    assert soma["s"] == 95000 + 10000  # inclui o cancelado de R$ 100


def test_upsert_atualiza_registro(banco, massa_conhecida):
    _executar_massa(banco, massa_conhecida)
    alterado = [dict(massa_conhecida["clientes"][0], nome="Ana Souza")]
    resultado = executar_fonte_unica(banco, "clientes", alterado)
    assert resultado["detalhe"]["por_fonte"]["clientes"]["atualizados"] == 1
    linha = banco.consultar_um("SELECT nome FROM dim_clientes WHERE id_cliente = 'C1'")
    assert linha["nome"] == "Ana Souza"


def test_referencia_inexistente_vai_para_quarentena(banco, massa_conhecida):
    executar_fonte_unica(banco, "clientes", massa_conhecida["clientes"])
    executar_fonte_unica(banco, "produtos", massa_conhecida["produtos"])
    orfao = [{"id_pedido": "V9", "id_cliente": "C999", "id_produto": "P1", "quantidade": 1,
              "valor_total": "R$ 100,00", "data_pedido": "2025-03-10", "status": "concluido"}]
    resultado = executar_fonte_unica(banco, "pedidos", orfao)
    assert resultado["aceitas"] == 0
    assert resultado["quarentena"] == 1
    qualidade = indicadores.qualidade_ultima_execucao(banco)
    assert qualidade["motivos_quarentena"] == {"referencia_inexistente": 1}


def test_pagamento_sem_pedido_quarentena(banco, massa_conhecida):
    _executar_massa(banco, massa_conhecida)
    orfao = [{"id_pagamento": "PG9", "id_pedido": "V404", "valor": 10.0,
              "data_vencimento": "2025-05-01", "data_pagamento": "",
              "metodo": "pix", "status": "pendente"}]
    resultado = executar_fonte_unica(banco, "pagamentos", orfao)
    assert resultado["quarentena"] == 1


def test_execucao_registrada(banco, massa_conhecida):
    resultado = executar_fonte_unica(banco, "clientes", massa_conhecida["clientes"])
    historico = indicadores.historico_execucoes(banco)
    assert historico[0]["id"] == resultado["execucao_id"]
    assert historico[0]["status"] == "sucesso"
    assert historico[0]["linhas_lidas"] == 2
    assert historico[0]["linhas_aceitas"] == 2


def test_quarentena_grava_registro_original(banco):
    executar_fonte_unica(banco, "clientes", [
        {"id_cliente": "C1", "nome": "Ana", "email": "invalido", "cidade": "", "estado": "SP"}])
    linhas = banco.consultar("SELECT * FROM quarentena")
    assert len(linhas) == 1
    assert json.loads(linhas[0]["registro_original"])["email"] == "invalido"
    assert linhas[0]["motivo"] == "email_invalido"


def test_pipeline_completo_diretorio(banco, massa_conhecida, tmp_path):
    import csv as csv_mod

    for fonte in ("clientes", "produtos", "pedidos"):
        caminho = tmp_path / f"{fonte}.csv"
        with caminho.open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv_mod.DictWriter(
                arquivo, fieldnames=list(massa_conhecida[fonte][0].keys()), delimiter=";")
            escritor.writeheader()
            escritor.writerows(massa_conhecida[fonte])
    (tmp_path / "pagamentos.json").write_text(
        json.dumps(massa_conhecida["pagamentos"]), encoding="utf-8")

    resultado = executar_pipeline(banco, tmp_path)
    assert resultado["status"] == "sucesso"
    assert resultado["lidas"] == 11
    assert resultado["aceitas"] == 11
    assert resultado["quarentena"] == 0


def test_pipeline_reexecucao_nao_duplica(banco, massa_conhecida, tmp_path):
    (tmp_path / "clientes.json").write_text(json.dumps(massa_conhecida["clientes"]), encoding="utf-8")
    (tmp_path / "produtos.json").write_text(json.dumps(massa_conhecida["produtos"]), encoding="utf-8")
    (tmp_path / "pedidos.json").write_text(json.dumps(massa_conhecida["pedidos"]), encoding="utf-8")
    (tmp_path / "pagamentos.json").write_text(json.dumps(massa_conhecida["pagamentos"]), encoding="utf-8")
    executar_pipeline(banco, tmp_path)
    segunda = executar_pipeline(banco, tmp_path)
    assert segunda["detalhe"]["por_fonte"]["pedidos"]["atualizados"] == 4
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM fato_vendas")["n"] == 4
    assert len(indicadores.historico_execucoes(banco)) == 2


def test_fonte_unica_desconhecida(banco):
    import pytest

    with pytest.raises(ValueError):
        executar_fonte_unica(banco, "estoque", [])
