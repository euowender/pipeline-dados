"""Gerador de dados sintéticos realistas de vendas, com sujeira controlada.

Os dados gerados imitam arquivos reais de sistemas de vendas: valores em
formato brasileiro, datas em formatos mistos e uma taxa configurável de
problemas (duplicados, valores negativos, datas inválidas, e-mails
malformados e campos vazios) para exercitar as regras de qualidade.
"""

from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_PRIMEIROS = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fabio", "Gisele", "Heitor",
              "Igor", "Julia", "Kaique", "Larissa", "Marcos", "Natalia", "Otavio",
              "Paula", "Rafael", "Sofia", "Thiago", "Vanessa"]
_SOBRENOMES = ["Almeida", "Barbosa", "Cardoso", "Dias", "Esteves", "Ferreira", "Gomes",
               "Henriques", "Ignacio", "Junqueira", "Klein", "Lopes", "Mendes",
               "Nogueira", "Oliveira", "Pinto", "Queiroz", "Ribeiro", "Santos", "Teixeira"]
_CIDADES = [("São Paulo", "SP"), ("Campinas", "SP"), ("Rio de Janeiro", "RJ"),
            ("Belo Horizonte", "MG"), ("Curitiba", "PR"), ("Porto Alegre", "RS"),
            ("Salvador", "BA"), ("Fortaleza", "CE"), ("Recife", "PE"), ("Goiânia", "GO")]
_CATEGORIAS = {
    "Eletrônicos": ["Fone Bluetooth", "Mouse Sem Fio", "Teclado Mecânico", "Monitor 24pol",
                    "Webcam Full HD", "Carregador Turbo", "Hub USB-C", "Caixa de Som Portátil"],
    "Casa": ["Luminária LED", "Cadeira Ergonômica", "Mesa Dobrável", "Aspirador Robô",
             "Jogo de Panelas"],
    "Esporte": ["Tênis de Corrida", "Garrafa Térmica", "Mochila Impermeável", "Bicicleta Urbana"],
    "Livros": ["Livro de Python", "Livro de Dados", "Livro de Gestão", "Livro de Finanças"],
    "Beleza": ["Kit Skincare", "Perfume Importado", "Secador Profissional", "Escova Elétrica"],
}


