"""Mapa ligero de barrios para la web, a partir de la cartografía oficial del repositorio.

Uso (a mano, solo cuando cambie la cartografía): python web/scripts/generar_mapa.py <version>
Necesita shapely (ya está en el proyecto) y pyproj (`pip install pyproj==3.7.2`; solo para este script).

1. Simplifica la cobertura entera a la vez, para que dos barrios vecinos sigan compartiendo borde.
2. Reproyecta de EPSG:25830 a longitud y latitud (EPSG:4326), con el norte hacia arriba.
3. Escribe trazados SVG en un lienzo de 1000 unidades de ancho.
"""

import json
import math
import sys
from pathlib import Path

import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

TOLERANCIA_M = 22
ANCHO = 1000
RAIZ = Path(__file__).resolve().parents[2]


def main(version: str) -> None:
    capa = json.loads((RAIZ / f"cartografia/barrios/{version}/barrios.geojson").read_text("utf-8"))
    if capa["crs"]["properties"]["name"] != "EPSG:25830":
        sys.exit("se esperaba EPSG:25830")
    geometrias = [shape(f["geometry"]) for f in capa["features"]]
    ids = [f["properties"]["barrio_id"] for f in capa["features"]]
    simples = list(shapely.coverage_simplify(geometrias, TOLERANCIA_M))
    a_grados = Transformer.from_crs(25830, 4326, always_xy=True).transform
    # Un barrio puede venir en varias piezas: se unen en un solo trazado.
    por_barrio = {
        b: shapely.transform(
            unary_union([g for i, g in zip(ids, simples, strict=True) if i == b]), a_grados, interleaved=False
        )
        for b in sorted(set(ids))
    }
    oeste, sur, este, norte = shapely.total_bounds(list(por_barrio.values()))
    # Equirrectangular centrada en la ciudad: a esta escala no se distingue de una proyección conforme.
    encoger = math.cos(math.radians((sur + norte) / 2))
    k = ANCHO / ((este - oeste) * encoger)

    def anillo(coords) -> str:
        puntos = []
        for x, y in coords:
            p = (round((x - oeste) * encoger * k), round((norte - y) * k))
            if not puntos or puntos[-1] != p:
                puntos.append(p)
        return "M" + "L".join(f"{x} {y}" for x, y in puntos[:-1]) + "Z"

    def trazado(g) -> str:
        piezas = getattr(g, "geoms", [g])
        return "".join(anillo(a.coords) for p in piezas for a in (p.exterior, *p.interiors))

    salida = {
        "version_cartografia": version,
        "ancho": ANCHO,
        "alto": math.ceil((norte - sur) * k),
        "trazados": {b: trazado(g) for b, g in por_barrio.items()},
    }
    destino = RAIZ / "web/src/mapa/barrios.json"
    destino.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8", newline="\n")
    print(f"{len(por_barrio)} barrios, {destino.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main(sys.argv[1])
