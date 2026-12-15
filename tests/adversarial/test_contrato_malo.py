"""F3: columnas, tipos, filas rotas, duplicados, SRID y coordenadas basura."""

from __future__ import annotations

import pytest

from tests.adversarial.util import base_buena, dia, ejecutar, n_bronce
from tests.conftest import generar_filas

REQUERIDAS = ["id", "registration_code", "object_type_id", "municipality_id", "srid", "registration_date"]


def malo(datos, filas, con_historia=True):
    if con_historia:
        base_buena(datos)
        antes = n_bronce(datos)
        r = ejecutar(datos, filas, dia(1))
    else:
        antes = 0
        r = ejecutar(datos, filas, dia(0))
    assert n_bronce(datos) == antes, f"se promovió a bronce: {r['estado']} {r['motivos']}"
    return r


# ---- columnas -----------------------------------------------------------------------------------


@pytest.mark.parametrize("col", [*REQUERIDAS, "coord_x", "coord_y"])
@pytest.mark.parametrize("historia", [True, False])
def test_columna_renombrada(datos, col, historia):
    filas = generar_filas()
    for f in filas:
        f[col + "_v2"] = f.pop(col)
    r = malo(datos, filas, historia)
    assert r["estado"] in ("cuarentena", "error") and r["motivos"]
    assert any(col in m for m in r["motivos"]), r["motivos"]


@pytest.mark.parametrize("col", [*REQUERIDAS, "coord_x", "coord_y", "ind_pub_open_rta", "group"])
def test_columna_ausente(datos, col):
    filas = generar_filas()
    for f in filas:
        del f[col]
    r = malo(datos, filas)
    assert r["estado"] in ("cuarentena", "error") and any(col in m for m in r["motivos"])


def test_columna_ausente_solo_en_algunas_filas_es_nulo_no_ausente(datos):
    """Si falta en parte de las filas la columna sigue existiendo: las no nulables fallan por nulos."""
    filas = generar_filas()
    for f in filas[:10]:
        del f["registration_date"]
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("registration_date" in m for m in r["motivos"])


def test_columna_extra_no_clasificada_avisa_pero_no_se_copia(datos):
    filas = generar_filas()
    for f in filas:
        f["columna_nueva"] = "PII-ficticia"
        f["otra_cosa_personal"] = f["email"]
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    assert any("columna_nueva" in a for a in r["avisos"])
    import duckdb

    ruta = (datos / r["ruta"] / "openrta.parquet").as_posix()
    cols = {x[0] for x in duckdb.sql(f"describe select * from read_parquet('{ruta}')").fetchall()}
    assert "columna_nueva" not in cols and "otra_cosa_personal" not in cols


def test_nombre_de_columna_con_pii_no_se_copia_al_aviso(datos):
    filas = generar_filas()
    for f in filas:
        f["titular.ficticio@example.com"] = "x"
        f["600111222"] = "y"
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    assert any("nombres no imprimibles" in a for a in r["avisos"])


def test_columna_de_la_lista_blanca_con_nombre_sutilmente_distinto(datos):
    """`Municipality_id` (mayúscula) no es `municipality_id`: no se acepta como equivalente."""
    filas = generar_filas()
    for f in filas:
        f["Municipality_id"] = f.pop("municipality_id")
    r = malo(datos, filas)
    assert any("municipality_id" in m for m in r["motivos"])


# ---- tipos --------------------------------------------------------------------------------------

CAMBIOS_TIPO = {
    "id_a_texto": ("id", lambda v: str(v)),
    "codigo_a_entero": ("registration_code", lambda v: 12345),
    "tipo_objeto_a_texto": ("object_type_id", lambda v: str(v)),
    "municipio_a_texto": ("municipality_id", lambda v: str(v)),
    "plazas_a_texto": ("tot_gen_places", lambda v: str(v)),
    "fecha_a_entero": ("registration_date", lambda v: 20200115),
    "srid_a_entero": ("srid", lambda v: 25830),
    "coord_a_numero_json": ("coord_x", lambda v: 235000.5),
    "provincia_a_texto": ("province_id", lambda v: "11"),
}


