from datetime import date

import pytest

from pipeline_dados.transformacao import (
    email_valido, faixa_valor, formatar_reais, normalizar_email, parse_data,
    parse_moeda_centavos, transformar_clientes, transformar_pagamentos,
    transformar_pedidos, transformar_produtos,
)


@pytest.mark.parametrize("bruto,esperado", [
    ("R$ 1.234,56", 123456),
    ("1234,56", 123456),
    ("1234.56", 123456),
    ("1.234", 123400),
    ("R$ 0,99", 99),
    (150, 15000),
    (19.9, 1990),
    ("-R$ 10,00", -1000),
    ("abc", None),
    ("", None),
    (None, None),
])
def test_parse_moeda(bruto, esperado):
    assert parse_moeda_centavos(bruto) == esperado


@pytest.mark.parametrize("bruto,esperado", [
    ("2025-03-10", date(2025, 3, 10)),
    ("10/03/2025", date(2025, 3, 10)),
    ("10-03-2025", date(2025, 3, 10)),
    ("2025-03-10T14:30:00", date(2025, 3, 10)),
    ("32/13/2025", None),
    ("não informado", None),
    ("", None),
])
def test_parse_data(bruto, esperado):
    assert parse_data(bruto) == esperado


def test_formatar_reais():
    assert formatar_reais(123456) == "R$ 1.234,56"
    assert formatar_reais(99) == "R$ 0,99"
    assert formatar_reais(-1000) == "-R$ 10,00"


@pytest.mark.parametrize("centavos,esperado", [
    (5000, "ate_100"), (10000, "ate_100"), (10001, "100_500"),
    (50000, "100_500"), (50001, "500_1000"), (100001, "acima_1000"),
])
def test_faixa_valor(centavos, esperado):
    assert faixa_valor(centavos) == esperado


def test_email():
    assert email_valido("ana@exemplo.com.br")
    assert not email_valido("ana exemplo.com")
    assert not email_valido("ana@exemplo")
    assert normalizar_email("  Ana@Exemplo.COM ") == "ana@exemplo.com"


def _cliente(**extra):
    base = {"id_cliente": "C1", "nome": "Ana", "email": "ana@exemplo.com",
            "cidade": "São Paulo", "estado": "sp", "data_cadastro": "05/01/2025"}
    base.update(extra)
    return base


def test_cliente_valido_normaliza():
    resultado = transformar_clientes([_cliente(email=" ANA@EXEMPLO.COM ")])
    assert resultado.quarentena == []
    valido = resultado.validos[0]
    assert valido["email"] == "ana@exemplo.com"
    assert valido["estado"] == "SP"
    assert valido["data_cadastro"] == "2025-01-05"


def test_cliente_sem_nome_quarentena():
    resultado = transformar_clientes([_cliente(nome="")])
    assert resultado.validos == []
    assert resultado.quarentena[0].motivo == "campo_obrigatorio_ausente"


def test_cliente_email_invalido():
    resultado = transformar_clientes([_cliente(email="ana exemplo.com")])
    assert resultado.quarentena[0].motivo == "email_invalido"


def test_cliente_estado_invalido():
    resultado = transformar_clientes([_cliente(estado="XX")])
    assert resultado.quarentena[0].motivo == "estado_invalido"


def test_cliente_data_invalida():
    resultado = transformar_clientes([_cliente(data_cadastro="32/13/2025")])
    assert resultado.quarentena[0].motivo == "data_invalida"


def test_cliente_duplicado_mantem_ultimo():
    resultado = transformar_clientes([_cliente(nome="Ana"), _cliente(nome="Ana Maria")])
    assert len(resultado.validos) == 1
    assert resultado.validos[0]["nome"] == "Ana Maria"
    assert resultado.duplicados == 1


def test_produto_preco_negativo():
    resultado = transformar_produtos([
        {"id_produto": "P1", "nome": "Mouse", "categoria": "Eletrônicos", "preco": "-R$ 10,00"}])
    assert resultado.quarentena[0].motivo == "valor_negativo"


def test_produto_preco_invalido():
    resultado = transformar_produtos([
        {"id_produto": "P1", "nome": "Mouse", "categoria": "", "preco": "grátis"}])
    assert resultado.quarentena[0].motivo == "valor_invalido"


def test_produto_preco_centavos_direto():
    resultado = transformar_produtos([
        {"id_produto": "P1", "nome": "Mouse", "categoria": "", "preco_centavos": 9900}])
    assert resultado.validos[0]["preco_centavos"] == 9900


def _pedido(**extra):
    base = {"id_pedido": "V1", "id_cliente": "C1", "id_produto": "P1", "quantidade": 2,
            "valor_total": "R$ 200,00", "data_pedido": "2025-03-10", "status": "concluido"}
    base.update(extra)
    return base


def test_pedido_valido_enriquece():
    resultado = transformar_pedidos([_pedido()])
    valido = resultado.validos[0]
    assert valido["valor_centavos"] == 20000
    assert valido["ano_mes"] == "2025-03"
    assert valido["faixa_valor"] == "100_500"


def test_pedido_quantidade_zero():
    resultado = transformar_pedidos([_pedido(quantidade=0)])
    assert resultado.quarentena[0].motivo == "quantidade_invalida"


def test_pedido_valor_negativo():
    resultado = transformar_pedidos([_pedido(valor_total="-10,00")])
    assert resultado.quarentena[0].motivo == "valor_negativo"


def test_pedido_status_invalido():
    resultado = transformar_pedidos([_pedido(status="voando")])
    assert resultado.quarentena[0].motivo == "status_invalido"


def test_pedido_status_sinonimo():
    resultado = transformar_pedidos([_pedido(status="Entregue")])
    assert resultado.validos[0]["status"] == "concluido"


def test_pedido_sem_cliente():
    resultado = transformar_pedidos([_pedido(id_cliente="")])
    assert resultado.quarentena[0].motivo == "campo_obrigatorio_ausente"


def _pagamento(**extra):
    base = {"id_pagamento": "PG1", "id_pedido": "V1", "valor": 200.0,
            "data_vencimento": "2025-03-17", "data_pagamento": "2025-03-16",
            "metodo": "pix", "status": "pago"}
    base.update(extra)
    return base


def test_pagamento_valido():
    resultado = transformar_pagamentos([_pagamento()])
    assert resultado.validos[0]["valor_centavos"] == 20000


def test_pagamento_pago_sem_data():
    resultado = transformar_pagamentos([_pagamento(data_pagamento="")])
    assert resultado.quarentena[0].motivo == "pagamento_sem_data"


def test_pagamento_metodo_invalido():
    resultado = transformar_pagamentos([_pagamento(metodo="cheque")])
    assert resultado.quarentena[0].motivo == "metodo_invalido"


def test_pagamento_vencimento_invalido():
    resultado = transformar_pagamentos([_pagamento(data_vencimento="não informado")])
    assert resultado.quarentena[0].motivo == "data_invalida"


def test_motivos_agregados():
    resultado = transformar_clientes([_cliente(email="x"), _cliente(id_cliente="C2", email="y")])
    assert resultado.motivos == {"email_invalido": 2}
