"""Asignación a barrio (F5): geometría, estados, fallos, reparación y efecto en las versiones. Todo sintético."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import duckdb
import pytest
from shapely.geometry import box, mapping

from collacion import barrios, cartografia, fuente, geo
from collacion.almacen import Almacen, ruta_asignacion
from collacion.captura import asignar_barrios, cargar_config, liberar_cuarentena
from collacion.errores import ErrorCaptura
from tests.conftest import fila
from tests.sinteticos import dia, ejecutar_dia
from tests.test_plata import construir_plata, consulta, dbt, fallidos, sin_codigos

BASE = cargar_config()["barrios"]
# Dos barrios contiguos; la segunda cartografía parte el primero en dos.
A, B = box(235000, 4142000, 235100, 4142100), box(235100, 4142000, 235200, 4142100)
A1, A2 = box(235000, 4142000, 235050, 4142100), box(235050, 4142000, 235100, 4142100)
EN_A1, EN_A2, EN_B = ("235010,5", "4142050.5"), ("235090,5", "4142050.5"), ("235150,5", "4142050.5")


def capa(*zonas: tuple[str, object], crs: str = "EPSG:25830") -> dict:
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": crs}},
        "features": [
            {"properties": {"Barrio": n, "DISTRITO": 1, "DISTRITO_N": "Centro"}, "geometry": mapping(g)}
            for n, g in zonas
        ],
    }


def crear_cartografia(directorio: Path, *zonas, **cfg) -> dict:
    """Configuración `barrios` que apunta a una cartografía sintética recién creada."""
    cfg = BASE | {"directorio": str(directorio), "poligonos": len(zonas), "multiparte": []} | cfg
    return cfg | {"version": cartografia.guardar(capa(*zonas), cfg, {})["version_cartografia"]}


@pytest.fixture
def carto1(tmp_path) -> dict:
    return crear_cartografia(tmp_path / "carto", ("A", A), ("B", B))


@pytest.fixture
def carto2(tmp_path) -> dict:
    return crear_cartografia(tmp_path / "carto", ("A1", A1), ("A2", A2), ("B", B))


def filas(**coordenadas: tuple[str | None, str | None]) -> list[dict]:
    """Doce alojamientos de relleno en A1 (1-12), uno de otro municipio (13) y los casos pedidos (20...)."""
    res = [fila(i, 6372, "SEVILLA", 46, "Vivienda de uso turístico") for i in range(1, 13)]
    res.append(fila(13, 6400, "DOS HERMANAS", 46, "Vivienda de uso turístico"))
    for i, _ in enumerate(coordenadas, start=20):
        res.append(fila(i, 6372, "SEVILLA", 46, "Vivienda de uso turístico"))
    for f, (x, y) in zip(res[13:], coordenadas.values(), strict=True):
        f |= {"coord_x": x, "coord_y": y, "srid": "25830" if x else None}
    for f in res[:13]:
        f |= {"coord_x": EN_A1[0], "coord_y": EN_A1[1]}
    return res


def leer(datos: Path, n: int, version: str, rev: int = 0) -> dict[str, tuple]:
    ruta = datos / ruta_asignacion(str(dia(n)), rev, version) / "asignacion.parquet"
    sql = f"select * from read_parquet('{ruta.as_posix()}', hive_partitioning = false)"
    return {c: (b, e) for c, b, e in duckdb.execute(sql).fetchall()}


# ---- cartografía -----------------------------------------------------------------------------


def test_cartografia_versionada_es_valida_y_tiene_evidencia_de_licencia():
    cart = cartografia.cargar(BASE)
    assert len(cart.geometrias) == 110 and len(set(cart.barrio_ids)) == 109
    directorio = cartografia.directorio(BASE) / cart.version
    m = json.loads((directorio / "manifest.json").read_text(encoding="utf-8"))
    assert m["sha256"] == cart.sha256 and m["version_cartografia"] == cart.version
    assert m["licencia"] == "CC BY 4.0" and "Ayuntamiento de Sevilla" in m["atribucion"]
    assert m["url"].startswith("https://") and "outSR=25830" in m["url"] and m["descargada_utc"]
    licencia = json.loads((directorio / "licencia.json").read_text(encoding="utf-8"))
    assert "CC BY 4.0" in licencia["ficha"]["licenseInfo"]


def test_version_depende_del_contenido_y_no_del_orden():
    uno = cartografia.canonico(capa(("A", A), ("B", B)))
    assert uno == cartografia.canonico(capa(("B", B.reverse()), ("A", A)))
    assert cartografia.version_de(uno) != cartografia.version_de(cartografia.canonico(capa(("A", A1), ("B", B))))


@pytest.mark.parametrize(
    ("zonas", "cambios", "texto"),
    [
        ([("A", A)], {"poligonos": 2}, "1 polígonos en vez de 2"),
        ([("A", A), ("A", B)], {}, "varios polígonos"),
        ([("A", A), ("B", box(235050, 4142000, 235200, 4142100))], {}, "se solapan"),
        ([("A", box(-6, 37, -5, 38))], {}, "fuera del entorno"),
        ([("Peña", A), ("Pena", B)], {"multiparte": ["01-pena"]}, "comparten barrio_id"),
    ],
)
def test_cartografia_mala_se_rechaza(tmp_path, zonas, cambios, texto):
    with pytest.raises(ErrorCaptura, match=texto):
        crear_cartografia(tmp_path, *zonas, **cambios)
    assert not list(tmp_path.iterdir())


def test_cartografia_con_otro_crs_o_geometria_rota_se_rechaza():
    cfg = BASE | {"poligonos": 1, "multiparte": []}
    with pytest.raises(ErrorCaptura, match="sistema de referencia"):
        cartografia.canonico(capa(("A", A), crs="EPSG:3857"))
    x, y = 235000, 4142000
    lazo = {"type": "Polygon", "coordinates": [[(x, y), (x + 9, y + 9), (x + 9, y), (x, y + 9), (x, y)]]}
    rota = capa(("A", A))
    rota["features"][0]["geometry"] = lazo
    with pytest.raises(ErrorCaptura, match="no válidas"):
        cartografia.validar(cartografia.canonico(rota), cfg)


def test_cartografia_alterada_no_se_usa(carto1):
    ruta = Path(carto1["directorio"]) / carto1["version"] / "barrios.geojson"
    ruta.write_bytes(ruta.read_bytes().replace(b"Centro", b"Centra"))
    with pytest.raises(ErrorCaptura, match="no coincide con su hash"):
        cartografia.cargar(carto1)


# ---- punto en polígono -----------------------------------------------------------------------


def test_bordes_vertices_y_exterior(carto1):
    xs = [235050, 235100, 235100, 235000, 235200, 235200.001, 234999.999]
    ys = [4142050, 4142050, 4142000, 4142000, 4142100, 4142050, 4142050]
    res = barrios.barrios_de_puntos(cartografia.cargar(carto1), xs, ys)
    # El borde común (2.º y 3.º) toca los dos barrios: gana el barrio_id menor.
    assert res == (["01-a", "01-a", "01-a", "01-a", "01-b", None, None], 2)


def test_solape_no_depende_del_orden():
    zonas = [("01-a", box(0, 0, 10, 10)), ("01-b", box(5, 0, 15, 10)), ("01-c", box(6, 0, 7, 10))]
    for orden in (zonas, zonas[::-1], [zonas[1], zonas[2], zonas[0]]):
        ids, geoms = zip(*orden, strict=True)
        cart = cartografia.Cartografia("x", "x", 1, ids, geoms)
        assert barrios.barrios_de_puntos(cart, [6.5, 12], [5, 5]) == (["01-a", "01-b"], 1)


def test_sin_puntos(carto1):
    assert barrios.barrios_de_puntos(cartografia.cargar(carto1), [], []) == ([], 0)


# ---- asignación en la captura ----------------------------------------------------------------


def test_estados_de_la_asignacion(datos, carto1):
    fs = filas(
        b=EN_B, borde=("235100", "4142050"), nula=(None, None), lejos=("235900,5", "4142050.5"), rara=("900000", "1")
    )
    r = ejecutar_dia(datos, 1, 14, fs, carto1)
    assert r["estado"] == "ok" and r["barrios"]["estado"] == "ok"
    ultima = r["barrios"]["ultima"]
    assert ultima["filas"] == 17 and ultima["en_varios_barrios"] == 1
    assert ultima["estados"] == {
        "asignado": 14,
        "fuera_de_barrios": 1,
        "sin_coordenada": 1,
        "coordenada_no_usable": 1,
    }
    a = leer(datos, 1, carto1["version"])
    assert "VUT/XX/00013" not in a  # otro municipio: no se asigna
    assert [a[f"VUT/XX/{i:05d}"] for i in (1, 20, 21, 22, 23, 24)] == [
        ("01-a", "asignado"),
        ("01-b", "asignado"),
        ("01-a", "asignado"),
        (None, "sin_coordenada"),
        (None, "fuera_de_barrios"),
        (None, "coordenada_no_usable"),
    ]


def test_srid_ajeno_no_se_asigna(datos, carto1):
    fs = filas(b=EN_B)
    fs[-1]["srid"] = None
    ejecutar_dia(datos, 1, 14, fs, carto1)
    assert leer(datos, 1, carto1["version"])["VUT/XX/00020"] == (None, "coordenada_no_usable")


def test_sin_coordenadas_fuera_de_la_rama_geo(datos, carto1):
    r = ejecutar_dia(datos, 1, 14, filas(b=EN_B), carto1)
    textos = [json.dumps(r)] + [
        p.read_bytes().decode("latin-1") for p in datos.rglob("*") if p.is_file() and ".git" not in p.parts
    ]
    for valor in ("235150", "235010", "4142050"):
        assert not [t for t in textos if valor in t]
    for p in datos.rglob("*.parquet"):
        with duckdb.connect() as con:
            sql = f"describe select * from read_parquet('{p.as_posix()}', hive_partitioning = false)"
            columnas = {c[0]: c[1] for c in con.execute(sql).fetchall()}
        assert not {"coord_x", "coord_y", "x", "y", "distancia"} & set(columnas)
        assert "DOUBLE" not in columnas.values()
    m = json.loads(
        (datos / ruta_asignacion(str(dia(1)), 0, carto1["version"]) / "manifest.json").read_text(encoding="utf-8")
    )
    assert m["sha256"] and m["cartografia_sha256"] and "VUT/" not in json.dumps(m)


def test_no_recalcula_ni_sobrescribe(datos, carto1):
    ejecutar_dia(datos, 1, 14, filas(), carto1)
    d = datos / ruta_asignacion(str(dia(1)), 0, carto1["version"])
    antes = {p.name: p.read_bytes() for p in d.iterdir()}
    r = ejecutar_dia(datos, 2, 14, filas(), carto1)
    assert r["estado"] == "sin_cambios" and r["barrios"]["estado"] == "sin_cambios"
    assert {p.name: p.read_bytes() for p in d.iterdir()} == antes


def test_asignacion_reproducible_byte_a_byte(datos, carto1):
    ejecutar_dia(datos, 1, 14, filas(b=EN_B), carto1)
    d = datos / ruta_asignacion(str(dia(1)), 0, carto1["version"])
    antes = (d / "asignacion.parquet").read_bytes()
    shutil.rmtree(datos / "asignacion_barrio")
    r = asignar_barrios(datos, config=cargar_config() | {"barrios": carto1})  # ahora desde la rama geo
    assert r["estado"] == "ok" and (d / "asignacion.parquet").read_bytes() == antes


def test_fallo_no_afecta_a_la_captura_y_se_repara(datos, carto1):
    rota = carto1 | {"version": "f" * 16}
    r = ejecutar_dia(datos, 1, 14, filas(), rota)
    assert r["estado"] == "ok" and r["barrios"]["estado"] == "error"
    assert any("barrios: asignación incompleta" in a for a in r["avisos"])
    assert len(Almacen(datos).capturas("bronze")) == 1 and geo.entradas_rama(datos) == [(str(dia(1)), 0)]
    assert not (datos / "asignacion_barrio").exists()
    # Aunque la captura del día siguiente falle, la asignación pendiente se repara.
    r = ejecutar_dia(datos, 2, 14, None, carto1)
    assert r["estado"] == "error" and r["barrios"]["calculadas"] == 1
    assert len(leer(datos, 1, carto1["version"])) == 12


def test_fallo_a_medias_no_deja_restos(datos, carto1, monkeypatch):
    original = Almacen._escribir_manifiesto

    def falla(self, destino, manifiesto):
        if "cartografia_sha256" in manifiesto:
            raise OSError("disco lleno")
        original(self, destino, manifiesto)

    monkeypatch.setattr(Almacen, "_escribir_manifiesto", falla)
    r = ejecutar_dia(datos, 1, 14, filas(), carto1)
    assert r["estado"] == "ok" and r["barrios"]["motivos"] == ["E_INTERNO: excepción OSError"]
    assert not list((datos / "asignacion_barrio").rglob("*.parquet"))
    monkeypatch.undo()
    # Un directorio sin manifiesto (corte de luz) tampoco cuenta: se aparta y se rehace.
    d = datos / ruta_asignacion(str(dia(1)), 0, carto1["version"])
    d.mkdir(parents=True)
    (d / "asignacion.parquet").write_bytes(b"a medias")
    assert ejecutar_dia(datos, 2, 14, filas(), carto1)["barrios"]["estado"] == "ok"
    assert len(leer(datos, 1, carto1["version"])) == 12


def test_coordenadas_alteradas_o_caducadas(datos, carto1):
    ejecutar_dia(datos, 1, 14, filas(), carto1 | {"version": "f" * 16})
    (datos.parent / "malo").write_bytes(b"otro contenido")
    geo.reescribir_rama(datos, dia(1), 90, [(str(dia(1)), 0, datos.parent / "malo", b'{"sha256": "0"}')])
    r = asignar_barrios(datos, config=cargar_config() | {"barrios": carto1})
    assert r["estado"] == "error" and "E_INTEGRIDAD" in r["barrios"]["motivos"][0]
    subprocess.run(["git", "-C", str(datos), "update-ref", "-d", "refs/heads/geo"], check=True)
    r = asignar_barrios(datos, config=cargar_config() | {"barrios": carto1})
    assert r["barrios"]["calculadas"] == 0 and r["barrios"]["sin_coordenadas_disponibles"] == 1


def test_cuarentena_liberada_recibe_barrio(datos, carto1):
    ejecutar_dia(datos, 1, 14, filas(), carto1)
    r = ejecutar_dia(datos, 2, 14, filas(b=EN_B)[:5], carto1)
    assert r["estado"] == "cuarentena" and r["barrios"]["calculadas"] == 0
    config = cargar_config() | {"barrios": carto1}
    r = liberar_cuarentena(
        datos, str(dia(2)), 0, "cambio real", config=config, ahora=dt.datetime(2026, 1, 3, tzinfo=dt.UTC)
    )
    assert r["estado"] == "liberada" and r["barrios"]["calculadas"] == 1
    assert len(leer(datos, 2, carto1["version"], rev=1)) == 5


# ---- recuento de control ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [
        ({"count": {"result": 179282}}, 179282),
        ({"count": {"result": True}}, None),
        ({"count": {"result": "179282"}}, None),
        ({"count": None}, None),
        ({"status": 500}, None),
        (None, None),
    ],
)
def test_recuento_fuente(monkeypatch, respuesta, esperado):
    monkeypatch.setattr(fuente, "consultar_json", lambda *_: respuesta)
    assert fuente.recuento_fuente(fuente.Politica(frozenset(), 0)) == esperado


# ---- efecto en las versiones (dbt) -----------------------------------------------------------

VERSIONES = """select right(codigo, 2), num_version, day(desde), day(hasta), barrio_id, version_cartografia
               from dim_alojamiento_version where right(codigo, 2) >= '20' order by 1, 2"""


def test_cambios_de_barrio_y_de_cartografia(datos, carto1, carto2, tmp_path, monkeypatch):
    """20 se muda el día 3; 21 se mueve dentro de A el 2; 22 pierde la coordenada el 2; 23 se muda el 6."""
    v1, v2 = carto1["version"], carto2["version"]
    ejecutar_dia(datos, 1, 14, filas(a=EN_A1, b=EN_A1, c=EN_A1, d=EN_A1), carto1)
    ejecutar_dia(datos, 2, 14, filas(a=EN_A1, b=EN_A2, c=(None, None), d=EN_A1), carto1)
    dia3 = filas(a=EN_B, b=EN_A2, c=EN_A1, d=EN_A1)

    # Día 3: falla la asignación. Barrio desconocido, que no es un cambio.
    with monkeypatch.context() as m:
        m.setattr(barrios, "calcular", lambda *_: 1 / 0)
        assert ejecutar_dia(datos, 3, 14, dia3, carto1)["estado"] == "ok"
    sin_dia3 = construir_plata(datos, tmp_path / "p3", "--vars", "{min_cobertura_barrio: 0.9}")
    assert consulta(sin_dia3, VERSIONES) == [(c, 1, 1, None, "01-a", v1) for c in ("20", "21", "22", "23")]

    # Día 4: misma fuente, se repara el día 3 y el cambio queda fechado cuando ocurrió.
    r = ejecutar_dia(datos, 4, 14, dia3, carto1)
    assert r["estado"] == "sin_cambios" and r["barrios"]["calculadas"] == 1
    con_v1 = construir_plata(datos, tmp_path / "p4")
    assert consulta(con_v1, VERSIONES) == [
        ("20", 1, 1, 3, "01-a", v1),
        ("20", 2, 3, None, "01-b", v1),
        ("21", 1, 1, None, "01-a", v1),
        ("22", 1, 1, None, "01-a", v1),
        ("23", 1, 1, None, "01-a", v1),
    ]

    # Día 5: cartografía nueva. Se recalcula todo lo que sigue en geo y no aparece ni cambia ninguna
    # versión, aunque con la nueva el 21 haya pasado de A1 a A2.
    assert ejecutar_dia(datos, 5, 14, dia3, carto2)["barrios"]["calculadas"] == 3
    con_v2 = construir_plata(datos, tmp_path / "p5")
    claves = "select id_version, desde, hasta, estado_cierre from dim_alojamiento_version order by all"
    assert consulta(con_v2, claves) == consulta(con_v1, claves)
    assert {f[0]: f[4:] for f in consulta(con_v2, VERSIONES)} == {
        "20": ("01-b", v2),
        "21": ("01-a2", v2),
        "22": ("01-a1", v2),
        "23": ("01-a1", v2),
    }

    # Día 6: primera captura que solo tiene la nueva. Una mudanza real sí abre versión.
    ejecutar_dia(datos, 6, 14, filas(a=EN_B, b=EN_A2, c=EN_A1, d=EN_B), carto2)
    dia6 = construir_plata(datos, tmp_path / "p6")
    assert {f[:2]: f[2:5] for f in consulta(dia6, VERSIONES) if f[0] == "23"} == {
        ("23", 1): (1, 6, "01-a1"),
        ("23", 2): (6, None, "01-b"),
    }
    assert set(consulta(con_v2, "select id_version from dim_alojamiento_version")) < set(
        consulta(dia6, "select id_version from dim_alojamiento_version")
    )
    # Reconstrucción idéntica con las dos cartografías.
    otra = construir_plata(datos, tmp_path / "otra", "--threads", "1")
    for tabla in ("asignacion_barrio", "presencias", "dim_alojamiento_version", "eventos_alojamiento"):
        sql = f"select * from {tabla} order by all"
        assert consulta(dia6, sql) == consulta(otra, sql), tabla


def test_sin_asignaciones_el_build_falla_por_cobertura(datos, carto1, tmp_path):
    """Un repo de datos anterior a F5 se lee sin errores, pero no pasa el mínimo de barrio."""
    ejecutar_dia(datos, 1, 14, filas(), carto1 | {"version": "f" * 16})
    r = dbt(datos, tmp_path / "p")
    assert r.returncode != 0 and fallidos(tmp_path / "p") == {"cobertura_barrios_vut"}
    assert consulta(tmp_path / "p", "select count(*) from asignacion_barrio") == [(0,)]


def test_asignacion_alterada_bloquea_sin_mostrar_codigos(datos, carto1, tmp_path):
    ejecutar_dia(datos, 1, 14, filas(), carto1)
    p = datos / ruta_asignacion(str(dia(1)), 0, carto1["version"]) / "asignacion.parquet"
    duckdb.execute(
        f"copy (from read_parquet('{p.as_posix()}', hive_partitioning = false) limit 11) "
        f"to '{(tmp_path / 'x.parquet').as_posix()}' (format parquet)"
    )
    p.write_bytes((tmp_path / "x.parquet").read_bytes())
    r = dbt(datos, tmp_path / "p")
    assert r.returncode != 0 and fallidos(tmp_path / "p") == {"asignacion_integra"}
    sin_codigos(r, tmp_path / "p")
    # Con un hash coherente sigue faltando un alojamiento.
    m = json.loads((p.parent / "manifest.json").read_text(encoding="utf-8"))
    m["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    (p.parent / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    r = dbt(datos, tmp_path / "p2")
    assert r.returncode != 0 and "asignacion_completa" in fallidos(tmp_path / "p2")
    sin_codigos(r, tmp_path / "p2")


# ---- varias cartografías (revisión de Codex del 15/12/2026) -----------------------------------


def zona(x0: int, x1: int, franja: int):
    return box(235000 + x0, 4142000 + 100 * franja, 235000 + x1, 4142100 + 100 * franja)


def punto(x: int, franja: int) -> tuple[str, str]:
    return f"{235000 + x},5", f"{4142050 + 100 * franja}.5"


def versiones(salida: Path) -> dict[str, list[int]]:
    """Día en que empieza cada versión de los casos (20, 21...)."""
    sql = "select right(codigo, 2), day(desde) from dim_alojamiento_version where right(codigo, 2) >= '20' order by all"
    res: dict[str, list[int]] = {}
    for c, d in consulta(salida, sql):
        res.setdefault(c, []).append(d)
    return res


def test_una_cartografia_nueva_no_reescribe_la_historia(datos, tmp_path, monkeypatch):
    comunes = (("H", zona(0, 100, 3)), ("I", zona(200, 300, 3)))
    c1 = crear_cartografia(
        tmp_path / "carto", ("A", zona(0, 100, 0)), ("B", zona(200, 300, 0)), ("C", zona(0, 200, 1)), *comunes
    )
    c2 = crear_cartografia(
        tmp_path / "carto",
        ("X", zona(0, 300, 0)),
        *(("C1", zona(0, 100, 1)), ("C2", zona(100, 200, 1))),
        *(("E", zona(0, 100, 2)), ("F", zona(100, 200, 2))),
        ("G", zona(300, 400, 0)),
        *comunes,
    )

    def del_dia(n: int) -> list[dict]:
        return filas(
            # A, desconocido, B. Con la nueva no se mueve de X: la mudanza de A a B se mantiene.
            hueco=punto({1: 10, 2: 150}.get(n, 250), 0),
            dentro=punto(10 if n < 3 else 150, 1),  # C siempre; con la nueva, de C1 a C2
            fuera=punto(10 if n < 3 else 150, 2),  # fuera de la antigua; con la nueva, de E a F
            reparado=punto(10 if n < 4 else 250, 3),  # de H a I el día 4, con las dos cartografías
            tardio=punto(10 if n < 6 else 350, 0),  # se muda cuando ya manda la nueva
        )

    original = barrios.calcular

    def falla_el_4(bronce, *args):
        if str(dia(4)) in str(bronce):
            raise OSError
        return original(bronce, *args)

    for n in (1, 2, 3):
        ejecutar_dia(datos, n, 14, del_dia(n), c1)
    with monkeypatch.context() as m:
        m.setattr(barrios, "calcular", falla_el_4)
        ejecutar_dia(datos, 4, 14, [*del_dia(4), fila(19, 6400, "DOS HERMANAS", 3, "Hotel")], c1)
        ejecutar_dia(datos, 5, 14, del_dia(5), c1)
    poca = ("--vars", "{min_cobertura_barrio: 0.5}")
    antes = construir_plata(datos, tmp_path / "antes", *poca)
    esperado = {"20": [1, 3], "21": [1], "22": [1], "23": [1, 5], "24": [1]}
    assert versiones(antes) == esperado

    # La nueva repara el día 4 (donde no está la antigua) y se añade al resto. Solo se afina la fecha del
    # caso reparado: una mudanza, no dos.
    ejecutar_dia(datos, 6, 14, del_dia(6), c2)
    despues = construir_plata(datos, tmp_path / "despues")
    assert versiones(despues) == esperado | {"23": [1, 4], "24": [1, 6]}


def test_el_orden_no_depende_de_la_hora_ni_del_hash(datos, tmp_path):
    """Las dos cartografías se usan por primera vez en el mismo segundo y la nueva tiene el hash menor."""
    c1 = crear_cartografia(tmp_path / "carto", ("C", zona(0, 200, 0)))
    c2 = next(
        c
        for i in range(99)
        if (c := crear_cartografia(tmp_path / f"c{i}", (f"N{i}", zona(0, 100, 0)), ("M", zona(100, 200, 0))))["version"]
        < c1["version"]
    )
    shutil.copytree(Path(c2["directorio"]) / c2["version"], tmp_path / "carto" / c2["version"])
    c2["directorio"] = c1["directorio"]
    manifiesto = tmp_path / "carto" / c2["version"] / "manifest.json"
    m = json.loads(manifiesto.read_text(encoding="utf-8"))
    manifiesto.write_text(json.dumps(m | {"orden_activacion": 2}), encoding="utf-8")

    for n, x in ((1, 10), (2, 150)):
        ejecutar_dia(datos, n, 14, filas(a=punto(x, 0)), c1)
    shutil.rmtree(datos / "asignacion_barrio")
    ahora = dt.datetime(2026, 1, 3, tzinfo=dt.UTC)
    for c in (c1, c2):
        assert asignar_barrios(datos, config=cargar_config() | {"barrios": c}, ahora=ahora)["estado"] == "ok"
    assert versiones(construir_plata(datos, tmp_path / "p")) == {"20": [1]}

    # Volver a la antigua no la añade a las capturas que ya tienen la nueva.
    shutil.rmtree(datos / ruta_asignacion(str(dia(1)), 0, c1["version"]))
    r = asignar_barrios(datos, config=cargar_config() | {"barrios": c1}, ahora=ahora)
    assert r["estado"] == "sin_cambios" and r["barrios"]["sin_coordenadas_disponibles"] == 0

    # Un orden repetido se rechaza al cargar la cartografía, y en dbt si llegara a guardarse.
    manifiesto.write_text(json.dumps(m | {"orden_activacion": 1}), encoding="utf-8")
    with pytest.raises(ErrorCaptura, match="mismo orden_activacion"):
        cartografia.cargar(c1)
    p = datos / ruta_asignacion(str(dia(2)), 0, c2["version"]) / "manifest.json"
    p.write_text(json.dumps(json.loads(p.read_text(encoding="utf-8")) | {"orden_cartografia": 1}), encoding="utf-8")
    assert dbt(datos, tmp_path / "p2").returncode != 0
    assert "orden_cartografia_unico" in fallidos(tmp_path / "p2")


def test_orden_distinto_del_ya_guardado_se_rechaza(datos, carto1):
    ejecutar_dia(datos, 1, 14, filas(), carto1)
    p = Path(carto1["directorio"]) / carto1["version"] / "manifest.json"
    p.write_text(json.dumps(json.loads(p.read_text(encoding="utf-8")) | {"orden_activacion": 7}), encoding="utf-8")
    r = ejecutar_dia(datos, 2, 14, filas(b=EN_B), carto1)
    assert r["estado"] == "ok" and "E_CARTOGRAFIA: el orden de activación" in r["barrios"]["motivos"][0]