@pytest.mark.parametrize("nombre", sorted(CAMBIOS_TIPO))
def test_tipo_cambiado_en_todas_las_filas(datos, nombre):
    col, fn = CAMBIOS_TIPO[nombre]
    filas = generar_filas()
    for f in filas:
        f[col] = fn(f[col])
    r = malo(datos, filas)
    assert r["estado"] in ("cuarentena", "error") and r["motivos"]


@pytest.mark.parametrize("col", ["id", "municipality_id", "object_type_id", "tot_gen_places"])
def test_texto_no_numerico_en_una_sola_fila_de_columna_entera(datos, col):
    filas = generar_filas()
    filas[7][col] = "n/d"
    r = malo(datos, filas)
    assert r["estado"] in ("cuarentena", "error") and r["motivos"]


@pytest.mark.parametrize("col", ["id", "municipality_id", "object_type_id"])
def test_entero_escrito_como_texto_en_una_fila_se_convierte_sin_perder_el_valor(datos, col):
    """Control: «900007» como texto es el mismo dato; DuckDB lo unifica y el valor no cambia."""
    import duckdb

    filas = generar_filas()
    filas[7][col] = str(filas[7][col])
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    ruta = (datos / r["ruta"] / "openrta.parquet").as_posix()
    tipo = {x[0]: x[1] for x in duckdb.sql(f"describe select * from read_parquet('{ruta}')").fetchall()}[col]
    assert tipo == "BIGINT"


def test_un_valor_no_numerico_en_columna_entera(datos):
    filas = generar_filas()
    filas[3]["object_type_id"] = "sin-tipo"
    r = malo(datos, filas)
    assert r["motivos"]


# ---- filas rotas --------------------------------------------------------------------------------

FILAS_ROTAS = {
    "fecha_basura": ("registration_date", "no-es-fecha"),
    "fecha_imposible": ("registration_date", "20201399"),
    "fecha_corta": ("registration_date", "2020"),
    "fecha_nula": ("registration_date", None),
    "id_nulo": ("id", None),
    "codigo_nulo": ("registration_code", None),
    "tipo_objeto_nulo": ("object_type_id", None),
    "etiqueta_tipo_nula": ("objects_type_id", None),
    "publicado_nulo": ("ind_pub_open_rta", None),
    "fecha_actividad_basura": ("activity_start_date", "ayer"),
}


@pytest.mark.parametrize("nombre", sorted(FILAS_ROTAS))
def test_una_fila_rota_basta_para_cuarentena(datos, nombre):
    col, valor = FILAS_ROTAS[nombre]
    filas = generar_filas()
    filas[11][col] = valor
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any(col in m for m in r["motivos"]), r["motivos"]


def test_fila_que_no_es_objeto(datos):
    filas = generar_filas()
    filas.insert(5, "esto no es una fila")
    r = malo(datos, filas)
    assert r["estado"] in ("error", "cuarentena")


def test_fila_vacia_dentro_del_array_se_descarta_sin_contaminar_bronce(datos):
    """Un `{}` no es de Sevilla (province_id nulo): queda fuera del filtro, no entra como fila."""
    filas = generar_filas()
    filas.insert(5, {})
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok" and r["filas_bronce"] == 198


def test_fila_de_sevilla_casi_vacia(datos):
    filas = generar_filas()
    filas.insert(5, {"province_id": 11})
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("nulos" in m for m in r["motivos"])


# ---- duplicados ---------------------------------------------------------------------------------

VARIANTES_DUP = {
    "identico": lambda c: c,
    "minusculas": lambda c: c.lower(),
    "mezcla_de_mayusculas": lambda c: c.title(),
    "espacio_al_final": lambda c: c + " ",
    "espacio_al_principio": lambda c: " " + c,
}


