import json
from datetime import date

import pytest

from pipeline_dados.agendador import executar_agendado
from pipeline_dados.banco import Banco
from pipeline_dados.cli import main
from pipeline_dados.gerador import escrever_exemplos, gerar_registros
from pipeline_dados.pipeline import executar_pipeline


def test_gerador_deterministico():
    a = gerar_registros(seed=7, n_clientes=5, n_produtos=3, n_pedidos=10, taxa_sujeira=0)
    b = gerar_registros(seed=7, n_clientes=5, n_produtos=3, n_pedidos=10, taxa_sujeira=0)
    assert a == b


def test_gerador_quantidades():
    registros = gerar_registros(seed=1, n_clientes=10, n_produtos=4, n_pedidos=20, taxa_sujeira=0)
    assert len(registros["clientes"]) == 10
    assert len(registros["produtos"]) == 4
    assert len(registros["pedidos"]) == 20
    assert 0 < len(registros["pagamentos"]) <= 20


def test_gerador_sem_sujeira_tudo_valido():
    from pipeline_dados.transformacao import TRANSFORMADORES

    registros = gerar_registros(seed=3, n_clientes=15, n_produtos=5, n_pedidos=50, taxa_sujeira=0)
    for fonte, transformador in TRANSFORMADORES.items():
        resultado = transformador(registros[fonte])
        assert resultado.quarentena == [], fonte


def test_gerador_com_sujeira_gera_quarentena():
    from pipeline_dados.transformacao import TRANSFORMADORES

    registros = gerar_registros(seed=42, n_clientes=60, n_produtos=20, n_pedidos=400,
                                taxa_sujeira=0.08)
    total_quarentena = sum(
        len(t(registros[fonte]).quarentena) for fonte, t in TRANSFORMADORES.items())
    assert total_quarentena > 0


def test_escrever_exemplos(tmp_path):
    caminhos = escrever_exemplos(tmp_path, seed=1, n_clientes=5, n_produtos=3,
                                 n_pedidos=10, taxa_sujeira=0)
    assert set(caminhos) == {"clientes", "produtos", "pedidos", "pagamentos"}
    for caminho in caminhos.values():
        assert caminho.is_file()
    pagamentos = json.loads(caminhos["pagamentos"].read_text(encoding="utf-8"))
    assert isinstance(pagamentos, list)


def test_pipeline_com_exemplos_gerados(tmp_path):
    escrever_exemplos(tmp_path / "entrada", seed=42, n_clientes=30, n_produtos=10,
                      n_pedidos=150, taxa_sujeira=0.08)
    banco = Banco(":memory:")
    resultado = executar_pipeline(banco, tmp_path / "entrada")
    assert resultado["status"] == "sucesso"
    assert resultado["aceitas"] > 0
    assert resultado["quarentena"] > 0
    banco.fechar()


def test_cli_gerar_e_executar(tmp_path, capsys):
    entrada = tmp_path / "entrada"
    banco_path = tmp_path / "teste.db"
    assert main(["gerar-dados", "--saida", str(entrada), "--clientes", "10",
                 "--produtos", "5", "--pedidos", "40", "--sujeira", "0"]) == 0
    assert main(["executar", "--entrada", str(entrada), "--banco", str(banco_path)]) == 0
    saida = capsys.readouterr().out
    assert '"status": "sucesso"' in saida


def test_cli_relatorio(tmp_path, capsys):
    entrada = tmp_path / "entrada"
    banco_path = tmp_path / "teste.db"
    main(["gerar-dados", "--saida", str(entrada), "--clientes", "10",
          "--produtos", "5", "--pedidos", "40", "--sujeira", "0"])
    main(["executar", "--entrada", str(entrada), "--banco", str(banco_path)])
    capsys.readouterr()
    assert main(["relatorio", "--banco", str(banco_path),
                 "--referencia", "2026-01-15"]) == 0
    saida = capsys.readouterr().out
    assert "Receita total" in saida
    assert "Qualidade da última execução" in saida


def test_cli_executar_agendado(tmp_path):
    entrada = tmp_path / "entrada"
    banco_path = tmp_path / "teste.db"
    main(["gerar-dados", "--saida", str(entrada), "--clientes", "5",
          "--produtos", "3", "--pedidos", "10", "--sujeira", "0"])
    assert main(["executar", "--entrada", str(entrada), "--banco", str(banco_path),
                 "--agendado", "--intervalo-segundos", "1", "--max-execucoes", "2"]) == 0
    banco = Banco(str(banco_path))
    assert banco.consultar_um("SELECT COUNT(*) AS n FROM execucoes")["n"] == 2
    banco.fechar()


def test_agendador_executa_e_dorme():
    chamadas = []
    dormidas = []
    total = executar_agendado(lambda: chamadas.append(1), 5, max_execucoes=3,
                              dormir=dormidas.append)
    assert total == 3
    assert len(chamadas) == 3
    assert dormidas == [5, 5]


def test_agendador_sobrevive_a_falha():
    chamadas = []

    def falhar_uma_vez():
        chamadas.append(1)
        if len(chamadas) == 1:
            raise RuntimeError("falha simulada")

    total = executar_agendado(falhar_uma_vez, 1, max_execucoes=2, dormir=lambda _: None)
    assert total == 2
    assert len(chamadas) == 2


def test_agendador_intervalo_invalido():
    with pytest.raises(ValueError):
        executar_agendado(lambda: None, 0, max_execucoes=1, dormir=lambda _: None)
