# Imagen única para pruebas locales y ejecución de la captura (versiones fijadas).
FROM python:3.13.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    COLLACION_RAIZ=/app

# git: la captura reconstruye la rama `geo` del repo de datos con órdenes de git.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 collacion

WORKDIR /app
COPY pyproject.toml README.md ./
COPY requirements ./requirements
RUN pip install --require-hashes -r requirements/dev.lock
COPY src ./src
RUN pip install --no-deps --no-build-isolation -e .
COPY contracts ./contracts
COPY config ./config
COPY cartografia ./cartografia
COPY dbt ./dbt
COPY scripts ./scripts
COPY datos-plantilla ./datos-plantilla
COPY publico-plantilla ./publico-plantilla
COPY .github/workflows ./.github/workflows
COPY tests ./tests

USER collacion
ENTRYPOINT ["python", "-m", "collacion"]
CMD ["--help"]
