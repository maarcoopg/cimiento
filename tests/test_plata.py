"""Capa plata (dbt) sobre la historia sintética de `tests/sinteticos.py`, con resultados explícitos."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from collacion.almacen import Almacen, ruta_relativa
from collacion.captura import cargar_config, liberar_cuarentena
from tests.sinteticos import CASOS, OBSERVADOS, codigo, construir, dia, ejecutar_dia, filas_del_dia, sustituir

RAIZ = Path(__file__).resolve().parents[1]
CASO = {codigo(c): c for c in CASOS}
TABLAS = (
    "observaciones",
    "dias_captura",
    "stg_openrta",
    "asignacion_barrio",
    "presencias",
    "dim_alojamiento_generacion",
    "dim_alojamiento_version",
    "eventos_alojamiento",
    "estado_actual",
)


def dbt(datos: Path, salida: Path, *args: str) -> subprocess.CompletedProcess:
    """`dbt build` con todo lo que escribe (base, SQL compilado y registros) dentro de `salida`."""
    salida.mkdir(parents=True, exist_ok=True)
    env = os.environ | {
        "COLLACION_DATOS": str(datos),
        "COLLACION_PLATA": str(salida / "plata.duckdb"),
        "DBT_TARGET_PATH": str(salida / "target"),
        "DBT_LOG_PATH": str(salida / "logs"),
        "DO_NOT_TRACK": "1",
        "PYTHONUTF8": "1",
    }
    if (datos.parent / "carto").is_dir():  # cartografía sintética de la prueba, en vez de la del repo
        env["COLLACION_CARTOGRAFIA"] = str(datos.parent / "carto")
    orden = [sys.executable, "-m", "dbt.cli.main", "--no-use-colors", "build", "--project-dir", "dbt"]
    return subprocess.run(
        [*orden, "--profiles-dir", "dbt", *args], cwd=RAIZ, env=env, capture_output=True, encoding="utf-8"
    )


def construir_plata(datos: Path, salida: Path, *args: str) -> Path:
    r = dbt(datos, salida, *args)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
    return salida


def consulta(salida: Path, sql: str) -> list[tuple]:
    with duckdb.connect(str(salida / "plata.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()


def fallidos(salida: Path) -> set[str]:
    resultados = json.loads((salida / "target" / "run_results.json").read_text(encoding="utf-8"))["results"]
    return {r["unique_id"].split(".")[2] for r in resultados if r["status"] in ("fail", "error")}


@pytest.fixture(scope="module")
def datos_sinteticos(tmp_path_factory) -> Path:
    return construir(tmp_path_factory.mktemp("datos"))


@pytest.fixture(scope="module")
def plata(datos_sinteticos, tmp_path_factory) -> Path:
    return construir_plata(datos_sinteticos, tmp_path_factory.mktemp("plata"))


# ---- observación efectiva por fecha ----------------------------------------------------------


def test_observacion_efectiva_por_fecha(plata):
    filas = consulta(plata, "select n, fecha, captura, origen, es_sustitucion from observaciones order by n")
    # (día observado, día y rev de la captura que cuenta, origen, sustitución explícita)
    esperado = [
        (1, 1, 0, "captura", False),
        (2, 1, 0, "sin_cambios", False),
        (3, 3, 0, "captura", False),
        (7, 7, 0, "captura", False),
        (8, 8, 0, "captura", False),  # hay rev 1 el mismo día: no cuenta
        (9, 9, 1, "captura", True),  # la rev 1 sustituye a la 0 con un registro explícito
        (10, 9, 1, "sin_cambios", False),  # aceptado antes que la revisión nueva de ese día
        (11, 11, 0, "captura", False),
        (12, 12, 0, "captura", False),
        (13, 12, 0, "sin_cambios", False),
    ]
    assert filas == [
        (n, dia(d), ruta_relativa("bronze", str(dia(dc)), rev).as_posix(), origen, sust)
        for n, (d, dc, rev, origen, sust) in enumerate(esperado, start=1)
    ]


def test_dias_desconocidos_con_motivo(plata):
    filas = consulta(plata, "select fecha, es_observado, motivo_desconocido from dias_captura order by fecha")
    motivos = {4: "cuarentena", 5: "error", 6: "sin_ejecucion"}
    assert filas == [(dia(d), d in OBSERVADOS, motivos.get(d)) for d in range(1, 14)]


def test_python_y_dbt_aplican_el_mismo_criterio(plata, datos_sinteticos):
    capturas = [
        ruta_relativa(c.zona, c.fecha, c.rev).as_posix() for c in Almacen(datos_sinteticos).observaciones_efectivas(99)
    ]
    assert capturas == [f[0] for f in consulta(plata, "select captura from observaciones order by n")]


# ---- versiones SCD2 --------------------------------------------------------------------------

# caso -> [(generación, desde, hasta, cierre, plazas, días desconocidos dentro, ausencias transitorias dentro)]
ABIERTA_DESDE_EL_INICIO = [(1, 1, None, "abierta", 4, 3, 0)]
VERSIONES = {
    "estable": ABIERTA_DESDE_EL_INICIO,
    "baja": [(1, 1, 7, "baja_inferida", 4, 3, 0)],
    "transitoria": [(1, 1, None, "abierta", 4, 3, 2)],
    "retorno": [(1, 1, 3, "baja_inferida", 4, 0, 0), (2, 9, None, "abierta", 4, 0, 0)],
    "ambigua_fecha": [(1, 1, 3, "baja_inferida", 4, 0, 0), (2, 9, None, "abierta", 4, 0, 0)],
    "ambigua_municipio": [(1, 1, 3, "baja_inferida", 4, 0, 0), (2, 9, None, "abierta", 4, 0, 0)],
    "cambio": [(1, 1, 7, "cambio", 4, 3, 0), (1, 7, None, "abierta", 6, 0, 0)],
    "vuelve_al_valor": [
        (1, 1, 8, "cambio", 4, 3, 0),
        (1, 8, 11, "cambio", 8, 0, 0),
        (1, 11, None, "abierta", 4, 0, 0),
    ],
    "alta": [(1, 7, None, "abierta", 4, 0, 0)],
    "provisional": ABIERTA_DESDE_EL_INICIO,
    # Ausente los días 3 y 7 con tres días desconocidos en medio: dos ausencias, no cinco.
    "hueco_invalido": [(1, 1, None, "abierta", 4, 3, 2)],
    "correccion": ABIERTA_DESDE_EL_INICIO,
    "sustitucion": ABIERTA_DESDE_EL_INICIO,
    "segunda_del_dia": ABIERTA_DESDE_EL_INICIO,
    "transitoria_con_cambio": [(1, 1, 8, "cambio", 4, 3, 1), (1, 8, None, "abierta", 5, 0, 0)],
    "baja_al_limite": [(1, 1, 11, "baja_inferida", 4, 3, 0)],
    "registro_corregido": ABIERTA_DESDE_EL_INICIO,
    "etiqueta": ABIERTA_DESDE_EL_INICIO,
    "muda_barrio": [(1, 1, 8, "cambio", 4, 3, 0), (1, 8, None, "abierta", 4, 0, 0)],
    "muda_dentro": ABIERTA_DESDE_EL_INICIO,
    "hotel_sin_coordenada": ABIERTA_DESDE_EL_INICIO,
}


@pytest.mark.parametrize("caso", CASOS)
def test_versiones(plata, caso):
    filas = consulta(
        plata,
        f"""select generacion, day(desde), day(hasta), estado_cierre, plazas, dias_desconocidos_dentro,
                   ausencias_transitorias_dentro
            from dim_alojamiento_version where codigo = '{codigo(caso)}' order by generacion, num_version""",
    )
    assert filas == VERSIONES[caso]


def test_barrio_por_version(plata):
    filas = consulta(
        plata,
        "select codigo, generacion, num_version, barrio_id, version_cartografia from dim_alojamiento_version",
    )
    vigente = cargar_config()["barrios"]["version"]
    esperado = {
        ("muda_barrio", 1, 2): ("06-triana-este", vigente),
        ("hotel_sin_coordenada", 1, 1): (None, None),
        ("ambigua_municipio", 2, 1): (None, None),  # reaparece en otro municipio
    }
    for caso, gen, num, barrio, version in ((CASO[f[0]], *f[1:]) for f in filas):
        assert (barrio, version) == esperado.get((caso, gen, num), ("01-santa-cruz", vigente)), (caso, gen, num)


# ---- generaciones, eventos y estado ----------------------------------------------------------


def test_eventos(plata):
    filas = consulta(
        plata, "select codigo, generacion, tipo, day(fecha), day(fecha_deteccion) from eventos_alojamiento"
    )
    assert {(CASO[f[0]], *f[1:]) for f in filas} == {
        ("alta", 1, "alta_observada", 7, 7),
        ("baja", 1, "baja_inferida", 7, 9),
        ("retorno", 1, "baja_inferida", 3, 8),
        ("retorno", 2, "reaparicion", 9, 9),
        ("ambigua_fecha", 1, "baja_inferida", 3, 8),
        ("ambigua_fecha", 2, "reaparicion", 9, 9),
        ("ambigua_fecha", 2, "identidad_ambigua", 9, 9),
        ("ambigua_municipio", 1, "baja_inferida", 3, 8),
        ("ambigua_municipio", 2, "reaparicion", 9, 9),
        ("ambigua_municipio", 2, "identidad_ambigua", 9, 9),
        ("cambio", 1, "cambio", 7, 7),
        ("vuelve_al_valor", 1, "cambio", 8, 8),
        ("vuelve_al_valor", 1, "cambio", 11, 11),
        ("transitoria_con_cambio", 1, "cambio", 8, 8),
        ("baja_al_limite", 1, "baja_inferida", 11, 13),
        ("muda_barrio", 1, "cambio", 8, 8),
    }
    assert len(filas) == 16


def test_carga_inicial_no_es_alta(plata):
    filas = consulta(plata, "select codigo from dim_alojamiento_generacion where es_carga_inicial")
    assert {CASO[f[0]] for f in filas} == set(CASOS) - {"alta"}


def test_estado_actual(plata):
    filas = consulta(
        plata,
        """select codigo, generacion, estado, day(ultima_presencia), day(primera_ausencia_valida),
                  id_version is not null, identidad_ambigua
           from estado_actual""",
    )
    distintos = {
        "baja": (1, "baja_inferida", 3, 7, False, False),
        "baja_al_limite": (1, "baja_inferida", 10, 11, False, False),
        "provisional": (1, "ausente_provisional", 11, 12, True, False),
        "retorno": (2, "presente", 13, None, True, False),
        "ambigua_fecha": (2, "presente", 13, None, True, True),
        "ambigua_municipio": (2, "presente", 13, None, True, True),
    }
    presente = (1, "presente", 13, None, True, False)
    assert {CASO[f[0]]: f[1:] for f in filas} == {c: distintos.get(c, presente) for c in CASOS}


def test_cambio_de_inscripcion_sin_baja_se_avisa(plata):
    filas = consulta(plata, "select codigo, day(fecha) from presencias where cambia_registro_sin_baja")
    assert filas == [(codigo("registro_corregido"), 9)]


# ---- reconstrucción --------------------------------------------------------------------------


def test_reconstruccion_identica(plata, datos_sinteticos, tmp_path):
    otra = construir_plata(datos_sinteticos, tmp_path / "otra", "--threads", "1")
    for tabla in TABLAS:
        sql = f"select * from {tabla} order by all"
        assert consulta(plata, sql) == consulta(otra, sql), tabla


def test_claves_estables_al_crecer_la_historia(plata, tmp_path):
    antes = construir_plata(construir(tmp_path / "datos", hasta=12), tmp_path / "plata")
    sql = "select id_version, codigo, generacion, desde from dim_alojamiento_version"
    assert set(consulta(antes, sql)) <= set(consulta(plata, sql))
    # El día 12 la baja aún no se podía inferir: mismo id, versión abierta.
    estado = f"select estado from estado_actual where codigo = '{codigo('baja_al_limite')}'"
    assert consulta(antes, estado) == [("ausente_provisional",)]


# ---- parámetros, cuarentena liberada y fallos -------------------------------------------------


def test_parametros_configurables(datos_sinteticos, tmp_path):
    salida = construir_plata(datos_sinteticos, tmp_path, "--vars", "{n_ausencias: 2, gracia: 1}")
    filas = consulta(salida, f"select generacion, estado from estado_actual where codigo = '{codigo('transitoria')}'")
    assert filas == [(2, "presente")]


def test_parametros_incoherentes_fallan(datos_sinteticos, tmp_path):
    r = dbt(datos_sinteticos, tmp_path, "--vars", "{n_ausencias: 5}")
    assert r.returncode != 0 and "n_ausencias = gracia + 1" in r.stdout


def test_cuarentena_liberada_cuenta_desde_su_liberacion(tmp_path):
    datos = construir(tmp_path / "datos", hasta=7)
    r = liberar_cuarentena(datos, str(dia(4)), 0, "cambio real", ahora=dt.datetime(2026, 1, 8, 9, tzinfo=dt.UTC))
    assert r["estado"] == "liberada"
    salida = construir_plata(datos, tmp_path / "plata")
    assert [f[0].day for f in consulta(salida, "select fecha from observaciones order by n")] == [1, 2, 3, 4, 7]


def test_liberacion_posterior_no_desplaza_a_la_aceptada(tmp_path):
    """Cuarentena a las 14, revisión válida a las 18 y liberación días después: cuenta la de las 18."""
    datos = construir(tmp_path / "datos", hasta=4)
    assert ejecutar_dia(datos, 4, 18, filas_del_dia(4))["rev"] == 1
    r = liberar_cuarentena(datos, str(dia(4)), 0, "cambio real", ahora=dt.datetime(2026, 1, 8, 9, tzinfo=dt.UTC))
    assert (r["estado"], r["rev"]) == ("liberada", 2)
    aceptada = ruta_relativa("bronze", str(dia(4)), 1).as_posix()
    salida = construir_plata(datos, tmp_path / "plata")
    assert consulta(salida, "select captura, es_sustitucion from observaciones where day(fecha) = 4") == [
        (aceptada, False)
    ]
    ultima = Almacen(datos).observaciones_efectivas(1)[0]
    assert (ultima.fecha, ultima.rev) == (str(dia(4)), 1)


def test_dias_desconocidos_finales_cuentan_en_versiones_abiertas(tmp_path):
    datos = tmp_path / "datos"
    datos.mkdir()
    assert ejecutar_dia(datos, 1, 14, filas_del_dia(1))["estado"] == "ok"
    for n in (2, 3):
        assert ejecutar_dia(datos, n, 14, None)["estado"] == "error"
    salida = construir_plata(datos, tmp_path / "plata")
    sql = "select distinct estado_cierre, dias_desconocidos_dentro from dim_alojamiento_version"
    assert consulta(salida, sql) == [("abierta", 2)]


def test_captura_efectiva_vacia_no_pasa(tmp_path):
    """Un Parquet con 0 filas y hash coherente, pero con filas en su manifiesto, hace fallar el build."""
    datos = construir(tmp_path / "datos", hasta=3)
    ruta = Almacen(datos).capturas("bronze")[-1].ruta
    parquet, vacio = ruta / "openrta.parquet", tmp_path / "vacio.parquet"
    duckdb.execute(
        f"copy (from read_parquet('{parquet.as_posix()}', hive_partitioning = false) limit 0) "
        f"to '{vacio.as_posix()}' (format parquet)"
    )
    parquet.write_bytes(vacio.read_bytes())
    manifiesto = json.loads((ruta / "manifest.json").read_text(encoding="utf-8"))
    assert manifiesto["ficheros"]["openrta.parquet"]["filas"] > 0
    manifiesto["ficheros"]["openrta.parquet"]["sha256"] = hashlib.sha256(parquet.read_bytes()).hexdigest()
    (ruta / "manifest.json").write_text(json.dumps(manifiesto), encoding="utf-8")
    assert dbt(datos, tmp_path / "plata").returncode != 0
    # La asignación de barrio de esa captura también deja de cuadrar.
    assert fallidos(tmp_path / "plata") == {"filas_segun_manifiesto", "asignacion_completa", "cobertura_barrios_vut"}


def test_fallos_bloquean_y_no_muestran_codigos(tmp_path):
    """Un Parquet alterado o un «supersede» sin revisión paran el build sin filtrar filas."""
    datos = construir(tmp_path / "datos", hasta=3)
    capturas = Almacen(datos).capturas("bronze")
    # Contenido válido pero de otra captura: solo lo detecta el hash del manifiesto.
    (capturas[1].ruta / "openrta.parquet").write_bytes((capturas[0].ruta / "openrta.parquet").read_bytes())
    sustituir(datos, 3, 7)
    r = dbt(datos, tmp_path / "plata")
    assert r.returncode != 0
    assert {"bronce_integro", "supersede_con_revision_valida"} <= fallidos(tmp_path / "plata")
    assert consulta(tmp_path / "plata", "select count(*) from duckdb_tables() where table_name like 'dim_%'") == [(0,)]
    sin_codigos(r, tmp_path / "plata")


def test_salida_y_registros_sin_codigos(datos_sinteticos, tmp_path):
    sin_codigos(dbt(datos_sinteticos, tmp_path), tmp_path)


def sin_codigos(r: subprocess.CompletedProcess, salida: Path) -> None:
    textos = {"stdout": r.stdout, "stderr": r.stderr} | {
        str(p.relative_to(salida)): p.read_text(encoding="utf-8", errors="replace")
        for carpeta in ("target", "logs")
        for p in (salida / carpeta).rglob("*")
        if p.is_file()
    }
    assert any("logs" in k for k in textos) and any("run_results" in k for k in textos)
    assert [k for k, t in textos.items() if "VUT/XX" in t] == []
