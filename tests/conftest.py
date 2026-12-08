import pytest

from pipeline_dados.banco import Banco


@pytest.fixture
def banco():
    instancia = Banco(":memory:")
    yield instancia
    instancia.fechar()


@pytest.fixture
def massa_conhecida():
    """Massa pequena com valores conferidos à mão para os indicadores."""
    return {
        "clientes": [
            {"id_cliente": "C1", "nome": "Ana Almeida", "email": "ana@exemplo.com",
             "cidade": "São Paulo", "estado": "SP", "data_cadastro": "2025-01-05"},
            {"id_cliente": "C2", "nome": "Bruno Barbosa", "email": "bruno@exemplo.com",
             "cidade": "Curitiba", "estado": "PR", "data_cadastro": "2025-02-10"},
        ],
        "produtos": [
            {"id_produto": "P1", "nome": "Mouse", "categoria": "Eletrônicos", "preco": "R$ 100,00"},
            {"id_produto": "P2", "nome": "Teclado", "categoria": "Eletrônicos", "preco": "R$ 250,00"},
        ],
        "pedidos": [
            {"id_pedido": "V1", "id_cliente": "C1", "id_produto": "P1", "quantidade": 2,
             "valor_total": "R$ 200,00", "data_pedido": "2025-03-10", "status": "concluido"},
            {"id_pedido": "V2", "id_cliente": "C2", "id_produto": "P2", "quantidade": 1,
             "valor_total": "R$ 250,00", "data_pedido": "2025-03-20", "status": "concluido"},
            {"id_pedido": "V3", "id_cliente": "C1", "id_produto": "P2", "quantidade": 2,
             "valor_total": "R$ 500,00", "data_pedido": "2025-04-05", "status": "concluido"},
            {"id_pedido": "V4", "id_cliente": "C2", "id_produto": "P1", "quantidade": 1,
             "valor_total": "R$ 100,00", "data_pedido": "2025-04-06", "status": "cancelado"},
        ],
        "pagamentos": [
            {"id_pagamento": "PG1", "id_pedido": "V1", "valor": 200.00,
             "data_vencimento": "2025-03-17", "data_pagamento": "2025-03-16",
             "metodo": "pix", "status": "pago"},
            {"id_pagamento": "PG2", "id_pedido": "V2", "valor": 250.00,
             "data_vencimento": "2025-03-27", "data_pagamento": "",
             "metodo": "boleto", "status": "vencido"},
            {"id_pagamento": "PG3", "id_pedido": "V3", "valor": 500.00,
             "data_vencimento": "2025-04-12", "data_pagamento": "",
             "metodo": "pix", "status": "pendente"},
        ],
    }
