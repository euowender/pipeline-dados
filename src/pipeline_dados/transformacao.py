"""Etapa de transformação: normalização, regras de qualidade e deduplicação.

Cada registro bruto passa por normalização (datas, moeda em centavos,
e-mails, textos) e por regras de qualidade. Registros que violam uma regra
vão para a quarentena com o motivo registrado; duplicados por chave natural
são deduplicados mantendo a última ocorrência do lote.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}

_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
_FORMATOS_DATA = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d")
STATUS_PEDIDO = {"concluido": "concluido", "concluído": "concluido", "cancelado": "cancelado",
                 "pendente": "pendente", "entregue": "concluido", "pago": "concluido"}
STATUS_PAGAMENTO = {"pago": "pago", "pendente": "pendente", "vencido": "vencido",
                    "cancelado": "cancelado", "em_aberto": "pendente", "aberto": "pendente"}
METODOS = {"pix", "boleto", "cartao", "cartão", "transferencia", "transferência", "dinheiro"}


@dataclass
class ItemQuarentena:
    fonte: str
    registro_original: dict[str, Any]
    motivo: str
    detalhe: str = ""


@dataclass
class ResultadoTransformacao:
    validos: list[dict[str, Any]] = field(default_factory=list)
    quarentena: list[ItemQuarentena] = field(default_factory=list)
    duplicados: int = 0

    @property
    def motivos(self) -> dict[str, int]:
        contagem: dict[str, int] = {}
        for item in self.quarentena:
            contagem[item.motivo] = contagem.get(item.motivo, 0) + 1
        return contagem


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    return " ".join(str(valor).split())


def normalizar_email(valor: Any) -> str:
    return _texto(valor).lower()


def email_valido(email: str) -> bool:
    return bool(_RE_EMAIL.match(email))


def parse_data(valor: Any) -> date | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = _texto(valor)
    if not texto:
        return None
    texto = texto.replace("T", " ").split(" ")[0]
    for formato in _FORMATOS_DATA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def data_plausivel(data: date) -> bool:
    return 2000 <= data.year <= 2100


def parse_moeda_centavos(valor: Any) -> int | None:
    """Converte valores monetários (número ou texto pt-BR/en) para centavos."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            return int((Decimal(str(valor)) * 100).to_integral_value())
        except InvalidOperation:
            return None
    texto = _texto(valor).replace("R$", "").strip()
    if not texto:
        return None
    negativo = texto.startswith("-")
    texto = texto.lstrip("+-").strip()
    try:
        if "," in texto:
            numero = Decimal(texto.replace(".", "").replace(",", "."))
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
            numero = Decimal(texto.replace(".", ""))
        else:
            numero = Decimal(texto)
    except InvalidOperation:
        return None
    centavos = int((numero * 100).to_integral_value())
    return -centavos if negativo else centavos


