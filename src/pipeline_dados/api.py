"""API HTTP e dashboard, usando apenas a biblioteca padrão."""

from __future__ import annotations

import json
import mimetypes
import re
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import indicadores
from .banco import Banco
from .extracao import FONTES, ler_registros
from .logs import log_evento, obter_logger
from .pipeline import executar_fonte_unica

logger = obter_logger()
DIRETORIO_WEB = Path(__file__).resolve().parents[2] / "web"
LIMITE_UPLOAD = 10 * 1024 * 1024  # 10 MiB


def _parse_referencia(params: dict[str, list[str]]) -> date | None:
    bruto = params.get("referencia", [None])[0]
    if not bruto:
        return None
    return date.fromisoformat(bruto)


def _parse_multipart(corpo: bytes, content_type: str) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """Extrai campos e arquivos de um corpo multipart/form-data."""
    match = re.search(r"boundary=([^;]+)", content_type)
    if not match:
        raise ValueError("multipart sem boundary")
    boundary = match.group(1).strip().strip('"').encode()
    campos: dict[str, str] = {}
    arquivos: dict[str, tuple[str, bytes]] = {}
    for parte in corpo.split(b"--" + boundary):
        parte = parte.strip(b"\r\n")
        if not parte or parte == b"--":
            continue
        cabecalho, _, conteudo = parte.partition(b"\r\n\r\n")
        cabecalho_txt = cabecalho.decode("utf-8", "replace")
        nome_match = re.search(r'name="([^"]+)"', cabecalho_txt)
        if not nome_match:
            continue
        nome = nome_match.group(1)
        arquivo_match = re.search(r'filename="([^"]*)"', cabecalho_txt)
        if arquivo_match and arquivo_match.group(1):
            arquivos[nome] = (arquivo_match.group(1), conteudo.rstrip(b"\r\n"))
        else:
            campos[nome] = conteudo.decode("utf-8", "replace").strip()
    return campos, arquivos


class Manipulador(BaseHTTPRequestHandler):
    banco: Banco  # injetado por criar_servidor
    server_version = "PipelineDados/1.0"

    def log_message(self, formato: str, *args: object) -> None:  # silencia o log padrão
        log_evento(logger, "requisição", metodo=self.command, caminho=self.path)

    # -- utilidades -----------------------------------------------------
    def _json(self, status: int, payload: Any) -> None:
        corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _erro(self, status: int, mensagem: str) -> None:
        self._json(status, {"erro": mensagem})

    def _estatico(self, nome: str) -> None:
        caminho = (DIRETORIO_WEB / nome).resolve()
        if DIRETORIO_WEB.resolve() not in caminho.parents or not caminho.is_file():
            self._erro(404, "arquivo não encontrado")
            return
        corpo = caminho.read_bytes()
        tipo = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    # -- rotas ----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - nome exigido pelo http.server
        url = urlparse(self.path)
        params = parse_qs(url.query)
        try:
            if url.path in ("/", "/index.html"):
                self._estatico("index.html")
            elif url.path == "/app.js":
                self._estatico("app.js")
            elif url.path == "/styles.css":
                self._estatico("styles.css")
            elif url.path == "/saude":
                self._json(200, {"status": "ok"})
            elif url.path == "/api/resumo":
                self._json(200, indicadores.resumo(self.banco, _parse_referencia(params)))
            elif url.path == "/api/receita-mensal":
                self._json(200, indicadores.receita_por_mes(self.banco))
            elif url.path == "/api/receita-categoria":
                self._json(200, indicadores.receita_por_categoria(self.banco))
            elif url.path == "/api/receita-estado":
                self._json(200, indicadores.receita_por_estado(self.banco))
            elif url.path == "/api/ticket-medio":
                self._json(200, indicadores.ticket_medio(self.banco))
            elif url.path == "/api/top-produtos":
                limite = int(params.get("limite", ["5"])[0])
                self._json(200, indicadores.top_produtos(self.banco, limite))
            elif url.path == "/api/inadimplentes":
                limite = int(params.get("limite", ["20"])[0])
                self._json(200, indicadores.clientes_inadimplentes(
                    self.banco, _parse_referencia(params), limite))
            elif url.path == "/api/qualidade":
                qualidade = indicadores.qualidade_ultima_execucao(self.banco)
                if qualidade is None:
                    self._erro(404, "nenhuma execução registrada")
                else:
                    self._json(200, qualidade)
            elif url.path == "/api/execucoes":
                limite = int(params.get("limite", ["10"])[0])
                self._json(200, indicadores.historico_execucoes(self.banco, limite))
            else:
                self._erro(404, "rota não encontrada")
        except ValueError as exc:
            self._erro(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            log_evento(logger, "erro na API", erro=str(exc))
            self._erro(500, "erro interno")

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path != "/api/importar":
            self._erro(404, "rota não encontrada")
            return
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho <= 0 or tamanho > LIMITE_UPLOAD:
            self._erro(413, "corpo vazio ou acima do limite de 10 MiB")
            return
        corpo = self.rfile.read(tamanho)
        content_type = self.headers.get("Content-Type", "")
        try:
            fonte, registros = self._extrair_upload(corpo, content_type, parse_qs(url.query))
            resultado = executar_fonte_unica(self.banco, fonte, registros)
            self._json(200, resultado)
        except ValueError as exc:
            self._erro(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            log_evento(logger, "erro na importação", erro=str(exc))
            self._erro(500, "erro interno")

    @staticmethod
    def _extrair_upload(corpo: bytes, content_type: str,
                        params: dict[str, list[str]]) -> tuple[str, list[dict[str, Any]]]:
        if content_type.startswith("multipart/form-data"):
            campos, arquivos = _parse_multipart(corpo, content_type)
            if "arquivo" not in arquivos:
                raise ValueError("campo de arquivo 'arquivo' é obrigatório")
            nome_arquivo, dados = arquivos["arquivo"]
            fonte = campos.get("fonte") or Path(nome_arquivo).stem.lower()
            if fonte not in FONTES:
                raise ValueError(f"fonte desconhecida: {fonte}")
            return fonte, ler_registros(dados, Path(nome_arquivo).suffix)
        if content_type.startswith("application/json"):
            payload = json.loads(corpo.decode("utf-8"))
            fonte = payload.get("fonte", "")
            if fonte not in FONTES:
                raise ValueError(f"fonte desconhecida: {fonte}")
            registros = payload.get("registros")
            if not isinstance(registros, list):
                raise ValueError("campo 'registros' deve ser uma lista")
            return fonte, registros
        fonte = params.get("fonte", [""])[0]
        if fonte not in FONTES:
            raise ValueError("informe ?fonte=clientes|produtos|pedidos|pagamentos")
        formato = params.get("formato", [None])[0]
        return fonte, ler_registros(corpo, formato)


def criar_servidor(banco: Banco, host: str = "127.0.0.1", porta: int = 8000) -> ThreadingHTTPServer:
    manipulador = type("ManipuladorComBanco", (Manipulador,), {"banco": banco})
    return ThreadingHTTPServer((host, porta), manipulador)


def servir(banco: Banco, host: str = "127.0.0.1", porta: int = 8000) -> None:
    servidor = criar_servidor(banco, host, porta)
    log_evento(logger, "servidor iniciado", host=host, porta=porta)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        log_evento(logger, "servidor encerrado")
    finally:
        servidor.server_close()
