"""Repo de datos sintético para la capa plata: una historia de 13 días con todos los casos.

Los ficheros los escribe el propio código de captura (con una fuente falsa), así que manifiestos,
cuarentenas y registro de ejecuciones tienen el formato real. Ningún código ni dato es real.

Uso: python -m tests.sinteticos <directorio>
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from cimiento import fuente
from cimiento.almacen import Almacen
from cimiento.captura import capturar, cargar_config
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
    """Una ejecución de la captura el día `n`; sin filas, la descarga falla."""
    config = cargar_config()
    # Con una veintena de filas, los umbrales reales pondrían todo en cuarentena.
    config["cobertura"] |= {"total_desviacion_max": 0.5}
    config["barrios"] |= barrios or {}

    def descargador(_url, destino: Path) -> dict:
        if filas is None:
            raise OSError("descarga sintética fallida")
        escribir_json(destino, filas)
        return {"sha256": fuente.sha256_fichero(destino), "bytes_recibidos": destino.stat().st_size}

    ahora = dt.datetime(2026, 1, n, hora, tzinfo=dt.UTC)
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: python -m tests.sinteticos <directorio>")
    destino = Path(sys.argv[1])
    if destino.exists() and any(destino.iterdir()):
        sys.exit("el directorio de destino ya existe y no está vacío")
    construir(destino)
    print(f"Repo de datos sintético: {len(CASOS)} alojamientos, {len(OBSERVADOS)} observaciones válidas en 13 días.")
