# Atajos. Sin make, ejecutar las órdenes equivalentes a mano; la demo es `python scripts/demo.py`.
PY ?= .venv/bin/python
DATOS ?= ../collacion-datos
# Salida de dbt, fuera del repo: se puede borrar y regenerar desde el bronce.
PLATA ?= $(DATOS)/.staging/plata.duckdb
DEMO ?= /tmp/collacion-demo
ORO ?= ../oro
DBT = $(dir $(PY))dbt build --project-dir dbt --profiles-dir dbt

.PHONY: instalar bloquear lint formato test captura plata plata-demo oro oro-demo demo docker-test

instalar:
	python -m venv .venv
	$(PY) -m pip install --require-hashes -r requirements/dev.lock
	$(PY) -m pip install --no-deps --no-build-isolation -e .
	$(PY) -m pre_commit install

bloquear:
	uv pip compile pyproject.toml --extra build --generate-hashes --python-version 3.13 --universal -o requirements/captura.lock
	uv pip compile pyproject.toml --extra modelado --extra build -c requirements/dev.lock --generate-hashes --python-version 3.13 --universal -o requirements/modelado.lock
	uv pip compile pyproject.toml --extra dev --extra modelado --extra build --generate-hashes --python-version 3.13 --universal -o requirements/dev.lock

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

formato:
	$(PY) -m ruff format .

test:
	$(PY) -m pytest -n auto

captura:
	$(PY) -m collacion capturar --datos $(DATOS)

plata:
	mkdir -p $(dir $(PLATA))
	COLLACION_DATOS=$(abspath $(DATOS)) COLLACION_PLATA=$(abspath $(PLATA)) $(DBT)

# dbt build sobre un repo de datos sintético (ningún dato real).
plata-demo:
	rm -rf $(DEMO)
	$(PY) -m tests.sinteticos $(DEMO)/datos
	COLLACION_DATOS=$(abspath $(DEMO))/datos COLLACION_PLATA=$(abspath $(DEMO))/plata.duckdb $(DBT)

# JSON publicables. Conserva los anteriores si falla algo.
oro:
	$(PY) -m collacion exportar-oro --datos $(DATOS) --salida $(ORO)

oro-demo:
	rm -rf $(DEMO)
	$(PY) -m tests.sinteticos --oro $(DEMO)/datos
	$(PY) -m collacion exportar-oro --datos $(DEMO)/datos --salida $(DEMO)/oro

# Todo el recorrido con datos sintéticos, web incluida. Crea su propio entorno en .demo/.
demo:
	python3 scripts/demo.py

docker-test:
	docker compose run --rm test
