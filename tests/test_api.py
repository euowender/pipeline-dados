import json
import threading
import urllib.error
import urllib.request

import pytest

from pipeline_dados.api import criar_servidor
from pipeline_dados.pipeline import executar_fonte_unica


@pytest.fixture
def servidor(banco, massa_conhecida):
    for fonte in ("clientes", "produtos", "pedidos", "pagamentos"):
        executar_fonte_unica(banco, fonte, massa_conhecida[fonte])
    instancia = criar_servidor(banco, "127.0.0.1", 0)
    porta = instancia.server_address[1]
    thread = threading.Thread(target=instancia.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{porta}"
    instancia.shutdown()
    instancia.server_close()


def _get(base, caminho):
    with urllib.request.urlopen(base + caminho, timeout=10) as resposta:
        return resposta.status, json.loads(resposta.read().decode("utf-8"))


def _post(base, caminho, corpo: bytes, content_type: str):
    requisicao = urllib.request.Request(
        base + caminho, data=corpo, method="POST",
        headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(requisicao, timeout=10) as resposta:
            return resposta.status, json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        return erro.code, json.loads(erro.read().decode("utf-8"))


def test_saude(servidor):
    status, dados = _get(servidor, "/saude")
    assert status == 200
    assert dados == {"status": "ok"}


def test_resumo(servidor):
    status, dados = _get(servidor, "/api/resumo?referencia=2025-04-10")
    assert status == 200
    assert dados["receita_total"]["centavos"] == 95000


def test_receita_mensal(servidor):
    status, dados = _get(servidor, "/api/receita-mensal")
    assert status == 200
    assert dados[0]["ano_mes"] == "2025-03"


def test_ticket_medio(servidor):
    status, dados = _get(servidor, "/api/ticket-medio")
    assert status == 200
    assert dados["pedidos_concluidos"] == 3


def test_top_produtos(servidor):
    status, dados = _get(servidor, "/api/top-produtos?limite=1")
    assert status == 200
    assert dados[0]["nome"] == "Teclado"


def test_inadimplentes(servidor):
    status, dados = _get(servidor, "/api/inadimplentes?referencia=2025-04-10")
    assert status == 200
    assert dados[0]["nome"] == "Bruno Barbosa"


def test_qualidade(servidor):
    status, dados = _get(servidor, "/api/qualidade")
    assert status == 200
    assert dados["status"] == "sucesso"


def test_execucoes(servidor):
    status, dados = _get(servidor, "/api/execucoes")
    assert status == 200
    assert len(dados) == 4


def test_dashboard_html(servidor):
    with urllib.request.urlopen(servidor + "/", timeout=10) as resposta:
        html = resposta.read().decode("utf-8")
    assert resposta.status == 200
    assert "Pipeline de Dados" in html
    assert 'id="grafico-receita"' in html


def test_app_js(servidor):
    with urllib.request.urlopen(servidor + "/app.js", timeout=10) as resposta:
        assert resposta.status == 200
        assert b"graficoBarrasVerticais" in resposta.read()


def test_rota_inexistente(servidor):
    with pytest.raises(urllib.error.HTTPError) as erro:
        _get(servidor, "/api/nao-existe")
    assert erro.value.code == 404


def test_importar_json(servidor):
    corpo = json.dumps({"fonte": "clientes", "registros": [
        {"id_cliente": "C9", "nome": "Novo Cliente", "email": "novo@exemplo.com",
         "cidade": "Recife", "estado": "PE"}]}).encode()
    status, dados = _post(servidor, "/api/importar", corpo, "application/json")
    assert status == 200
    assert dados["aceitas"] == 1
    _, resumo = _get(servidor, "/api/resumo")
    assert resumo["clientes"] == 3


def test_importar_csv_bruto(servidor):
    corpo = b"id_produto;nome;categoria;preco\nP9;Webcam;Eletronicos;R$ 300,00\n"
    status, dados = _post(servidor, "/api/importar?fonte=produtos&formato=csv",
                          corpo, "text/csv")
    assert status == 200
    assert dados["aceitas"] == 1


def test_importar_multipart(servidor):
    boundary = "----teste1234"
    corpo = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="fonte"\r\n\r\n'
        "clientes\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="arquivo"; filename="clientes.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
        "id_cliente;nome;email;cidade;estado\n"
        "C10;Maria; maria@exemplo.com ;Fortaleza;CE\n"
        f"--{boundary}--\r\n"
    ).encode()
    status, dados = _post(servidor, "/api/importar", corpo,
                          f"multipart/form-data; boundary={boundary}")
    assert status == 200
    assert dados["aceitas"] == 1


def test_importar_fonte_invalida(servidor):
    corpo = json.dumps({"fonte": "estoque", "registros": []}).encode()
    status, dados = _post(servidor, "/api/importar", corpo, "application/json")
    assert status == 400
    assert "erro" in dados


def test_referencia_invalida(servidor):
    with pytest.raises(urllib.error.HTTPError) as erro:
        _get(servidor, "/api/resumo?referencia=ontem")
    assert erro.value.code == 400


def test_receita_categoria_e_estado(servidor):
    status, categorias = _get(servidor, "/api/receita-categoria")
    assert status == 200
    assert categorias[0]["categoria"] == "Eletrônicos"
    assert categorias[0]["participacao_percentual"] == 100.0
    status, estados = _get(servidor, "/api/receita-estado")
    assert status == 200
    assert [e["estado"] for e in estados] == ["SP", "PR"]
