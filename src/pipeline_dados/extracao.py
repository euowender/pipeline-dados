"""Etapa de extração: leitura de CSV e JSON com detecção de formato."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

FONTES = ("clientes", "produtos", "pedidos", "pagamentos")


def decodificar(dados: bytes) -> tuple[str, str]:
    """Decodifica bytes tentando UTF-8 (com/sem BOM) e caindo para Latin-1."""
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return dados.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return dados.decode("latin-1"), "latin-1"


def detectar_separador(texto: str) -> str:
    primeira = texto.splitlines()[0] if texto.splitlines() else ""
    contagens = {sep: primeira.count(sep) for sep in (";", ",", "\t", "|")}
    melhor = max(contagens, key=lambda s: contagens[s])
    return melhor if contagens[melhor] > 0 else ","


def ler_csv(dados: bytes) -> list[dict[str, Any]]:
    texto, _ = decodificar(dados)
    separador = detectar_separador(texto)
    leitor = csv.DictReader(io.StringIO(texto), delimiter=separador)
    registros: list[dict[str, Any]] = []
    for linha in leitor:
        registro = {
            (chave.strip() if isinstance(chave, str) else chave): (
                valor.strip() if isinstance(valor, str) else valor
            )
            for chave, valor in linha.items()
            if chave is not None
        }
        if any(str(v).strip() for v in registro.values() if v is not None):
            registros.append(registro)
    return registros


def ler_json(dados: bytes) -> list[dict[str, Any]]:
    texto, _ = decodificar(dados)
    conteudo = json.loads(texto)
    if isinstance(conteudo, dict):
        for chave in ("registros", "dados", "items", "resultados"):
            if isinstance(conteudo.get(chave), list):
                conteudo = conteudo[chave]
                break
        else:
            conteudo = [conteudo]
    if not isinstance(conteudo, list):
        raise ValueError("JSON de entrada deve ser uma lista de objetos")
    registros = []
    for item in conteudo:
        if not isinstance(item, dict):
            raise ValueError("JSON de entrada deve conter apenas objetos")
        registros.append({str(k).strip(): v for k, v in item.items()})
    return registros


def ler_registros(dados: bytes, formato: str | None = None) -> list[dict[str, Any]]:
    """Lê registros de bytes, detectando o formato quando não informado."""
    if formato is None:
        inicio = dados.lstrip()[:1]
        formato = "json" if inicio in (b"[", b"{") else "csv"
    formato = formato.lower().lstrip(".")
    if formato == "json":
        return ler_json(dados)
    if formato == "csv":
        return ler_csv(dados)
    raise ValueError(f"formato não suportado: {formato}")


def ler_arquivo(caminho: Path) -> list[dict[str, Any]]:
    return ler_registros(caminho.read_bytes(), caminho.suffix)


def descobrir_fontes(entrada: Path) -> dict[str, Path]:
    """Localiza os arquivos de cada fonte em um diretório (ou arquivo único)."""
    if entrada.is_file():
        nome = entrada.stem.lower()
        if nome not in FONTES:
            raise ValueError(
                f"arquivo '{entrada.name}' não corresponde a uma fonte conhecida {FONTES}"
            )
        return {nome: entrada}
    fontes: dict[str, Path] = {}
    for fonte in FONTES:
        for extensao in (".csv", ".json"):
            candidato = entrada / f"{fonte}{extensao}"
            if candidato.is_file():
                fontes[fonte] = candidato
                break
    if not fontes:
        raise FileNotFoundError(f"nenhum arquivo de fonte encontrado em {entrada}")
    return fontes
