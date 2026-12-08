import json

import pytest

from pipeline_dados.extracao import (
    decodificar, detectar_separador, descobrir_fontes, ler_csv, ler_json, ler_registros,
)


def test_decodificar_utf8_com_bom():
    texto, encoding = decodificar("nome;valor\nAçaí;10\n".encode("utf-8-sig"))
    assert "Açaí" in texto
    assert encoding == "utf-8-sig"


def test_decodificar_latin1():
    texto, encoding = decodificar("nome\nAçaí\n".encode("latin-1"))
    assert "Açaí" in texto
    assert encoding == "latin-1"


def test_detectar_separador_ponto_e_virgula():
    assert detectar_separador("a;b;c\n1;2;3") == ";"


def test_detectar_separador_virgula():
    assert detectar_separador("a,b,c\n1,2,3") == ","


def test_detectar_separador_tab():
    assert detectar_separador("a\tb\n1\t2") == "\t"


def test_ler_csv_com_ponto_e_virgula_e_espacos():
    registros = ler_csv("id; nome \n1; Ana \n2;Bruno\n".encode())
    assert registros == [{"id": "1", "nome": "Ana"}, {"id": "2", "nome": "Bruno"}]


def test_ler_csv_ignora_linhas_vazias():
    registros = ler_csv("id;nome\n1;Ana\n;\n2;Bruno\n".encode())
    assert len(registros) == 2


def test_ler_json_lista():
    dados = json.dumps([{"id": 1}, {"id": 2}]).encode()
    assert ler_json(dados) == [{"id": 1}, {"id": 2}]


def test_ler_json_envelope_registros():
    dados = json.dumps({"registros": [{"id": 1}]}).encode()
    assert ler_json(dados) == [{"id": 1}]


def test_ler_json_objeto_unico():
    assert ler_json(b'{"id": 1}') == [{"id": 1}]


def test_ler_json_item_invalido():
    with pytest.raises(ValueError):
        ler_json(b"[1, 2]")


def test_ler_registros_detecta_json():
    assert ler_registros(b'[{"a": 1}]') == [{"a": 1}]


def test_ler_registros_detecta_csv():
    assert ler_registros(b"a;b\n1;2") == [{"a": "1", "b": "2"}]


def test_ler_registros_formato_invalido():
    with pytest.raises(ValueError):
        ler_registros(b"{}", "xml")


def test_descobrir_fontes_diretorio(tmp_path):
    (tmp_path / "clientes.csv").write_text("id\n1", encoding="utf-8")
    (tmp_path / "pagamentos.json").write_text("[]", encoding="utf-8")
    fontes = descobrir_fontes(tmp_path)
    assert set(fontes) == {"clientes", "pagamentos"}


def test_descobrir_fontes_arquivo_unico(tmp_path):
    arquivo = tmp_path / "pedidos.csv"
    arquivo.write_text("id\n1", encoding="utf-8")
    assert descobrir_fontes(arquivo) == {"pedidos": arquivo}


def test_descobrir_fontes_arquivo_desconhecido(tmp_path):
    arquivo = tmp_path / "outro.csv"
    arquivo.write_text("id\n1", encoding="utf-8")
    with pytest.raises(ValueError):
        descobrir_fontes(arquivo)


def test_descobrir_fontes_diretorio_vazio(tmp_path):
    with pytest.raises(FileNotFoundError):
        descobrir_fontes(tmp_path)
