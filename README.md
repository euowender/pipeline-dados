# Pipeline de Dados — ETL de Vendas com Qualidade e Dashboard

Pipeline de dados completo em Python: extrai vendas de arquivos CSV e JSON, aplica normalização e regras de qualidade com quarentena de registros inválidos, carrega um modelo dimensional de forma idempotente e expõe indicadores de negócio por API HTTP e dashboard web.

O projeto foi construído sem dependências obrigatórias (apenas a biblioteca padrão do Python 3.12), com suíte de testes automatizados cobrindo cada etapa do pipeline.

## Visão geral

Sistemas de vendas reais produzem dados imperfeitos: e-mails malformados, datas inválidas, valores negativos, registros duplicados e referências quebradas. Este pipeline trata esses problemas de forma explícita:

- **Extração** de CSV e JSON com detecção de encoding (UTF-8/Latin-1) e de separador (`;`, `,`, tabulação).
- **Transformação** com normalização (datas em múltiplos formatos, moeda brasileira para centavos, e-mails, estados) e enriquecimento (ano-mês e faixa de valor).
- **Qualidade** com regras nomeadas: registros inválidos vão para uma tabela de quarentena com o motivo registrado, em vez de serem descartados silenciosamente.
- **Deduplicação** por chave natural dentro do lote e **carga idempotente** por upsert: reexecutar o pipeline não duplica dados.
- **Execuções registradas** com contagens de linhas lidas, aceitas, em quarentena e duplicadas, além do relatório de qualidade por execução.
- **Indicadores**: receita por mês, ticket médio, produtos com maior receita e clientes inadimplentes.
- **Dashboard web** em JavaScript puro com gráficos SVG próprios, tabelas de dados alternativas e importação de arquivos pela interface.
- **Agendamento** simples por intervalo configurável, com logs estruturados em JSON.

## Arquitetura

```mermaid
flowchart LR
    subgraph Fontes
        A[clientes.csv]
        B[produtos.csv]
        C[pedidos.csv]
        D[pagamentos.json]
    end
    subgraph Pipeline
        E[Extração<br/>encoding e separador]
        F[Transformação<br/>normalização e enriquecimento]
        G{Regras de<br/>qualidade}
        H[Quarentena<br/>motivo registrado]
        I[Validação de<br/>referências]
        J[Carga<br/>upsert idempotente]
    end
    subgraph Banco
        K[dim_clientes]
        L[dim_produtos]
        M[fato_vendas]
        N[fato_pagamentos]
        O[execucoes e quarentena]
    end
    subgraph Consumo
        P[API HTTP]
        Q[Dashboard web]
        R[CLI relatorio]
    end
    A --> E
    B --> E
    C --> E
    D --> E
    E --> F --> G
    G -- inválido --> H
    G -- válido --> I
    I -- referência quebrada --> H
    I --> J
    J --> K
    J --> L
    J --> M
    J --> N
    H --> O
    K --> P
    L --> P
    M --> P
    N --> P
    O --> P
    P --> Q
    P --> R
```

### Modelo dimensional

| Tabela | Papel | Chave |
| --- | --- | --- |
| `dim_clientes` | Dimensão de clientes | `id_cliente` |
| `dim_produtos` | Dimensão de produtos | `id_produto` |
| `fato_vendas` | Fato de pedidos/vendas | `id_pedido` |
| `fato_pagamentos` | Fato de pagamentos | `id_pagamento` |
| `execucoes` | Registro de cada execução do pipeline | `id` |
| `quarentena` | Registros rejeitados, com motivo e original | `id` |

Valores monetários são armazenados em **centavos inteiros**, evitando erros de ponto flutuante. A camada de banco usa SQLite por padrão e aceita `DATABASE_URL` PostgreSQL quando um driver (`psycopg`/`psycopg2`) está instalado — o SQL de carga (`INSERT ... ON CONFLICT`) é portável entre os dois.

## Regras de qualidade

| Motivo | Regra |
| --- | --- |
| `campo_obrigatorio_ausente` | Identificadores e campos essenciais vazios |
| `email_invalido` | E-mail fora do formato esperado |
| `estado_invalido` | UF brasileira inexistente |
| `data_invalida` | Data não interpretável ou fora da faixa plausível (2000–2100) |
| `valor_invalido` | Valor monetário não interpretável |
| `valor_negativo` | Preço, valor de pedido ou de pagamento negativo |
| `quantidade_invalida` | Quantidade menor ou igual a zero |
| `status_invalido` | Status fora do vocabulário conhecido |
| `metodo_invalido` | Método de pagamento desconhecido |
| `pagamento_sem_data` | Pagamento com status pago sem data de pagamento |
| `referencia_inexistente` | Pedido sem cliente/produto ou pagamento sem pedido |

Duplicados por chave natural dentro do lote mantêm a última ocorrência e são contados separadamente, sem ir para a quarentena.

## Indicadores

- **Receita por mês**: soma dos pedidos concluídos por ano-mês, com contagem de pedidos e ticket médio do mês.
- **Ticket médio**: receita total de pedidos concluídos dividida pelo número de pedidos.
- **Top produtos**: produtos ordenados por receita, com itens vendidos e pedidos.
- **Receita por categoria e por estado**: receita, pedidos, itens, ticket médio e participação percentual de cada grupo sobre a receita total de pedidos concluídos. Categoria ou estado vazio aparece com rótulo explícito, em vez de sumir do relatório.
- **Clientes inadimplentes**: pagamentos não pagos com vencimento anterior à data de referência, agrupados por cliente, com total vencido e maior atraso em dias.
- **Qualidade**: taxa de aceitação da última execução, motivos de quarentena e exemplos de registros rejeitados.

