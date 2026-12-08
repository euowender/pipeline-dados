"""Interface de linha de comando: gerar-dados, executar, relatorio, servir."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import indicadores
from .agendador import executar_agendado
from .api import servir
from .banco import Banco
from .config import Config
from .gerador import escrever_exemplos
from .pipeline import executar_pipeline
from .transformacao import formatar_reais


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pipeline-dados",
        description="Pipeline ETL de vendas com qualidade de dados e dashboard.")
    sub = parser.add_subparsers(dest="comando", required=True)

    gerar = sub.add_parser("gerar-dados", help="gera arquivos de exemplo com sujeira controlada")
    gerar.add_argument("--saida", default="dados/exemplo")
    gerar.add_argument("--seed", type=int, default=42)
    gerar.add_argument("--clientes", type=int, default=60)
    gerar.add_argument("--produtos", type=int, default=20)
    gerar.add_argument("--pedidos", type=int, default=400)
    gerar.add_argument("--sujeira", type=float, default=0.08)

    executar = sub.add_parser("executar", help="executa o pipeline (uma vez ou agendado)")
    executar.add_argument("--entrada", default=None)
    executar.add_argument("--banco", default=None)
    executar.add_argument("--agendado", action="store_true")
    executar.add_argument("--intervalo-segundos", type=int, default=None)
    executar.add_argument("--max-execucoes", type=int, default=None)

    relatorio = sub.add_parser("relatorio", help="imprime indicadores e qualidade")
    relatorio.add_argument("--banco", default=None)
    relatorio.add_argument("--referencia", default=None, help="data YYYY-MM-DD")

    servidor = sub.add_parser("servir", help="sobe a API e o dashboard")
    servidor.add_argument("--banco", default=None)
    servidor.add_argument("--host", default="127.0.0.1")
    servidor.add_argument("--porta", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    config = Config.do_ambiente()

    if args.comando == "gerar-dados":
        caminhos = escrever_exemplos(
            Path(args.saida), seed=args.seed, n_clientes=args.clientes,
            n_produtos=args.produtos, n_pedidos=args.pedidos, taxa_sujeira=args.sujeira)
        for fonte, caminho in sorted(caminhos.items()):
            print(f"{fonte}: {caminho}")
        return 0

    if args.comando == "executar":
        entrada = Path(args.entrada or config.entrada)
        banco = Banco(args.banco or config.banco)
        try:
            if args.agendado:
                intervalo = args.intervalo_segundos or config.intervalo_segundos
                total = executar_agendado(
                    lambda: executar_pipeline(banco, entrada),
                    intervalo, max_execucoes=args.max_execucoes)
                print(f"execuções agendadas concluídas: {total}")
            else:
                resultado = executar_pipeline(banco, entrada)
                print(json.dumps(resultado, ensure_ascii=False, indent=2))
        finally:
            banco.fechar()
        return 0

    if args.comando == "relatorio":
        referencia = date.fromisoformat(args.referencia) if args.referencia else None
        banco = Banco(args.banco or config.banco)
        try:
            _imprimir_relatorio(banco, referencia)
        finally:
            banco.fechar()
        return 0

    if args.comando == "servir":
        banco = Banco(args.banco or config.banco)
        try:
            servir(banco, host=args.host, porta=args.porta or config.porta)
        finally:
            banco.fechar()
        return 0

    return 1  # pragma: no cover


def _imprimir_relatorio(banco: Banco, referencia: date | None) -> None:
    dados = indicadores.resumo(banco, referencia)
    print("Resumo")
    print(f"  Receita total: {dados['receita_total']['formatado']}")
    print(f"  Pedidos concluídos: {dados['pedidos_concluidos']}")
    print(f"  Ticket médio: {dados['ticket_medio']['formatado']}")
    print(f"  Clientes: {dados['clientes']} | Produtos: {dados['produtos']}")
    print(f"  Total vencido: {dados['total_vencido']['formatado']} "
          f"({dados['pagamentos_vencidos']} pagamentos)")
    print("\nReceita por mês")
    for linha in indicadores.receita_por_mes(banco):
        print(f"  {linha['ano_mes']}: {linha['receita']['formatado']} "
              f"({linha['pedidos']} pedidos)")
    print("\nTop produtos")
    for produto in indicadores.top_produtos(banco, 5):
        print(f"  {produto['nome']}: {produto['receita']['formatado']} "
              f"({produto['itens_vendidos']} itens)")
    print("\nClientes inadimplentes")
    inadimplentes = indicadores.clientes_inadimplentes(banco, referencia, 10)
    if not inadimplentes:
        print("  nenhum")
    for cliente in inadimplentes:
        print(f"  {cliente['nome']}: {cliente['total_vencido']['formatado']} "
              f"(atraso máximo de {cliente['dias_atraso_maximo']} dias)")
    qualidade = indicadores.qualidade_ultima_execucao(banco)
    if qualidade:
        print("\nQualidade da última execução")
        print(f"  Execução {qualidade['id']} ({qualidade['status']}): "
              f"{qualidade['linhas_aceitas']}/{qualidade['linhas_lidas']} aceitas, "
              f"{qualidade['linhas_quarentena']} em quarentena, "
              f"{qualidade['linhas_duplicadas']} duplicadas")
        for motivo, n in qualidade["motivos_quarentena"].items():
            print(f"    {motivo}: {n}")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