def formatar_reais(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    inteiro, resto = divmod(abs(centavos), 100)
    inteiro_fmt = f"{inteiro:,}".replace(",", ".")
    return f"{sinal}R$ {inteiro_fmt},{resto:02d}"


def faixa_valor(centavos: int) -> str:
    if centavos <= 100_00:
        return "ate_100"
    if centavos <= 500_00:
        return "100_500"
    if centavos <= 1000_00:
        return "500_1000"
    return "acima_1000"


def _inteiro(valor: Any) -> int | None:
    if isinstance(valor, bool) or valor is None:
        return None
    try:
        return int(Decimal(str(valor).strip()))
    except (InvalidOperation, ValueError):
        return None


def _id(valor: Any) -> str:
    return _texto(valor)


def _deduplicar(resultado: ResultadoTransformacao, chave: str) -> ResultadoTransformacao:
    vistos: dict[str, dict[str, Any]] = {}
    for registro in resultado.validos:
        identificador = str(registro[chave])
        if identificador in vistos:
            resultado.duplicados += 1
        vistos[identificador] = registro
    resultado.validos = list(vistos.values())
    return resultado


def transformar_clientes(registros: list[dict[str, Any]]) -> ResultadoTransformacao:
    resultado = ResultadoTransformacao()
    for bruto in registros:
        id_cliente = _id(bruto.get("id_cliente"))
        nome = _texto(bruto.get("nome"))
        email = normalizar_email(bruto.get("email"))
        cidade = _texto(bruto.get("cidade"))
        estado = _texto(bruto.get("estado")).upper()
        if not id_cliente or not nome or not email:
            resultado.quarentena.append(ItemQuarentena(
                "clientes", bruto, "campo_obrigatorio_ausente",
                "id_cliente, nome e email são obrigatórios"))
            continue
        if not email_valido(email):
            resultado.quarentena.append(ItemQuarentena("clientes", bruto, "email_invalido", email))
            continue
        if estado and estado not in UFS:
            resultado.quarentena.append(ItemQuarentena("clientes", bruto, "estado_invalido", estado))
            continue
        data_cadastro = None
        if _texto(bruto.get("data_cadastro")):
            data_cadastro = parse_data(bruto.get("data_cadastro"))
            if data_cadastro is None or not data_plausivel(data_cadastro):
                resultado.quarentena.append(ItemQuarentena(
                    "clientes", bruto, "data_invalida", str(bruto.get("data_cadastro"))))
                continue
        resultado.validos.append({
            "id_cliente": id_cliente, "nome": nome, "email": email,
            "cidade": cidade, "estado": estado,
            "data_cadastro": data_cadastro.isoformat() if data_cadastro else None,
        })
    return _deduplicar(resultado, "id_cliente")


def transformar_produtos(registros: list[dict[str, Any]]) -> ResultadoTransformacao:
    resultado = ResultadoTransformacao()
    for bruto in registros:
        id_produto = _id(bruto.get("id_produto"))
        nome = _texto(bruto.get("nome"))
        categoria = _texto(bruto.get("categoria"))
        preco_bruto = bruto.get("preco", bruto.get("preco_centavos"))
        if not id_produto or not nome or preco_bruto in (None, ""):
            resultado.quarentena.append(ItemQuarentena(
                "produtos", bruto, "campo_obrigatorio_ausente",
                "id_produto, nome e preco são obrigatórios"))
            continue
        if "preco_centavos" in bruto and "preco" not in bruto:
            preco = _inteiro(preco_bruto)
        else:
            preco = parse_moeda_centavos(preco_bruto)
        if preco is None:
            resultado.quarentena.append(ItemQuarentena("produtos", bruto, "valor_invalido", str(preco_bruto)))
            continue
        if preco < 0:
            resultado.quarentena.append(ItemQuarentena("produtos", bruto, "valor_negativo", str(preco_bruto)))
            continue
        resultado.validos.append({
            "id_produto": id_produto, "nome": nome, "categoria": categoria,
            "preco_centavos": preco,
        })
    return _deduplicar(resultado, "id_produto")


def transformar_pedidos(registros: list[dict[str, Any]]) -> ResultadoTransformacao:
    resultado = ResultadoTransformacao()
    for bruto in registros:
        id_pedido = _id(bruto.get("id_pedido"))
        id_cliente = _id(bruto.get("id_cliente"))
        id_produto = _id(bruto.get("id_produto"))
        if not id_pedido or not id_cliente or not id_produto:
            resultado.quarentena.append(ItemQuarentena(
                "pedidos", bruto, "campo_obrigatorio_ausente",
                "id_pedido, id_cliente e id_produto são obrigatórios"))
            continue
        quantidade = _inteiro(bruto.get("quantidade"))
        if quantidade is None or quantidade <= 0:
            resultado.quarentena.append(ItemQuarentena(
                "pedidos", bruto, "quantidade_invalida", str(bruto.get("quantidade"))))
            continue
        valor_bruto = bruto.get("valor_total", bruto.get("valor_centavos"))
        if "valor_centavos" in bruto and "valor_total" not in bruto:
            valor = _inteiro(valor_bruto)
        else:
            valor = parse_moeda_centavos(valor_bruto)
        if valor is None:
            resultado.quarentena.append(ItemQuarentena("pedidos", bruto, "valor_invalido", str(valor_bruto)))
            continue
        if valor < 0:
            resultado.quarentena.append(ItemQuarentena("pedidos", bruto, "valor_negativo", str(valor_bruto)))
            continue
        data_pedido = parse_data(bruto.get("data_pedido"))
        if data_pedido is None or not data_plausivel(data_pedido):
            resultado.quarentena.append(ItemQuarentena(
                "pedidos", bruto, "data_invalida", str(bruto.get("data_pedido"))))
            continue
        status = STATUS_PEDIDO.get(_texto(bruto.get("status")).lower())
        if status is None:
            resultado.quarentena.append(ItemQuarentena(
                "pedidos", bruto, "status_invalido", str(bruto.get("status"))))
            continue
        resultado.validos.append({
            "id_pedido": id_pedido, "id_cliente": id_cliente, "id_produto": id_produto,
            "quantidade": quantidade, "valor_centavos": valor,
            "data_pedido": data_pedido.isoformat(),
            "ano_mes": data_pedido.strftime("%Y-%m"),
            "faixa_valor": faixa_valor(valor), "status": status,
        })
    return _deduplicar(resultado, "id_pedido")


def transformar_pagamentos(registros: list[dict[str, Any]]) -> ResultadoTransformacao:
    resultado = ResultadoTransformacao()
    for bruto in registros:
        id_pagamento = _id(bruto.get("id_pagamento"))
        id_pedido = _id(bruto.get("id_pedido"))
        if not id_pagamento or not id_pedido:
            resultado.quarentena.append(ItemQuarentena(
                "pagamentos", bruto, "campo_obrigatorio_ausente",
                "id_pagamento e id_pedido são obrigatórios"))
            continue
        valor_bruto = bruto.get("valor", bruto.get("valor_centavos"))
        if "valor_centavos" in bruto and "valor" not in bruto:
            valor = _inteiro(valor_bruto)
        else:
            valor = parse_moeda_centavos(valor_bruto)
        if valor is None:
            resultado.quarentena.append(ItemQuarentena("pagamentos", bruto, "valor_invalido", str(valor_bruto)))
            continue
        if valor < 0:
            resultado.quarentena.append(ItemQuarentena("pagamentos", bruto, "valor_negativo", str(valor_bruto)))
            continue
        vencimento = parse_data(bruto.get("data_vencimento"))
        if vencimento is None or not data_plausivel(vencimento):
            resultado.quarentena.append(ItemQuarentena(
                "pagamentos", bruto, "data_invalida", str(bruto.get("data_vencimento"))))
            continue
        pagamento = None
        if _texto(bruto.get("data_pagamento")):
            pagamento = parse_data(bruto.get("data_pagamento"))
            if pagamento is None or not data_plausivel(pagamento):
                resultado.quarentena.append(ItemQuarentena(
                    "pagamentos", bruto, "data_invalida", str(bruto.get("data_pagamento"))))
                continue
        status = STATUS_PAGAMENTO.get(_texto(bruto.get("status")).lower())
        if status is None:
            resultado.quarentena.append(ItemQuarentena(
                "pagamentos", bruto, "status_invalido", str(bruto.get("status"))))
            continue
        if status == "pago" and pagamento is None:
            resultado.quarentena.append(ItemQuarentena(
                "pagamentos", bruto, "pagamento_sem_data",
                "status pago exige data_pagamento"))
            continue
        metodo = _texto(bruto.get("metodo")).lower()
        if metodo and metodo not in METODOS:
            resultado.quarentena.append(ItemQuarentena(
                "pagamentos", bruto, "metodo_invalido", metodo))
            continue
        resultado.validos.append({
            "id_pagamento": id_pagamento, "id_pedido": id_pedido,
            "valor_centavos": valor,
            "data_vencimento": vencimento.isoformat(),
            "data_pagamento": pagamento.isoformat() if pagamento else None,
            "metodo": metodo, "status": status,
        })
    return _deduplicar(resultado, "id_pagamento")


TRANSFORMADORES = {
    "clientes": transformar_clientes,
    "produtos": transformar_produtos,
    "pedidos": transformar_pedidos,
    "pagamentos": transformar_pagamentos,
}
