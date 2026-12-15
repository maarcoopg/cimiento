"""Contenido del repo público `collacion-publico`: `estado.json` y la edición vigente del oro.

Solo prepara y comprueba ficheros en un directorio. El commit y el push los hace el workflow, el
único que ve la clave y solo en el paso que sube (datos-plantilla/.github/workflows/captura.yml).
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

from collacion import ediciones, estado, oro
from collacion.almacen import Almacen
from collacion.errores import ErrorCaptura

ESTADO = "estado.json"
ORO = tuple(f"oro/{n}" for n in ediciones.FICHEROS)
# De quien mantiene el repo público: se respetan y nunca se escriben desde aquí.
A_MANO = frozenset({"README.md", "LICENSE"})


def _elementos(destino: Path) -> dict[str, Path]:
    return {
        p.relative_to(destino).as_posix(): p
        for p in destino.rglob("*")
        if p.relative_to(destino).parts[0] != ".git" and (p.is_symlink() or not p.is_dir())
    }


def _rechazar_ajenos(destino: Path) -> set[str]:
    elementos = _elementos(destino)
    ajenos = set(elementos) - {ESTADO, *ORO, *A_MANO}
    if ajenos or any(p.is_symlink() for p in destino.rglob("*")):
        raise ErrorCaptura("E_LISTA_BLANCA", f"hay {len(ajenos)} ficheros fuera de la lista blanca, o enlaces")
    return set(elementos) - A_MANO


def comprobar(destino: Path) -> None:
    """Última barrera antes de subir: ficheros permitidos, esquemas, deducción y conjunto coherente."""
    presentes = _rechazar_ajenos(destino)
    try:
        doc = json.loads((destino / ESTADO).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErrorCaptura("E_ESTADO", "estado.json falta o no es JSON") from e
    estado.validar(doc)
    if doc["oro"]["edicion"] is None:
        if presentes != {ESTADO}:
            raise ErrorCaptura("E_CONJUNTO", "hay ficheros de oro y estado.json no declara ninguna edición")
        return
    oro.comprobar(destino / "oro")
    docs = {n: json.loads((destino / "oro" / n).read_text(encoding="utf-8")) for n in ediciones.FICHEROS}
    oro.validar(docs)
    ultimo = docs["ciudad.json"]["meses"][-1]
    if (ultimo["mes"], ultimo["provisional"]) != (doc["oro"]["edicion"], doc["oro"]["provisional"]):
        raise ErrorCaptura("E_CONJUNTO", "el oro no es el de la edición que declara estado.json")


def preparar(datos: Path, destino: Path, *, ahora: dt.datetime | None = None) -> dict:
    """Deja en `destino` (el clon del repo público) lo publicable, sin tocar A_MANO. Devuelve estado.json."""
    if not destino.is_dir():
        raise ErrorCaptura("E_DESTINO", "el directorio de destino no existe")
    _rechazar_ajenos(destino)
    alm = Almacen(datos)
    doc = estado.componer(datos, ahora=ahora)
    edicion = ediciones.vigente(alm)
    contenidos = ediciones.leer(alm, edicion) if edicion else {}
    if (destino / "oro").exists():
        shutil.rmtree(destino / "oro")
    for nombre, contenido in contenidos.items():
        (destino / "oro").mkdir(exist_ok=True)
        (destino / "oro" / nombre).write_bytes(contenido)
    (destino / ESTADO).write_bytes(oro.serializar(doc, indent=2))
    comprobar(destino)
    return doc