def _fmt_reais(centavos: int) -> str:
    inteiro, resto = divmod(centavos, 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{resto:02d}"


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def gerar_registros(seed: int = 42, n_clientes: int = 60, n_produtos: int = 20,
                    n_pedidos: int = 400, taxa_sujeira: float = 0.08,
                    data_final: date = date(2025, 12, 31)) -> dict[str, list[dict[str, Any]]]:
    """Gera os registros brutos das quatro fontes de forma determinística."""
    rng = random.Random(seed)
    data_inicial = data_final - timedelta(days=364)

    clientes: list[dict[str, Any]] = []
    for i in range(1, n_clientes + 1):
        nome = f"{rng.choice(_PRIMEIROS)} {rng.choice(_SOBRENOMES)}"
        cidade, estado = rng.choice(_CIDADES)
        cadastro = data_inicial + timedelta(days=rng.randrange(0, 300))
        clientes.append({
            "id_cliente": f"C{i:04d}",
            "nome": nome,
            "email": nome.lower().replace(" ", ".") + f"{i}@exemplo.com.br",
            "cidade": cidade,
            "estado": estado,
            "data_cadastro": cadastro.isoformat() if i % 2 else _data_br(cadastro),
        })

    produtos: list[dict[str, Any]] = []
    catalogo = [(nome, cat) for cat, nomes in _CATEGORIAS.items() for nome in nomes]
    rng.shuffle(catalogo)
    for i in range(1, n_produtos + 1):
        nome, categoria = catalogo[(i - 1) % len(catalogo)]
        preco = rng.randrange(1990, 150000)
        produtos.append({
            "id_produto": f"P{i:03d}",
            "nome": f"{nome} {i}" if i > len(catalogo) else nome,
            "categoria": categoria,
            "preco": _fmt_reais(preco),
            "_preco_centavos": preco,
        })

    pedidos: list[dict[str, Any]] = []
    pagamentos: list[dict[str, Any]] = []
    for i in range(1, n_pedidos + 1):
        cliente = rng.choice(clientes)
        produto = rng.choice(produtos)
        quantidade = rng.choices([1, 2, 3, 4, 5], weights=[45, 25, 15, 10, 5])[0]
        valor = produto["_preco_centavos"] * quantidade
        data_pedido = data_inicial + timedelta(days=rng.randrange(0, 365))
        status = rng.choices(["concluido", "cancelado", "pendente"], weights=[85, 5, 10])[0]
        pedidos.append({
            "id_pedido": f"V{i:05d}",
            "id_cliente": cliente["id_cliente"],
            "id_produto": produto["id_produto"],
            "quantidade": quantidade,
            "valor_total": _fmt_reais(valor),
            "data_pedido": data_pedido.isoformat() if i % 3 else _data_br(data_pedido),
            "status": status,
        })
        if status != "cancelado":
            vencimento = data_pedido + timedelta(days=rng.choice([7, 14, 30]))
            sorteio = rng.random()
            if sorteio < 0.75:
                pagamento = vencimento - timedelta(days=rng.randrange(0, 5))
                status_pg, data_pg = "pago", pagamento.isoformat()
            elif vencimento < data_final:
                status_pg, data_pg = "vencido", ""
            else:
                status_pg, data_pg = "pendente", ""
            pagamentos.append({
                "id_pagamento": f"PG{i:05d}",
                "id_pedido": f"V{i:05d}",
                "valor": round(valor / 100, 2),
                "data_vencimento": vencimento.isoformat(),
                "data_pagamento": data_pg,
                "metodo": rng.choice(["pix", "boleto", "cartao"]),
                "status": status_pg,
            })

    _injetar_sujeira(rng, clientes, produtos, pedidos, pagamentos, taxa_sujeira)
    for produto in produtos:
        produto.pop("_preco_centavos", None)
    return {"clientes": clientes, "produtos": produtos,
            "pedidos": pedidos, "pagamentos": pagamentos}


def _injetar_sujeira(rng: random.Random, clientes, produtos, pedidos, pagamentos,
                     taxa: float) -> None:
    """Injeta um problema conhecido em uma fração dos registros de cada fonte."""
    if taxa <= 0:
        return

    def sujar(registros, problemas) -> None:
        quantidade = max(1, int(len(registros) * taxa)) if registros else 0
        for registro in rng.sample(registros, min(quantidade, len(registros))):
            rng.choice(problemas)(registro)

    sujar(clientes, [
        lambda c: c.update(email=c["email"].replace("@", " ").replace(".com", "")),
        lambda c: c.update(nome=""),
        lambda c: c.update(data_cadastro="32/13/2025"),
    ])
    sujar(produtos, [
        lambda p: p.update(preco="-" + str(p["preco"])),
        lambda p: p.update(preco="grátis"),
    ])
    sujar(pedidos, [
        lambda p: p.update(data_pedido="32/13/2025"),
        lambda p: p.update(quantidade=0),
        lambda p: p.update(id_cliente="C9999"),
        lambda p: p.update(valor_total="-R$ 10,00"),
    ])
    sujar(pagamentos, [
        lambda p: p.update(valor=-abs(float(p["valor"]))),
        lambda p: p.update(data_vencimento="não informado"),
        lambda p: p.update(status="desconhecido"),
    ])
    # Duplicados exatos (mesma chave natural) ao final de cada fonte.
    for fonte in (clientes, produtos, pedidos, pagamentos):
        if fonte:
            fonte.extend([dict(fonte[0]), dict(fonte[min(1, len(fonte) - 1)])])


def escrever_exemplos(diretorio: Path, seed: int = 42, n_clientes: int = 60,
                      n_produtos: int = 20, n_pedidos: int = 400,
                      taxa_sujeira: float = 0.08) -> dict[str, Path]:
    """Gera os arquivos de exemplo (CSV com ';' e JSON de pagamentos)."""
    diretorio.mkdir(parents=True, exist_ok=True)
    registros = gerar_registros(seed, n_clientes, n_produtos, n_pedidos, taxa_sujeira)
    caminhos: dict[str, Path] = {}
    for fonte in ("clientes", "produtos", "pedidos"):
        caminho = diretorio / f"{fonte}.csv"
        campos = list(registros[fonte][0].keys())
        with caminho.open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=campos, delimiter=";")
            escritor.writeheader()
            escritor.writerows(registros[fonte])
        caminhos[fonte] = caminho
    caminho_json = diretorio / "pagamentos.json"
    caminho_json.write_text(
        json.dumps(registros["pagamentos"], ensure_ascii=False, indent=2), encoding="utf-8")
    caminhos["pagamentos"] = caminho_json
    return caminhos
