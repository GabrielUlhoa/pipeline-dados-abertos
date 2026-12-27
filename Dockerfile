FROM python:3.12.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1 \
    ANP_RAIZ=/app ANP_DADOS=/app/data HOME=/tmp

WORKDIR /app

COPY requirements.txt ./
RUN pip install --root-user-action=ignore -r requirements.txt

COPY pyproject.toml ./
COPY src ./src
RUN pip install --root-user-action=ignore --no-deps .

COPY dbt ./dbt
COPY consultas ./consultas
COPY sample_data ./sample_data

# data/ é montada em tempo de execução e pertence ao usuário do host.
RUN mkdir data && chown 1000:1000 data
USER 1000:1000

ENTRYPOINT ["anp-pipeline"]
