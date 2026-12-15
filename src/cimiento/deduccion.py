"""Ataque de deducción contra la capa oro: ¿se puede despejar alguna celda suprimida?

Recibe solo lo publicado (`ciudad.json` y `barrios.json`) y hace lo que haría un lector atento que
además conoce las reglas de supresión, que son públicas (docs/decisiones.md D9):

1. Resta del total de ciudad las celdas publicadas y reparte el resto entre las suprimidas.
2. Usa que una celda suprimida vale menos que la menor publicada y que en cada grupo hay al menos una
   por debajo del mínimo y otra por encima.
3. Usa que una vivienda tiene entre 1 y MAX_PLAZAS plazas.
4. Acota la celda «sin barrio» con el porcentaje redondeado de viviendas con barrio.
5. Cuadra el stock de dos meses seguidos con altas, bajas y ausencias, suponiendo que no hay más
   movimientos.

`atacar` devuelve el rango que consigue para cada celda suprimida. Es una comprobación de lo que
afirma D9, no una prueba de seguridad general: no usa datos externos ni ediciones anteriores.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise

SIN_BARRIO = "sin-barrio"
# Máximo observado en la fuente (14/12/2026). Si no se cumpliera, el atacante solo se equivocaría.
MAX_PLAZAS = 16


@dataclass(frozen=True)
class Hallazgo:
    tabla: str
    mes: str
    celda: str
    medida: str
    minimo: int
    maximo: int | None  # None: sin cota superior

    @property
    def determinada(self) -> bool:
        return self.minimo == self.maximo


def _valor(medida: dict) -> int | float | None:
    return medida["valor"] if medida["estado"] == "publicado" else None


def _posibles(celdas: int, suma: int, tope: int, min_celda: int) -> list[int]:
    """Valores posibles de una celda si `celdas` suman `suma` y ninguna pasa de `tope`."""
    otras = celdas - 1
    if otras == 0:
        return [suma]
    base = list(range(max(0, suma - otras * tope), min(tope, suma) + 1))

    def cumple_la_regla(v: int) -> bool:
        falta_baja, falta_alta = v >= min_celda, v < min_celda
        maximo = (min_celda - 1) * falta_baja + tope * (otras - falta_baja)
        return min_celda * falta_alta <= suma - v <= maximo

    # Si los datos no respetan la regla, el atacante se queda con lo que sabe sin ella.
    return [v for v in base if cumple_la_regla(v)] or base


def _rango_plazas(viviendas: Iterable[int], celdas: int, suma: int, plazas: int) -> tuple[int, int]:
    """Plazas posibles de una celda, sabiendo sus viviendas posibles y las sumas de las suprimidas."""
    if celdas == 1:
        return plazas, plazas
    rangos = [(max(v, plazas - MAX_PLAZAS * (suma - v)), min(MAX_PLAZAS * v, plazas - (suma - v))) for v in viviendas]
    rangos = [(a, b) for a, b in rangos if a <= b]
    return (min(a for a, _ in rangos), max(b for _, b in rangos)) if rangos else (0, plazas)


def _atacar_grupo(
    tabla: str,
    mes: str,
    total: tuple[int | None, int | None],
    publicadas: dict[str, tuple[int, int | None]],
    suprimidas: list[str],
    min_celda: int,
    pct_con_barrio: float | None = None,
) -> list[Hallazgo]:
    """Celdas que suman un total. `total` y los valores de `publicadas` son pares (viviendas, plazas)."""
    viviendas, plazas = total
    if viviendas is None:
        # El total es entonces la celda que se ataca: la suma de las partes lo devuelve.
        if suprimidas or not publicadas:
            return []
        suma = sum(v for v, _ in publicadas.values())
        return [Hallazgo(tabla, mes, "total", "viviendas", suma, suma)]
    if not suprimidas:
        return []
    n = len(suprimidas)
    resto = viviendas - sum(v for v, _ in publicadas.values())
    tope = min([resto, *(v - 1 for v, _ in publicadas.values())])
    general = _posibles(n, resto, tope, min_celda)
    por_celda = dict.fromkeys(suprimidas, general)
    if pct_con_barrio is not None and SIN_BARRIO in por_celda:
        compatibles = [
            v for v in range(resto + 1) if abs(100 * (viviendas - v) / viviendas - pct_con_barrio) <= 0.05 + 1e-9
        ]
        compatibles = [v for v in compatibles if v in general] or compatibles
        otras = {x for v in compatibles for x in _posibles(n - 1, resto - v, tope, min_celda)} if n > 1 else set()
        por_celda = {c: compatibles if c == SIN_BARRIO else sorted(otras) for c in suprimidas}
    hallazgos = []
    for celda, posibles in por_celda.items():
        if not posibles:
            continue
        hallazgos.append(Hallazgo(tabla, mes, celda, "viviendas", min(posibles), max(posibles)))
        if plazas is not None:
            resto_plazas = plazas - sum(p or 0 for _, p in publicadas.values())
            hallazgos.append(Hallazgo(tabla, mes, celda, "plazas", *_rango_plazas(posibles, n, resto, resto_plazas)))
    return hallazgos


def _atacar_movimientos(meses: list[dict]) -> list[Hallazgo]:
    """stock anterior + altas - bajas - ausentes nuevos = stock, para cada par de meses con dato.

    Con una sola incógnita, se despeja. Con varias del mismo signo solo se conoce su suma. Con
    signos distintos no hay cota: se pueden aumentar las dos a la vez.
    """
    conocidas: dict[tuple[str, str], int] = {}
    hallazgos: dict[tuple[str, str], Hallazgo] = {}
    con_dato = [m for m in meses if m["estado"] == "con_dato"]
    for _ in range(len(con_dato) + 1):  # lo despejado en un mes ayuda en el siguiente
        previas = len(conocidas)
        for anterior, actual in pairwise(con_dato):
            terminos = [
                (anterior, "viviendas", 1),
                (anterior, "ausentes_provisionales", 1),
                (actual, "altas_observadas", 1),
                (actual, "bajas_inferidas", -1),
                (actual, "ausentes_provisionales", -1),
                (actual, "viviendas", -1),
            ]
            saldo, incognitas = 0, {}
            for m, medida, signo in terminos:
                clave = (m["mes"], medida)
                publicado = 0 if m[medida]["estado"] == "no_aplica" else _valor(m[medida])
                valor = conocidas.get(clave, publicado)
                if valor is None:
                    incognitas[clave] = signo
                else:
                    saldo += signo * valor
            if not incognitas:
                continue
            signos = set(incognitas.values())
            suma = -saldo * min(signos)  # lo que suman las incógnitas si todas llevan el mismo signo
            for clave in incognitas:
                if len(signos) == 2:
                    h = Hallazgo("ciudad", clave[0], "total", clave[1], 0, None)
                elif suma < 0:
                    continue  # hubo otros movimientos: la hipótesis del atacante es falsa
                else:
                    h = Hallazgo("ciudad", clave[0], "total", clave[1], suma if len(incognitas) == 1 else 0, suma)
                    if h.determinada:
                        conocidas[clave] = suma
                previo = hallazgos.get(clave)
                if previo is None or (h.maximo is not None and (previo.maximo is None or h.maximo < previo.maximo)):
                    hallazgos[clave] = h
        if len(conocidas) == previas:
            break
    return list(hallazgos.values())


def atacar(ciudad: dict, barrios: dict, min_celda: int = 5) -> list[Hallazgo]:
    """Rango deducible de cada celda suprimida a partir solo de los ficheros publicados."""
    hallazgos = _atacar_movimientos(ciudad["meses"])
    por_mes = {m["mes"]: m for m in barrios["meses"]}
    ultimo_total = None
    for m in ciudad["meses"]:
        if m["estado"] != "con_dato":
            continue
        ultimo_total = (_valor(m["viviendas"]), None)
        b = por_mes[m["mes"]]
        if b["estado"] == "con_dato":
            hallazgos += _atacar_grupo(
                "barrios",
                m["mes"],
                (_valor(m["viviendas"]), _valor(m["plazas"])),
                {k: (c["viviendas"], c["plazas"]) for k, c in b["publicados"].items()},
                b["suprimidos"],
                min_celda,
                _valor(m["pct_con_barrio"]),
            )
    if ultimo_total is not None:
        serie = ciudad["inscripciones_registrales"]
        celdas = {m["mes"]: m for m in serie["meses"]} | {"resto": serie["sin_fecha_o_fuera_de_serie"]}
        hallazgos += _atacar_grupo(
            "inscripciones",
            "",
            ultimo_total,
            {k: (c["valor"], None) for k, c in celdas.items() if c["estado"] == "publicado"},
            [k for k, c in celdas.items() if c["estado"] == "suprimido"],
            min_celda,
        )
    return hallazgos


def determinadas(ciudad: dict, barrios: dict, min_celda: int = 5) -> list[Hallazgo]:
    return [h for h in atacar(ciudad, barrios, min_celda) if h.determinada]