## Como rodar

Requer Python 3.11 ou superior. Não há dependências obrigatórias.

```bash
# Instalar (opcional; também funciona com PYTHONPATH=src)
pip install .

# Gerar dados de exemplo (com sujeira controlada)
pipeline-dados gerar-dados --saida dados/exemplo

# Executar o pipeline
pipeline-dados executar --entrada dados/exemplo --banco dados/pipeline.db

# Ver o relatório no terminal
pipeline-dados relatorio --banco dados/pipeline.db

# Subir API e dashboard em http://127.0.0.1:8000
pipeline-dados servir --banco dados/pipeline.db
```

Execução agendada (a cada hora, por exemplo):

```bash
pipeline-dados executar --agendado --intervalo-segundos 3600
```

Com Docker:

```bash
docker build -t pipeline-dados .
docker run --rm -p 8000:8000 pipeline-dados
```

A imagem já executa o pipeline sobre os dados de exemplo durante o build, então o dashboard sobe populado.

## API

| Método e rota | Descrição |
| --- | --- |
| `GET /saude` | Verificação de saúde |
| `GET /api/resumo?referencia=AAAA-MM-DD` | Totais: receita, ticket médio, vencidos |
| `GET /api/receita-mensal` | Receita e pedidos por mês |
| `GET /api/receita-categoria` | Receita, pedidos e participação percentual por categoria de produto |
| `GET /api/receita-estado` | Receita, pedidos e participação percentual por estado do cliente |
| `GET /api/ticket-medio` | Ticket médio geral |
| `GET /api/top-produtos?limite=5` | Produtos com maior receita |
| `GET /api/inadimplentes?referencia=AAAA-MM-DD` | Clientes com pagamentos vencidos |
| `GET /api/qualidade` | Qualidade da última execução, com exemplos de quarentena |
| `GET /api/execucoes?limite=10` | Histórico de execuções |
| `POST /api/importar` | Importa um arquivo (multipart, JSON ou corpo bruto com `?fonte=`) e processa a fonte |

Exemplo de importação por linha de comando:

```bash
curl -F fonte=pedidos -F arquivo=@pedidos.csv http://127.0.0.1:8000/api/importar
```

## Formato de entrada

Os arquivos de entrada seguem os campos abaixo (CSV com `;` ou `,`, ou JSON como lista de objetos). Os exemplos em `dados/exemplo/` demonstram o formato, incluindo formatos brasileiros de moeda (`R$ 1.234,56`) e de data (`10/03/2025`).

- **clientes**: `id_cliente`, `nome`, `email`, `cidade`, `estado`, `data_cadastro`
- **produtos**: `id_produto`, `nome`, `categoria`, `preco`
- **pedidos**: `id_pedido`, `id_cliente`, `id_produto`, `quantidade`, `valor_total`, `data_pedido`, `status` (`concluido`, `cancelado`, `pendente`)
- **pagamentos**: `id_pagamento`, `id_pedido`, `valor`, `data_vencimento`, `data_pagamento`, `metodo` (`pix`, `boleto`, `cartao`), `status` (`pago`, `pendente`, `vencido`, `cancelado`)

## Testes

```bash
pip install pytest
python -m pytest -q
```

A suíte (119 testes) cobre extração (encoding, separadores, JSON), cada regra de qualidade, deduplicação, idempotência da carga, indicadores conferidos contra uma massa de valores calculados manualmente, a API HTTP ponta a ponta, a CLI, o gerador de dados e o agendador.

O script `scripts/conferencia.py` recalcula os indicadores diretamente das tabelas com SQL independente e compara com as respostas da API — útil como verificação após um deploy.

## Decisões técnicas

- **Biblioteca padrão apenas**: o servidor HTTP usa `http.server`, o banco usa `sqlite3` e o frontend é HTML/CSS/JavaScript sem build. Isso mantém o projeto executável em qualquer ambiente com Python, sem etapa de instalação de dependências.
- **Centavos inteiros**: toda a aritmética monetária é feita em inteiros; a conversão de textos como `R$ 1.234,56` usa `Decimal`.
- **Quarentena em vez de descarte**: registros inválidos são preservados com o conteúdo original e o motivo, permitindo auditoria e reprocessamento após correção na origem.
- **Idempotência por upsert**: a chave natural de cada entidade é a chave primária da tabela dimensional; reexecuções atualizam registros existentes e relatam inseridos versus atualizados.
- **Referências validadas após as dimensões**: pedidos só são aceitos se cliente e produto existirem (no lote ou no banco); pagamentos exigem o pedido correspondente. A cascata de rejeições aparece no relatório de qualidade, o que torna problemas de origem visíveis.
- **Logs estruturados em JSON**: cada evento do pipeline é uma linha JSON com contexto (fonte, contagens, motivos), adequada para coleta por ferramentas de observabilidade.

## Limitações

- O agendador é um laço simples no processo: não há persistência de agenda nem execução distribuída. Para produção, o comando `executar` pode ser chamado por cron do sistema ou por um orquestrador.
- A API não possui autenticação; ela foi desenhada para uso local e demonstração. Em produção, deve ficar atrás de um proxy com autenticação e TLS.
- O suporte a PostgreSQL depende de driver instalado (`pip install "pipeline-dados[postgres]"`) e não foi exercitado contra um servidor real neste ambiente; o caminho exercitado e testado é o SQLite.
- A deduplicação considera a chave natural informada pela origem. Registros sem identificador estável na origem exigiriam uma estratégia adicional de correspondência.
- O Dockerfile é fornecido e revisado, mas o build da imagem não foi executado no ambiente de desenvolvimento deste projeto (Docker indisponível); os comandos equivalentes foram executados diretamente.
