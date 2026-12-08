FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY web ./web
COPY dados ./dados

RUN pip install --no-cache-dir . \
    && mkdir -p /app/dados \
    && python -m pipeline_dados executar --entrada dados/exemplo --banco dados/pipeline.db

ENV PIPELINE_BANCO=dados/pipeline.db
ENV PIPELINE_PORTA=8000

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/saude', timeout=4)" || exit 1

CMD ["python", "-m", "pipeline_dados", "servir", "--host", "0.0.0.0", "--porta", "8000"]
