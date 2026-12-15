"""Repo de datos sintético para la capa plata: una historia de 13 días con todos los casos.

Los ficheros los escribe el propio código de captura (con una fuente falsa), así que manifiestos,
cuarentenas y registro de ejecuciones tienen el formato real. Ningún código ni dato es real.

Uso: python -m tests.sinteticos <directorio>
     python -m tests.sinteticos --oro <directorio>   (cuatro meses, para la capa oro)
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from collacion import cartografia, fuente
from collacion.almacen import Almacen
from collacion.captura import capturar, cargar_config
from tests.conftest import escribir_json, fila

CASOS = (
    "estable",
    "baja",
    "transitoria",
    "retorno",
    "ambigua_fecha",
    "ambigua_municipio",
    "cambio",
    "vuelve_al_valor",
    "alta",
    "provisional",
    "hueco_invalido",
    "correccion",
    "sustitucion",
    "segunda_del_dia",
    "transitoria_con_cambio",
    "baja_al_limite",
    "registro_corregido",
    "etiqueta",
    "muda_barrio",
    "muda_dentro",
    "hotel_sin_coordenada",
)
NUM = {caso: i for i, caso in enumerate(CASOS, start=1)}
# Días sin observación válida: 4 (cuarentena), 5 (error), 6 (no se ejecutó).
# Días «sin_cambios»: 2, 10 (con otra captura después) y 13.
OBSERVADOS = (1, 2, 3, 7, 8, 9, 10, 11, 12, 13)

# Puntos ficticios en dos barrios reales de la cartografía versionada (no son alojamientos).
SANTA_CRUZ, SANTA_CRUZ_2, TRIANA_ESTE = ("235001,5", "4142000.25"), ("235100,5", "4142000.25"), ("234000", "4141500")

AUSENTE = {
    "baja": {7, 8, 9, 10, 11, 12, 13},
    "transitoria": {7, 8},
    "retorno": {3, 7, 8},
    "ambigua_fecha": {3, 7, 8},
    "ambigua_municipio": {3, 7, 8},
    "alta": {1, 2, 3},
    "provisional": {12, 13},
    "hueco_invalido": {3, 7},
    "transitoria_con_cambio": {7},
    "baja_al_limite": {11, 12, 13},
}


def codigo(caso: str) -> str:
    return f"VUT/XX/{NUM[caso]:05d}"


def dia(n: int) -> dt.date:
    return dt.date(2026, 1, n)


def filas_del_dia(n: int, **plazas: int) -> list[dict]:
    """La fuente el día `n`. `plazas` altera las plazas de algunos casos (versiones erróneas del día)."""
    res = []
    for caso in CASOS:
        if n in AUSENTE.get(caso, ()):
            continue
        f = fila(NUM[caso], 6372, "SEVILLA", 46, "Vivienda de uso turístico")
        if caso == "cambio" and n >= 7:
            f["tot_gen_places"] = 6
        if caso == "vuelve_al_valor" and n in (8, 9, 10):
            f["tot_gen_places"] = 8
        if caso == "transitoria_con_cambio" and n >= 8:
            f["tot_gen_places"] = 5
        if caso == "ambigua_fecha" and n >= 9:
            f["registration_date"] = "20260105"
        if caso == "ambigua_municipio" and n >= 9:
            f |= {"municipality_id": 6401, "municipalities": "CARMONA"}
        if caso == "registro_corregido" and n >= 9:
            f["registration_date"] = "20200116"
        if caso == "etiqueta" and n >= 8:
            f["objects_type_id"] = "Vivienda de uso turistico"
        if caso == "muda_barrio" and n >= 8:
            f["coord_x"], f["coord_y"] = TRIANA_ESTE
        if caso == "muda_dentro":
            f["coord_x"], f["coord_y"] = SANTA_CRUZ if n < 8 else SANTA_CRUZ_2
        if caso == "hotel_sin_coordenada":  # hotel: la cobertura mínima de barrio se exige a las viviendas
            f |= {"object_type_id": 3, "objects_type_id": "Hotel", "coord_x": None, "coord_y": None, "srid": None}
        if caso in plazas:
            f["tot_gen_places"] = plazas[caso]
        res.append(f)
    return res


def ejecutar_dia(datos: Path, n: int, hora: int, filas: list[dict] | None, barrios: dict | None = None) -> dict:
    """Una ejecución de la captura el día `n` de enero; sin filas, la descarga falla."""
    return ejecutar_fecha(datos, dia(n), hora, filas, barrios)


def ejecutar_fecha(
    datos: Path, fecha: dt.date, hora: int, filas: list[dict] | None, barrios: dict | None = None
) -> dict:
    config = cargar_config()
    # Con una veintena de filas, los umbrales reales pondrían todo en cuarentena.
    config["cobertura"] |= {"total_desviacion_max": 0.5}
    config["barrios"] |= barrios or {}

    def descargador(_url, destino: Path) -> dict:
        if filas is None:
            raise OSError("descarga sintética fallida")
        escribir_json(destino, filas)
        return {"sha256": fuente.sha256_fichero(destino), "bytes_recibidos": destino.stat().st_size}

    ahora = dt.datetime.combine(fecha, dt.time(hora), tzinfo=dt.UTC)
    return capturar(datos, config=config, descargador=descargador, consultas=dict, ahora=ahora)


def construir(datos: Path, hasta: int = 13) -> Path:
    """Genera el repo de datos con las ejecuciones de los días 1..hasta."""
    pasos = [
        (1, 14, filas_del_dia(1), "ok"),
        (2, 14, filas_del_dia(1), "sin_cambios"),
        (3, 14, filas_del_dia(3), "ok"),
        (4, 14, filas_del_dia(3)[:2], "cuarentena"),  # fichero parcial: no puede generar ausencias
        (5, 14, None, "error"),
        # Día 6: el cron no se ejecutó.
        (7, 14, filas_del_dia(7), "ok"),
        (8, 14, filas_del_dia(8), "ok"),
        (8, 18, filas_del_dia(8, correccion=99), "ok"),  # revisión posterior que nadie promueve
        (9, 14, filas_del_dia(9, sustitucion=99), "ok"),  # errónea; la rev 1 la sustituye
        (9, 18, filas_del_dia(9), "ok"),
        (10, 14, filas_del_dia(9), "sin_cambios"),
        (10, 18, filas_del_dia(10, segunda_del_dia=99), "ok"),  # llega después del «sin_cambios»
        (11, 14, filas_del_dia(11), "ok"),
        (12, 14, filas_del_dia(12), "ok"),
        (13, 14, filas_del_dia(12), "sin_cambios"),
    ]
    datos.mkdir(parents=True, exist_ok=True)
    for n, hora, filas, esperado in pasos:
        if n > hasta:
            break
        r = ejecutar_dia(datos, n, hora, filas)
        if r["estado"] != esperado:
            raise RuntimeError(f"día {n}: se esperaba {esperado} y salió {r['estado']}: {r['motivos']}")
        if (n, hora) == (9, 18):
            sustituir(datos, n, 1)
    return datos


def sustituir(datos: Path, n: int, rev: int) -> None:
    """Registro humano que promueve una revisión posterior del día (docs/decisiones.md D5)."""
    Almacen(datos).registrar_ejecucion(
        {
            "run_id": f"supersede-{dia(n)}",
            "tipo": "supersede",
            "estado": "ok",
            "capture_date": str(dia(n)),
            "rev": rev,
            "inicio_utc": f"{dia(n)}T20:00:00+00:00",
            "motivos": ["la primera revisión del día era errónea"],
        }
    )


# ---- historia de cuatro meses para la capa oro -------------------------------------------------

# Viviendas iniciales por barrio. Los puntos salen de la cartografía pública: no son alojamientos.
BARRIOS_ORO = {
    "01-santa-cruz": 50,
    "06-triana-este": 30,
    "03-nervion": 12,
    "01-feria": 9,
    "08-la-corza": 6,  # la menor de las que llegan a 5: supresión complementaria
    "04-amate": 3,
    "11-tablada": 1,
    None: 2,  # sin coordenada
}
# (hasta qué número de vivienda, fecha de inscripción); la última es inverosímil, como en la fuente.
INSCRIPCIONES_ORO = ((40, "20160520"), (101, "20190710"), (108, "20200115"), (112, "20200215"), (113, "24110101"))
FECHAS_ORO = (
    "2026-01-14",
    "2026-01-15",
    "2026-01-30",
    "2026-03-02",
    "2026-03-03",
    "2026-03-04",
    "2026-03-05",
    "2026-04-01",
    "2026-04-02",
)


def filas_oro(fecha: str) -> list[dict]:
    """6 altas el 30/01, 5 el 02/03; 7 viviendas de Triana faltan desde el 02/03 y otra desde el 05/03."""
    cart = cartografia.cargar(cargar_config()["barrios"])
    puntos = {b: g.representative_point() for b, g in zip(cart.barrio_ids, cart.geometrias, strict=True)}
    barrios = [b for b, n in BARRIOS_ORO.items() for _ in range(n)]
    altas = ["01-santa-cruz"] * (6 * (fecha >= "2026-01-30") + 5 * (fecha >= "2026-03-02"))
    ausentes = set(range(51, 58)) if fecha >= "2026-03-02" else set()
    ausentes |= {58} if fecha >= "2026-03-05" else set()
    res = []
    for i, barrio in enumerate(barrios + altas, start=1):
        if i in ausentes:
            continue
        f = fila(i, 6372, "SEVILLA", 46, "Vivienda de uso turístico")
        f["registration_date"] = next(
            (inscrita for tope, inscrita in INSCRIPCIONES_ORO if i <= tope), "20260120" if i <= 119 else "20260301"
        )
        f["tot_gen_places"] = 2 + i % 5
        f["coord_x"], f["coord_y"] = (f"{puntos[barrio].x:.2f}", f"{puntos[barrio].y:.2f}") if barrio else (None, None)
        f["srid"] = "25830" if barrio else None
        res.append(f)
    # Ni un hotel de la capital ni una vivienda de otro municipio cuentan.
    res.append(fila(901, 6372, "SEVILLA", 3, "Hotel"))
    res.append(fila(902, 6400, "DOS HERMANAS", 46, "Vivienda de uso turístico"))
    return res


def construir_oro(datos: Path, hasta: str = FECHAS_ORO[-1]) -> Path:
    """Enero parcial, febrero sin ninguna observación válida, marzo completo y abril empezado."""
    datos.mkdir(parents=True, exist_ok=True)
    for fecha in sorted([*FECHAS_ORO, "2026-02-10"]):
        if fecha > hasta:
            break
        fallida = fecha == "2026-02-10"
        r = ejecutar_fecha(datos, dt.date.fromisoformat(fecha), 14, None if fallida else filas_oro(fecha))
        if (r["estado"] == "error") != fallida or r["estado"] == "cuarentena":
            raise RuntimeError(f"{fecha}: {r['estado']}: {r['motivos']}")
    return datos


if __name__ == "__main__":
    oro = sys.argv[1:2] == ["--oro"]
    if len(sys.argv) != 2 + oro:
        sys.exit("uso: python -m tests.sinteticos [--oro] <directorio>")
    destino = Path(sys.argv[-1])
    if destino.exists() and any(destino.iterdir()):
        sys.exit("el directorio de destino ya existe y no está vacío")
    if oro:
        construir_oro(destino)
        sys.exit(print(f"Repo de datos sintético: {len(FECHAS_ORO)} observaciones en cuatro meses."))
    construir(destino)
    print(f"Repo de datos sintético: {len(CASOS)} alojamientos, {len(OBSERVADOS)} observaciones válidas en 13 días.")
