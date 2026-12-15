# Atajos. En Windows sin make, ejecutar las órdenes equivalentes a mano.
PY ?= .venv/bin/python
DATOS ?= ../cimiento-datos

.PHONY: instalar lint formato test captura docker-test

instalar:
	python -m venv .venv
	$(PY) -m pip install -e ".[dev]"
	$(PY) -m pre_commit install

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

formato:
	$(PY) -m ruff format .

test:
	$(PY) -m pytest

captura:
	$(PY) -m cimiento capturar --datos $(DATOS)

docker-test:
	docker compose run --rm test
