"""Orquestração do pipeline: extrair → transformar → validar referências → carregar."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .banco import Banco
from .carga import CARREGADORES
from .extracao import FONTES, descobrir_fontes, ler_arquivo
from .logs import log_evento, obter_logger
from .transformacao import TRANSFORMADORES, ItemQuarentena

logger = obter_logger()


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iniciar_execucao(banco: Banco) -> int:
    banco.executar("INSERT INTO execucoes (inicio, status) VALUES (?, 'executando')", (_agora(),))
    banco.commit()
    linha = banco.consultar_um("SELECT MAX(id) AS id FROM execucoes")
    return int(linha["id"]) if linha else 0


def _finalizar_execucao(banco: Banco, execucao_id: int, status: str, totais: dict[str, int],
                        detalhe: dict[str, Any]) -> None:
    banco.executar(
        """
        UPDATE execucoes SET fim = ?, status = ?, linhas_lidas = ?, linhas_aceitas = ?,
            linhas_quarentena = ?, linhas_duplicadas = ?, detalhe = ?
        WHERE id = ?
        """,
        (_agora(), status, totais["lidas"], totais["aceitas"], totais["quarentena"],
         totais["duplicadas"], json.dumps(detalhe, ensure_ascii=False), execucao_id),
    )
    banco.commit()


def _gravar_quarentena(banco: Banco, execucao_id: int, itens: list[ItemQuarentena]) -> None:
    agora = _agora()
    banco.executar_muitos(
        "INSERT INTO quarentena (execucao_id, fonte, registro_original, motivo, detalhe, criado_em) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [(execucao_id, i.fonte, json.dumps(i.registro_original, ensure_ascii=False, default=str),
          i.motivo, i.detalhe, agora) for i in itens],
    )


def _validar_referencias(banco: Banco, fonte: str, validos: list[dict[str, Any]],
                         brutos_por_id: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[ItemQuarentena]]:
    """Move para a quarentena registros cujas referências não existem."""
    if fonte == "pedidos":
        clientes = {str(l["id_cliente"]) for l in banco.consultar("SELECT id_cliente FROM dim_clientes")}
        produtos = {str(l["id_produto"]) for l in banco.consultar("SELECT id_produto FROM dim_produtos")}
        aceitos, quarentena = [], []
        for registro in validos:
            faltando = []
            if registro["id_cliente"] not in clientes:
                faltando.append(f"cliente {registro['id_cliente']}")
            if registro["id_produto"] not in produtos:
                faltando.append(f"produto {registro['id_produto']}")
            if faltando:
                quarentena.append(ItemQuarentena(
                    fonte, brutos_por_id.get(registro["id_pedido"], registro),
                    "referencia_inexistente", ", ".join(faltando)))
            else:
                aceitos.append(registro)
        return aceitos, quarentena
    if fonte == "pagamentos":
        pedidos = {str(l["id_pedido"]) for l in banco.consultar("SELECT id_pedido FROM fato_vendas")}
        aceitos, quarentena = [], []
        for registro in validos:
            if registro["id_pedido"] not in pedidos:
                quarentena.append(ItemQuarentena(
                    fonte, brutos_por_id.get(registro["id_pagamento"], registro),
                    "referencia_inexistente", f"pedido {registro['id_pedido']}"))
            else:
                aceitos.append(registro)
        return aceitos, quarentena
    return validos, []


_CHAVES = {"clientes": "id_cliente", "produtos": "id_produto",
           "pedidos": "id_pedido", "pagamentos": "id_pagamento"}


def processar_fonte(banco: Banco, execucao_id: int, fonte: str,
                    registros_brutos: list[dict[str, Any]]) -> dict[str, Any]:
    """Transforma, valida referências e carrega uma fonte. Retorna o resumo."""
    resultado = TRANSFORMADORES[fonte](registros_brutos)
    chave = _CHAVES[fonte]
    brutos_por_id = {str(r.get(chave, "")): r for r in registros_brutos}
    aceitos, quarentena_ref = _validar_referencias(banco, fonte, resultado.validos, brutos_por_id)
    quarentena = resultado.quarentena + quarentena_ref
    carga = CARREGADORES[fonte](banco, aceitos)
    _gravar_quarentena(banco, execucao_id, quarentena)
    banco.commit()
    motivos: dict[str, int] = {}
    for item in quarentena:
        motivos[item.motivo] = motivos.get(item.motivo, 0) + 1
    resumo = {
        "lidas": len(registros_brutos),
        "aceitas": len(aceitos),
        "quarentena": len(quarentena),
        "duplicadas": resultado.duplicados,
        "inseridos": carga["inseridos"],
        "atualizados": carga["atualizados"],
        "motivos_quarentena": motivos,
    }
    log_evento(logger, "fonte processada", fonte=fonte, **resumo)
    return resumo


def executar_pipeline(banco: Banco, entrada: Path | dict[str, Path]) -> dict[str, Any]:
    """Executa o pipeline completo a partir de um diretório ou mapa de arquivos."""
    fontes = descobrir_fontes(entrada) if isinstance(entrada, Path) else entrada
    execucao_id = _iniciar_execucao(banco)
    log_evento(logger, "execução iniciada", execucao_id=execucao_id,
               fontes=sorted(fontes.keys()))
    totais = {"lidas": 0, "aceitas": 0, "quarentena": 0, "duplicadas": 0}
    detalhe: dict[str, Any] = {"por_fonte": {}}
    try:
        for fonte in FONTES:
            if fonte not in fontes:
                continue
            brutos = ler_arquivo(fontes[fonte])
            resumo = processar_fonte(banco, execucao_id, fonte, brutos)
            detalhe["por_fonte"][fonte] = resumo
            for campo in totais:
                totais[campo] += resumo[campo]
    except Exception as exc:
        _finalizar_execucao(banco, execucao_id, "falha", totais,
                            {**detalhe, "erro": str(exc)})
        log_evento(logger, "execução falhou", execucao_id=execucao_id, erro=str(exc))
        raise
    _finalizar_execucao(banco, execucao_id, "sucesso", totais, detalhe)
    log_evento(logger, "execução concluída", execucao_id=execucao_id, **totais)
    return {"execucao_id": execucao_id, "status": "sucesso", **totais, "detalhe": detalhe}


def executar_fonte_unica(banco: Banco, fonte: str,
                         registros_brutos: list[dict[str, Any]]) -> dict[str, Any]:
    """Executa o pipeline para uma única fonte (usado no upload da API)."""
    if fonte not in FONTES:
        raise ValueError(f"fonte desconhecida: {fonte}")
    execucao_id = _iniciar_execucao(banco)
    try:
        resumo = processar_fonte(banco, execucao_id, fonte, registros_brutos)
    except Exception as exc:
        _finalizar_execucao(banco, execucao_id, "falha",
                            {"lidas": len(registros_brutos), "aceitas": 0,
                             "quarentena": 0, "duplicadas": 0}, {"erro": str(exc)})
        raise
    totais = {campo: resumo[campo] for campo in ("lidas", "aceitas", "quarentena", "duplicadas")}
    _finalizar_execucao(banco, execucao_id, "sucesso", totais, {"por_fonte": {fonte: resumo}})
    return {"execucao_id": execucao_id, "status": "sucesso", **totais,
            "detalhe": {"por_fonte": {fonte: resumo}}}
