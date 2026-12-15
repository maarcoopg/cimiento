"""JSON de oro de ejemplo para desarrollar la web. Todo es sintético: ningún dato sale del registro.

Uso, desde la raíz del repositorio: python web/ejemplo/generar.py <directorio temporal vacío>

Los produce la propia tubería (captura, dbt, supresión y exportación) con la historia sintética de las
pruebas, así que tienen la misma forma y pasan los mismos controles que los de verdad.

- `meses/`: la demo del repositorio tal cual (`make oro-demo`): cuatro meses, uno de ellos sin observaciones.
- `lanzamiento/`: un solo mes empezado y viviendas repartidas por los 109 barrios, como el día de estreno.
"""

import datetime as dt
import random
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ), str(RAIZ / "src")]

from tests import sinteticos  # noqa: E402

from collacion import cartografia  # noqa: E402
from collacion.captura import cargar_config  # noqa: E402


def construir_lanzamiento(datos: Path) -> None:
    azar = random.Random(14)
    ids = sorted(set(cartografia.cargar(cargar_config()["barrios"]).barrio_ids))
    peso = {"01": 60, "06": 45, "03": 22, "02": 12}
    reparto = {b: int(azar.lognormvariate(0, 0.9) * peso.get(b[:2], 5)) for b in ids}
    sinteticos.BARRIOS_ORO = {b: n for b, n in reparto.items() if n} | {None: 12}
    total = sum(sinteticos.BARRIOS_ORO.values()) + 11
    meses = [(a, m) for a in range(2016, 2027) for m in range(1, 13) if (2016, 5) <= (a, m) <= (2026, 12)]
    pesos = [(1 + i / 40) * azar.uniform(0.4, 1.6) for i in range(len(meses))]
    tope, inscripciones = 0.0, []
    for (a, m), p in zip(meses, pesos, strict=True):
        tope += p * total / sum(pesos)
        inscripciones.append((round(tope), f"{a}{m:02d}10"))
    sinteticos.INSCRIPCIONES_ORO = (*inscripciones[:-1], (total, inscripciones[-1][1]))
    datos.mkdir(parents=True)
    for fecha in ("2026-12-14", "2026-12-15"):
        # Las dos últimas filas (un hotel y otro municipio) repetirían código con tantas viviendas.
        filas = sinteticos.filas_oro(fecha)[:-2]
        r = sinteticos.ejecutar_fecha(datos, dt.date.fromisoformat(fecha), 14, filas)
        if r["estado"] not in ("ok", "sin_cambios"):
            raise RuntimeError(r)


def exportar(datos: Path, caso: str) -> None:
    salida = datos.parent / f"oro-{caso}"
    orden = [sys.executable, "-m", "collacion", "exportar-oro", "--datos", str(datos), "--salida", str(salida)]
    subprocess.run(orden, check=True, cwd=RAIZ, stdout=subprocess.DEVNULL)
    destino = RAIZ / "web/ejemplo" / caso
    destino.mkdir(exist_ok=True)
    for nombre in ("ciudad.json", "barrios.json", "meta.json"):
        shutil.copyfile(salida / nombre, destino / nombre)


if __name__ == "__main__":
    temporal = Path(sys.argv[1]).resolve()
    sinteticos.construir_oro(temporal / "meses")
    exportar(temporal / "meses", "meses")
    construir_lanzamiento(temporal / "lanzamiento")
    exportar(temporal / "lanzamiento", "lanzamiento")