@pytest.mark.parametrize("variante", sorted(VARIANTES_DUP))
def test_codigo_duplicado(datos, variante):
    filas = generar_filas()
    filas[20]["registration_code"] = VARIANTES_DUP[variante](filas[3]["registration_code"])
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("duplicados" in m for m in r["motivos"])
    assert "VUT/XX/" not in " ".join(r["motivos"])


def test_codigo_duplicado_sin_historia(datos):
    filas = generar_filas()
    filas[20]["registration_code"] = filas[3]["registration_code"].lower()
    r = malo(datos, filas, con_historia=False)
    assert r["estado"] == "cuarentena"


@pytest.mark.parametrize(
    "espacio",
    ["\u00a0", "\t", "\n", "\u200b", "\r\n", "\ufeff", "\u2060", "\u3000", "\u2028", "\x00"],
    ids=[
        "nbsp",
        "tab",
        "salto_de_linea",
        "ancho_cero",
        "crlf",
        "bom",
        "word_joiner",
        "ideografico",
        "sep_linea",
        "nul",
    ],
)
def test_codigo_duplicado_con_espacios_raros(datos, espacio):
    """Mismo código con un blanco que no es ' ': para un humano es el mismo registro."""
    filas = generar_filas()
    filas[20]["registration_code"] = filas[3]["registration_code"] + espacio
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena"


@pytest.mark.parametrize("espacio", [" ", "\t", "\u200b"], ids=["espacio", "tab", "ancho_cero"])
def test_codigo_duplicado_con_invisible_en_medio(datos, espacio):
    filas = generar_filas()
    filas[20]["registration_code"] = filas[3]["registration_code"].replace("/", "/" + espacio, 1)
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("duplicados" in m for m in r["motivos"])


@pytest.mark.parametrize("vacio", ["", " ", "\t\n", "\u200b"], ids=["vacio", "espacio", "controles", "ancho_cero"])
def test_codigo_en_blanco_es_nulo(datos, vacio):
    filas = generar_filas()
    filas[20]["registration_code"] = vacio
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("nulos en registration_code" in m for m in r["motivos"])


def test_codigo_se_guarda_normalizado_en_bronce_y_geo(datos, tmp_path):
    """Un código con invisibles que no choca con otro entra limpio, igual en los dos Parquet."""
    import subprocess

    import duckdb

    filas = generar_filas()
    limpio = filas[3]["registration_code"]
    filas[3]["registration_code"] = "\ufeff" + limpio.lower() + "\t\u200b "
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    geo = tmp_path / "geo.parquet"
    ruta_geo = "refs/heads/geo:geo/capture_date=2026-12-14/rev=00/geo.parquet"
    geo.write_bytes(subprocess.run(["git", "-C", str(datos), "show", ruta_geo], capture_output=True, check=True).stdout)
    esperados = {(f["registration_code"],) for f in generar_filas() if f["province_id"] == 11}
    for parquet in (datos / r["ruta"] / "openrta.parquet", geo):
        sql = f"select registration_code from read_parquet('{parquet.as_posix()}', hive_partitioning = false)"
        assert set(duckdb.sql(sql).fetchall()) == esperados


def test_muchos_duplicados_solo_se_cuentan(datos):
    filas = generar_filas()
    for i in range(10, 60):
        filas[i]["registration_code"] = filas[i - 10]["registration_code"]
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena"


# ---- SRID ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("srid", ["4326", "25829", "25831", "EPSG:25830", " 25830", "25830 ", "0", ""])
def test_srid_cambiado_en_una_fila(datos, srid):
    filas = generar_filas()
    filas[30]["srid"] = srid
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("srid" in m for m in r["motivos"])


def test_srid_cambiado_en_toda_la_fuente(datos):
    filas = generar_filas()
    for f in filas:
        f["srid"] = "4326"
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any("srid" in m for m in r["motivos"])


def test_srid_perdido_en_toda_la_fuente(datos):
    filas = generar_filas()
    for f in filas:
        f["srid"] = None
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena"


