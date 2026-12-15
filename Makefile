# Atajos. En Windows sin make, ejecutar las órdenes equivalentes a mano.
PY ?= .venv/bin/python
DATOS ?= ../cimiento-datos

.PHONY: instalar bloquear lint formato test captura docker-test

instalar:
	python -m venv .venv
	$(PY) -m pip install --require-hashes -r requirements/dev.lock
	$(PY) -m pip install --no-deps --no-build-isolation -e .

bloquear:
	uv pip compile pyproject.toml --extra build --generate-hashes --python-version 3.13 --universal -o requirements/captura.lock
	uv pip compile pyproject.toml --extra dev --extra build --generate-hashes --python-version 3.13 --universal -o requirements/dev.lock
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
