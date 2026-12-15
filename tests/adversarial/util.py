"""Utilidades de las pruebas adversariales (F3): ejecutar capturas malas y auditar el resultado.

`ejecutar` llama a `captura.capturar` con una fuente sintética (JSON o bytes arbitrarios) y,
tras CADA ejecución, comprueba los invariantes del criterio de F3:

- nada malo en bronce (contenido del Parquet conforme al contrato);
- toda cuarentena lleva motivo;
- ninguna revisión visible sin manifiesto, ni cerrojo, ni staging sobrante;
- ni la salida, ni ops, ni los manifiestos (ni los de la rama geo) contienen PII, códigos o coordenadas.
Todos los datos son ficticios (ver tests/conftest.py).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path

import duckdb

from collacion import captura
from collacion.almacen import MANIFIESTO, ZONAS, Almacen
from collacion.contrato import cargar_contrato
from tests.conftest import EMAIL_FALSO, TELEFONO_FALSO, generar_filas

CONTRATO = cargar_contrato()
BASE = dt.datetime(2026, 12, 14, 14, 0, tzinfo=dt.UTC)

# Textos que jamás pueden aparecer en salida, ops ni manifiestos (valores ficticios del conftest
# y de estas pruebas). Independientes de `privacidad.py`: no se fía del código bajo prueba.
PROHIBIDOS = (
    EMAIL_FALSO,
    TELEFONO_FALSO,
    "600 111 222",
    "VUT/XX/",
    "Calle Ficticia",
    "Titular Ficticio",
    "0000000AA0000A0001AA",
    "Piso ficticio",
    "4142000",
    "235001,5",
    "soporte.ficticio@example.com",
    "PII-ficticia",
)


def dia(n: int, hora: int = 14) -> dt.datetime:
    return (BASE + dt.timedelta(days=n)).replace(hour=hora)


def descargador_de(contenido: bytes, **meta_extra):
    def descargador(url, destino: Path) -> dict:
        destino.write_bytes(contenido)
        meta = {
            "url": url,
            "sha256": hashlib.sha256(contenido).hexdigest(),
            "bytes_recibidos": len(contenido),
        }
        return meta | meta_extra

    return descargador


def a_bytes(fuente) -> bytes:
    if isinstance(fuente, bytes):
        return fuente
    return json.dumps(fuente, ensure_ascii=False).encode("utf-8")


def ejecutar(datos: Path, fuente, ahora: dt.datetime, *, auditar: bool = True, consultas=None, **meta) -> dict:
    """Una captura completa con la fuente dada (lista de filas o bytes) y auditoría posterior."""
    r = captura.capturar(
        datos,
        descargador=descargador_de(a_bytes(fuente), **meta),
        consultas=consultas or (lambda: {"fecha_fuente": None}),
        ahora=ahora,
    )
    if auditar:
        auditar_datos(datos, r)
    return r


def base_buena(datos: Path, dias: int = 1) -> list[dict]:
    """Deja `dias` capturas válidas del conjunto base (historia sobre la que juzgar la mala)."""
    filas = generar_filas()
    for n in range(dias):
        r = ejecutar(datos, filas, dia(n - dias))
        assert r["estado"] in ("ok", "sin_cambios"), r
    return filas


def n_bronce(datos: Path) -> int:
    return len(Almacen(datos).capturas("bronze"))


def n_cuarentena(datos: Path) -> int:
    return len(Almacen(datos).capturas("quarantine"))


def runs(datos: Path) -> list[dict]:
    ruta = datos / "ops" / "pipeline_runs.jsonl"
    return [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()] if ruta.exists() else []


# ---- auditoría ---------------------------------------------------------------------------------


def _textos_publicables(datos: Path, resultado: dict | None) -> dict[str, str]:
    """Todo lo que no es dato en bruto: ops, manifiestos (también los de la rama geo) y el resultado."""
    textos: dict[str, str] = {}
    ops = datos / "ops" / "pipeline_runs.jsonl"
    if ops.exists():
        textos["ops"] = ops.read_text(encoding="utf-8")
    for zona in ZONAS:
        for m in (datos / ZONAS[zona]).rglob(MANIFIESTO) if (datos / ZONAS[zona]).exists() else []:
            textos[str(m.relative_to(datos))] = m.read_text(encoding="utf-8")
    if resultado is not None:
        textos["resultado"] = json.dumps(resultado, ensure_ascii=False)
    if (datos / ".git").exists():
        r = subprocess.run(
            ["git", "-C", str(datos), "ls-tree", "-r", "--name-only", "refs/heads/geo"], capture_output=True, text=True
        )
        if r.returncode == 0:
            for ruta in r.stdout.split():
                assert ruta.startswith("geo/") and ruta.endswith(("geo.parquet", "manifest.json")), ruta
                if ruta.endswith(".json"):
                    blob = subprocess.run(
                        ["git", "-C", str(datos), "show", f"refs/heads/geo:{ruta}"], capture_output=True, text=True
                    )
                    textos[f"geo:{ruta}"] = blob.stdout
    return textos


def sin_pii(textos: dict[str, str]) -> None:
    for donde, texto in textos.items():
        for p in PROHIBIDOS:
            assert p not in texto, f"{p!r} aparece en {donde}"


def auditar_datos(datos: Path, resultado: dict | None = None, *, permitir_incompletas: bool = False) -> None:
    alm = Almacen(datos)
    permitidas = set(CONTRATO["columns"])
    # 1. Bronce: solo lo bueno.
    for c in alm.capturas("bronze"):
        m = c.manifiesto
        assert m["estado"] == "valida" and m["motivos"] == [], f"bronce con estado/motivos raros: {m['motivos']}"
        con = duckdb.connect()
        ruta = (c.ruta / "openrta.parquet").as_posix().replace("'", "''")
        con.execute(f"create view b as select * from read_parquet('{ruta}', hive_partitioning=false)")
        cols = {r[0] for r in con.execute("describe b").fetchall()}
        assert cols <= permitidas, f"columnas fuera de la lista blanca en bronce: {sorted(cols - permitidas)}"
        assert not ({"coord_x", "coord_y"} & cols)
        if "liberada_de" in m:
            continue  # liberada a mano: el contenido ya se juzgó como cuarentena
        n = con.execute("select count(*) from b").fetchone()[0]
        assert n > 0, "bronce vacío"
        dup = con.execute("select count(*) - count(distinct upper(trim(registration_code))) from b").fetchone()[0]
        assert dup == 0, "bronce con registration_code duplicados"
        for col, spec in CONTRATO["columns"].items():
            if not spec.get("nullable", True):
                assert con.execute(f'select count(*) from b where "{col}" is null').fetchone()[0] == 0, col
        assert con.execute("select count(*) from b where srid is not null and srid <> '25830'").fetchone()[0] == 0
        assert con.execute("select count(*) from b where province_id <> 11").fetchone()[0] == 0
        con.close()
    # 2. Cuarentena: siempre con motivo.
    for c in alm.capturas("quarantine"):
        m = c.manifiesto
        assert m["estado"] == "cuarentena" and m["motivos"], "cuarentena sin motivo"
    # 3. Nada a medias ni sobrante.
    if not permitir_incompletas:
        for zona in ZONAS:
            for _f, _r, d in alm._directorios_rev(zona):
                assert (d / MANIFIESTO).is_file(), f"revisión sin manifiesto visible como directorio: {d}"
    assert not (alm.staging / "captura.lock").exists(), "cerrojo sin liberar"
    sobrantes = [p.name for p in alm.staging.iterdir() if p.name != "incompletas"]
    assert not sobrantes, f"staging sobrante: {sobrantes}"
    # 4. Privacidad de todo lo publicable.
    sin_pii(_textos_publicables(datos, resultado))