# ---- coordenadas basura -------------------------------------------------------------------------

BASURA = ["abc", "NaN", "inf", "-inf", "Infinity", "1e999", "", "-", "null", "0x10", "1.2.3", "235.001,5"]


@pytest.mark.parametrize("valor", BASURA)
def test_coordenadas_basura_en_toda_la_fuente_es_cuarentena(datos, valor):
    filas = generar_filas()
    for f in filas:
        f["coord_x"] = valor
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena" and any(m.startswith("geo:") for m in r["motivos"])


@pytest.mark.parametrize("valor", BASURA)
def test_coordenadas_basura_aisladas_llegan_a_geo_como_nulo(datos, tmp_path, valor):
    import subprocess

    import duckdb

    filas = generar_filas()
    filas[0]["coord_y"] = valor
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"  # una sola fila rota no justifica cuarentena...
    assert r["coordenadas"]["nulas"] >= 1  # ...pero queda como nula, nunca como número raro
    blob = subprocess.run(
        ["git", "-C", str(datos), "show", "refs/heads/geo:geo/capture_date=2026-12-14/rev=00/geo.parquet"],
        capture_output=True,
        check=True,
    ).stdout
    destino = tmp_path / "geo.parquet"
    destino.write_bytes(blob)
    ruta = destino.as_posix()
    fila = duckdb.sql(
        f"select coord_y from read_parquet('{ruta}') where registration_code = '{filas[0]['registration_code']}'"
    ).fetchall()
    assert fila == [(None,)]
    # ninguna coordenada de geo es NaN ni infinita
    malas = duckdb.sql(
        f"select count(*) from read_parquet('{ruta}') where not isfinite(coord_x) or not isfinite(coord_y)"
    ).fetchall()
    assert malas == [(0,)]


def test_coordenadas_con_texto_pegado(datos):
    filas = generar_filas()
    for f in filas:
        f["coord_x"] = "235001,5 m"
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena"


@pytest.mark.parametrize(
    "x,y", [("-5,98", "37,38"), ("4142000,25", "235001,5"), ("0", "0"), ("-235001,5", "4142000,25")], ids=str
)
def test_todas_las_coordenadas_fuera_de_rango(datos, x, y):
    filas = generar_filas()
    for f in filas:
        f["coord_x"], f["coord_y"] = x, y
    r = malo(datos, filas)
    assert r["estado"] == "cuarentena"


# ---- umbral de coordenadas no usables (nulas + fuera de rango + sin SRID) -------------------------

INUTILIZAR = {
    "nula": {"coord_x": None},
    "no_convertible": {"coord_y": "abc"},
    "no_finita": {"coord_x": "inf"},
    "fuera_de_rango": {"coord_x": "-5,98", "coord_y": "37,38"},
    "sin_srid": {"srid": None},
}


@pytest.mark.parametrize("motivo", [*sorted(INUTILIZAR), "mezcla"])
@pytest.mark.parametrize("n,estado", [(29, "ok"), (30, "cuarentena")])
def test_umbral_de_coordenadas_no_usables(datos, motivo, n, estado):
    """198 filas y máximo del 15 %: 29 (14,6 %) pasan; 30 (15,2 %) no, sea cual sea el motivo."""
    filas = generar_filas()
    motivos = sorted(INUTILIZAR)
    for i in range(n):
        filas[i] |= INUTILIZAR[motivos[i % len(motivos)] if motivo == "mezcla" else motivo]
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == estado, r["motivos"]
    assert r["coordenadas"]["no_usables"] == n


def test_sin_coordenadas_ni_srid_cuenta_una_vez(datos):
    """Como en la fuente real: las filas sin coordenadas tampoco traen SRID."""
    filas = generar_filas()
    for f in filas[:20]:
        f["coord_x"] = f["coord_y"] = f["srid"] = None
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    c = r["coordenadas"]
    assert (c["nulas"], c["sin_srid"], c["fuera_rango"], c["no_usables"]) == (20, 0, 0, 20)
