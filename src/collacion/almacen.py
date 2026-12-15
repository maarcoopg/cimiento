"""Repositorio de datos (privado): estructura, revisiones inmutables y promoción atómica.

Estructura:
    bronze/openrta/capture_date=YYYY-MM-DD/rev=NN/{openrta.parquet, manifest.json}
    quarantine/openrta/capture_date=YYYY-MM-DD/rev=NN/{openrta.parquet, manifest.json}
    asignacion_barrio/capture_date=YYYY-MM-DD/rev=NN/cartografia=<version>/{asignacion.parquet, manifest.json}
    ops/pipeline_runs.jsonl         una línea por ejecución de la captura
    ops/calidad.jsonl               resumen de cada `dbt build`
    ops/ediciones.jsonl             ediciones del oro ya fijadas
    ediciones/mes=YYYY-MM/rev=NN/{ciudad,barrios,meta}.json
    .staging/                       (ignorado por git: temporales y cerrojo)

Reglas:
- Una captura solo «existe» si su directorio tiene `manifest.json`, que se escribe lo último.
- Nunca se sobrescribe una revisión: cada ejecución usa el siguiente `rev` libre de esa fecha
  (la numeración es común a bronce y cuarentena).
- Un directorio de revisión sin manifiesto es una promoción interrumpida: la siguiente
  ejecución lo aparta a `.staging/incompletas/` (nunca fue visible).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from collacion.errores import ErrorCaptura

FUENTE = "openrta"
ZONAS = {"bronze": Path("bronze") / FUENTE, "quarantine": Path("quarantine") / FUENTE}
ASIGNACION = Path("asignacion_barrio")
RE_FECHA = re.compile(r"^capture_date=(\d{4}-\d{2}-\d{2})$")
RE_REV = re.compile(r"^rev=(\d+)$")
MANIFIESTO = "manifest.json"
GITIGNORE_DATOS = ".staging/\n*.tmp\n"


@dataclass(frozen=True)
class Captura:
    zona: str
    fecha: str
    rev: int
    ruta: Path

    @property
    def manifiesto(self) -> dict:
        return json.loads((self.ruta / MANIFIESTO).read_text(encoding="utf-8"))


def ruta_relativa(zona: str, fecha: str, rev: int) -> Path:
    return ZONAS[zona] / f"capture_date={fecha}" / f"rev={rev:02d}"


def ruta_asignacion(fecha: str, rev: int, version: str) -> Path:
    return ASIGNACION / f"capture_date={fecha}" / f"rev={rev:02d}" / f"cartografia={version}"


class CerrojoOcupado(ErrorCaptura):
    pass


class Almacen:
    def __init__(self, raiz: Path):
        self.raiz = Path(raiz).resolve()
        self.staging = self.raiz / ".staging"
        self.runs = self.raiz / "ops" / "pipeline_runs.jsonl"

    def preparar(self) -> None:
        self.raiz.mkdir(parents=True, exist_ok=True)
        self.staging.mkdir(exist_ok=True)
        gi = self.raiz / ".gitignore"
        actual = gi.read_text(encoding="utf-8") if gi.exists() else ""
        if ".staging/" not in actual.splitlines():
            gi.write_text(
                actual + ("" if actual.endswith("\n") or not actual else "\n") + GITIGNORE_DATOS,
                encoding="utf-8",
                newline="\n",
            )

    @contextlib.contextmanager
    def cerrojo(self) -> Iterator[None]:
        """Un solo escritor también en local (en Actions lo garantiza `concurrency`)."""
        ruta = self.staging / "captura.lock"
        try:
            fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as e:
            raise CerrojoOcupado(
                "E_CERROJO", "hay otra captura en curso (.staging/captura.lock); si no es así, borra ese fichero"
            ) from e
        try:
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            yield
        finally:
            ruta.unlink(missing_ok=True)

    # ---- lectura -------------------------------------------------------------------------

    def _directorios_rev(self, zona: str) -> Iterator[tuple[str, int, Path]]:
        base = self.raiz / ZONAS[zona]
        if not base.is_dir():
            return
        for d_fecha in base.iterdir():
            m = RE_FECHA.match(d_fecha.name)
            if not (m and d_fecha.is_dir()):
                continue
            for d_rev in d_fecha.iterdir():
                r = RE_REV.match(d_rev.name)
                if r and d_rev.is_dir():
                    yield m.group(1), int(r.group(1)), d_rev

    def capturas(self, zona: str) -> list[Captura]:
        """Capturas visibles (con manifiesto) de una zona, en orden cronológico."""
        res = [Captura(zona, f, r, d) for f, r, d in self._directorios_rev(zona) if (d / MANIFIESTO).is_file()]
        return sorted(res, key=lambda c: (c.fecha, c.rev))

    def ultimas_validas(self, n: int) -> list[Captura]:
        return self.capturas("bronze")[-n:] if n > 0 else []

    def captura(self, zona: str, fecha: str, rev: int) -> Captura | None:
        d = self.raiz / ruta_relativa(zona, fecha, rev)
        return Captura(zona, fecha, rev, d) if (d / MANIFIESTO).is_file() else None

    def captura_por_ruta(self, ruta: str) -> Captura | None:
        partes = ruta.split("/")
        zona = next((z for z, base in ZONAS.items() if ruta.startswith(base.as_posix() + "/")), None)
        if zona is None or len(partes) < 2:
            return None
        mf, mr = RE_FECHA.match(partes[-2]), RE_REV.match(partes[-1])
        return self.captura(zona, mf.group(1), int(mr.group(1))) if mf and mr else None

    def leer_ejecuciones(self) -> list[dict]:
        return self.leer_ops(self.runs.name)

    def leer_ops(self, nombre: str) -> list[dict]:
        """Registros de `ops/<nombre>`, en orden. Las líneas ilegibles se saltan."""
        ruta = self.runs.parent / nombre
        if not ruta.is_file():
            return []
        res = []
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                registro = json.loads(linea)
            except json.JSONDecodeError:
                continue
            if isinstance(registro, dict):
                res.append(registro)
        return res

    def observaciones_efectivas(self, n: int) -> list[Captura]:
        """Una observación válida por fecha, las `n` fechas más recientes.

        Cuenta la primera aceptada del día (PLAN §2.1, docs/decisiones.md D5): una revisión válida
        o un «sin_cambios», que equivale a la captura que repite. Otra revisión solo la sustituye
        con un registro `supersede` explícito en ops/. Los días sin observación son desconocidos.
        Mismo criterio que el modelo dbt `observaciones`.
        """
        ejecuciones = self.leer_ejecuciones()
        sustituciones = {
            r["capture_date"]: r.get("rev")
            for r in sorted(ejecuciones, key=lambda r: (r.get("inicio_utc") or "", r.get("rev") or 0))
            if r.get("tipo") == "supersede" and r.get("estado") == "ok" and r.get("capture_date")
        }
        # Orden de cada candidata: sustitución explícita, momento de aceptación, revisión nueva, rev.
        candidatas: dict[str, list[tuple[tuple, Captura]]] = {}
        for c in self.capturas("bronze"):
            m = c.manifiesto
            aceptada = (m.get("liberacion") or {}).get("utc") or m.get("captura_utc") or ""
            orden = (sustituciones.get(c.fecha) != c.rev, aceptada, 0, c.rev)
            candidatas.setdefault(c.fecha, []).append((orden, c))
        for r in ejecuciones:
            fecha, ref = r.get("capture_date"), r.get("igual_a")
            if r.get("estado") == "sin_cambios" and fecha and ref:
                c = self.captura_por_ruta(ref)
                if c is not None and c.zona == "bronze":
                    candidatas.setdefault(fecha, []).append(((True, r.get("inicio_utc") or "", 1, c.rev), c))
        por_fecha = {f: min(cs, key=lambda x: x[0])[1] for f, cs in candidatas.items()}
        return [por_fecha[f] for f in sorted(por_fecha)[-n:]] if n > 0 else []

    def ordenes_asignados(self, c: Captura) -> dict[str, int]:
        """Cartografías con las que ya se asignó una captura, con su orden de activación."""
        manifiestos = (self.raiz / ruta_asignacion(c.fecha, c.rev, "x")).parent.glob(f"cartografia=*/{MANIFIESTO}")
        leidos = [json.loads(m.read_text(encoding="utf-8")) for m in manifiestos]
        return {m["version_cartografia"]: m["orden_cartografia"] for m in leidos}

    def siguiente_rev(self, fecha: str) -> int:
        usados = [r for zona in ZONAS for f, r, _ in self._directorios_rev(zona) if f == fecha]
        return max(usados) + 1 if usados else 0

    # ---- escritura -----------------------------------------------------------------------

    def barrer_incompletas(self) -> list[str]:
        """Aparta revisiones sin manifiesto (promociones interrumpidas). Devuelve sus rutas relativas."""
        apartadas = []
        for zona in ZONAS:
            for _f, _r, d in list(self._directorios_rev(zona)):
                if not (d / MANIFIESTO).is_file():
                    apartadas.append(self._apartar(d))
        return apartadas

    def apartar_asignaciones_incompletas(self) -> int:
        dirs = [d for d in (self.raiz / ASIGNACION).glob("capture_date=*/rev=*/cartografia=*") if d.is_dir()]
        return len([self._apartar(d) for d in dirs if not (d / MANIFIESTO).is_file()])

    def _apartar(self, d: Path) -> str:
        rel = d.relative_to(self.raiz).as_posix()
        destino = self.staging / "incompletas" / rel.replace("/", "__")
        destino.parent.mkdir(parents=True, exist_ok=True)
        if destino.exists():
            shutil.rmtree(destino)
        os.replace(d, destino)
        return rel

    def nuevo_staging(self, nombre: str, limpiar: bool = False) -> Path:
        d = self.staging / nombre
        if limpiar and d.exists():  # restos de una ejecución interrumpida con el mismo nombre
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=False)
        return d

    def promover(self, staging: Path, zona: str, fecha: str, rev: int, manifiesto: dict) -> Path:
        return self.promover_en(staging, ruta_relativa(zona, fecha, rev), manifiesto)

    def promover_en(self, staging: Path, relativa: Path, manifiesto: dict) -> Path:
        """Mueve el directorio preparado a su ruta final y escribe el manifiesto al final.

        `os.replace` de un directorio es atómico dentro del mismo sistema de ficheros; hasta que
        aparece el manifiesto la revisión no es visible para ningún lector.
        """
        final = self.raiz / relativa
        if final.exists():
            raise FileExistsError(f"la revisión {relativa.as_posix()} ya existe")
        final.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staging, final)
        try:
            self._escribir_manifiesto(final, manifiesto)
        except BaseException:
            # Sin manifiesto la revisión no es visible; se devuelve a staging para que no
            # quede un directorio a medias en el árbol que se versiona.
            (final / (MANIFIESTO + ".tmp")).unlink(missing_ok=True)
            os.replace(final, staging)
            raise
        return final

    def _escribir_manifiesto(self, destino: Path, manifiesto: dict) -> None:
        tmp = destino / (MANIFIESTO + ".tmp")
        tmp.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, destino / MANIFIESTO)

    def registrar_ejecucion(self, registro: dict) -> None:
        self.anotar_ops(self.runs.name, registro)

    def anotar_ops(self, nombre: str, registro: dict) -> None:
        ruta = self.runs.parent / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        linea = json.dumps(registro, ensure_ascii=False, sort_keys=True)
        with open(ruta, "a", encoding="utf-8", newline="\n") as f:
            f.write(linea + "\n")
