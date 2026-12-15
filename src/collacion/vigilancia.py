"""Vigilancia independiente: lee el `estado.json` publicado y abre o cierra un issue.

Se ejecuta en el repo público de código (.github/workflows/vigilancia.yml), fuera de la tubería, para
que avise aunque esta no llegue ni a arrancar. Solo usa la biblioteca estándar: no instala nada.

    PYTHONPATH=src python -m collacion.vigilancia

Abre un único issue `pipeline-fallo` si el último éxito supera 36 h o si el estado no se puede leer, y
lo cierra al recuperarse. Mientras el repo de publicación no exista, no hace nada.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

API = "https://api.github.com"
REPO_PUBLICO = "maarcoopg/collacion-publico"
URL_ESTADO = f"https://raw.githubusercontent.com/{REPO_PUBLICO}/main/estado.json"
ETIQUETA = "pipeline-fallo"
# Distingue los issues de la vigilancia de los que alguien abra a mano con la misma etiqueta.
MARCA = "<!-- collacion:vigilancia -->"
MAX_HORAS = 36
MAX_BYTES = 100_000

MARGEN_RELOJ = dt.timedelta(minutes=10)
AUTOR = "github-actions[bot]"
ESQUEMA = Path(__file__).resolve().parents[2] / "contracts" / "estado" / "v1" / "estado.schema.json"
TIPOS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
ANOTACIONES = {"$schema", "$defs", "title", "description"}

# (método, url, cuerpo) -> (código HTTP, cuerpo). Código 0: no hubo respuesta.
Peticion = Callable[[str, str, dict | None], tuple[int, bytes]]


def cumple(x, esquema: dict, raiz: dict) -> bool:
    """Valida contra el subconjunto de JSON Schema que usa el contrato (aquí no se instala jsonschema)."""
    if "type" in esquema:
        tipo = TIPOS[esquema["type"]]
        if not isinstance(x, tipo) or (tipo is int and isinstance(x, bool)):
            return False
    for clave, v in esquema.items():
        match clave:
            case "const":
                bien = type(x) is type(v) and x == v
            case "enum":
                bien = x in v
            case "pattern":
                bien = "\n" not in x and re.search(v, x) is not None
            case "minimum":
                bien = x >= v
            case "maxItems":
                bien = len(x) <= v
            case "items":
                bien = all(cumple(e, v, raiz) for e in x)
            case "required":
                bien = set(v) <= set(x)
            case "properties":
                bien = all(cumple(x[k], s, raiz) for k, s in v.items() if k in x)
            case "additionalProperties" if v is False:
                bien = set(x) <= set(esquema["properties"])
            case "anyOf":
                bien = any(cumple(x, s, raiz) for s in v)
            case "$ref":
                bien = cumple(x, raiz["$defs"][v.removeprefix("#/$defs/")], raiz)
            case "type":
                bien = True
            case _ if clave in ANOTACIONES:
                bien = True
            case _:
                raise NotImplementedError(f"regla del contrato sin implementar: {clave}")
        if not bien:
            return False
    return True


def _fechas_coherentes(doc: dict, ahora: dt.datetime) -> bool:
    """Fechas que existen, ninguna futura y días consecutivos. Lanza ValueError si alguna no existe."""
    limite = ahora + MARGEN_RELOJ
    generado = dt.datetime.fromisoformat(doc["generado_utc"])
    exito = dt.datetime.fromisoformat(doc["ultimo_exito_utc"] or doc["generado_utc"])
    dias = [dt.date.fromisoformat(d["fecha"]) for d in doc["dias"]]
    fuente = [dt.date.fromisoformat(doc["fecha_fuente"])] if doc["fecha_fuente"] else []
    return (
        max(generado, exito) <= limite
        and exito <= generado + MARGEN_RELOJ
        and all(f <= limite.date() for f in dias + fuente)
        and all(b - a == dt.timedelta(days=1) for a, b in pairwise(dias))
    )


def evaluar(codigo: int, cuerpo: bytes, ahora: dt.datetime) -> str | None:
    """Motivo del fallo, o None si todo va bien. Nunca copia texto del fichero: solo fechas validadas."""
    if codigo != 200:
        return f"No se ha podido leer `estado.json` (HTTP {codigo or 'sin respuesta'})."
    esquema = json.loads(ESQUEMA.read_text(encoding="utf-8"))
    try:
        doc = json.loads(cuerpo)
        valido = cumple(doc, esquema, esquema) and _fechas_coherentes(doc, ahora)
    except (ValueError, RecursionError):  # RecursionError: JSON con miles de niveles
        valido = False
    if not valido:
        return "`estado.json` está corrupto o no cumple su contrato."
    exito = doc["ultimo_exito_utc"]
    if exito is None:
        return "`estado.json` todavía no registra ninguna ejecución completa con éxito."
    if ahora - dt.datetime.fromisoformat(exito) > dt.timedelta(hours=MAX_HORAS):
        return f"El último éxito es de {exito}, hace más de {MAX_HORAS} h."
    return None


def _api(pedir: Peticion, metodo: str, ruta: str, cuerpo: dict | None = None):
    codigo, respuesta = pedir(metodo, f"{API}/{ruta}", cuerpo)
    if not 200 <= codigo < 300:
        raise RuntimeError(f"la API de GitHub ha respondido {codigo} a {metodo}")
    return json.loads(respuesta)


def abiertos(pedir: Peticion, repo: str) -> list[int]:
    """Issues propios: con la marca y escritos por el workflow. Cualquiera puede copiar la marca en el suyo."""
    res, pagina = [], 1
    while True:
        lote = _api(pedir, "GET", f"repos/{repo}/issues?state=open&labels={ETIQUETA}&per_page=100&page={pagina}")
        res += [
            i["number"]
            for i in lote
            if "pull_request" not in i
            and MARCA in (i.get("body") or "")
            and (i.get("user") or {}).get("login") == AUTOR
        ]
        if len(lote) < 100:
            return res
        pagina += 1


def vigilar(pedir: Peticion, repo: str, ahora: dt.datetime, activa: bool = False) -> str:
    """Una pasada. `activa`: el repo público ya está en marcha, así que su desaparición también es un fallo."""
    if not activa and pedir("GET", f"{API}/repos/{REPO_PUBLICO}", None)[0] == 404:
        return f"{REPO_PUBLICO} todavía no existe: nada que vigilar."
    motivo = evaluar(*pedir("GET", URL_ESTADO, None), ahora)
    issues = abiertos(pedir, repo)
    if motivo is None:
        for n in issues:
            texto = "La tubería se ha recuperado: `estado.json` vuelve a tener un éxito reciente."
            _api(pedir, "POST", f"repos/{repo}/issues/{n}/comments", {"body": texto})
            _api(pedir, "PATCH", f"repos/{repo}/issues/{n}", {"state": "closed", "state_reason": "completed"})
        return f"Correcto. Issues cerrados: {len(issues)}."
    if issues:
        return f"Sigue fallando, con el issue ya abierto. {motivo}"
    cuerpo = (
        f"{motivo}\n\nQué hacer: [docs/operacion.md](https://github.com/{repo}/blob/main/docs/operacion.md). "
        f"Este issue se cierra solo cuando la tubería se recupera.\n\n{MARCA}"
    )
    _api(
        pedir,
        "POST",
        f"repos/{repo}/issues",
        {
            "title": "La tubería diaria no tiene un éxito reciente",
            "body": cuerpo,
            "labels": [ETIQUETA],
            "assignees": [repo.split("/")[0]],  # para que llegue el aviso aunque no siga el repo
        },
    )
    return f"Issue abierto. {motivo}"


def peticion_real(token: str, espera_s: float = 10) -> Peticion:
    def pedir(metodo: str, url: str, cuerpo: dict | None) -> tuple[int, bytes]:
        cabeceras = {"User-Agent": "collacion-vigilancia"}
        if url.startswith(API + "/"):  # el token solo viaja a la API
            cabeceras |= {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        codigo = 0
        for intento in range(3 if metodo == "GET" else 1):  # repetir un POST podría duplicar el issue
            if intento:
                time.sleep(espera_s)
            try:
                peticion = urllib.request.Request(url, data=datos, headers=cabeceras, method=metodo)
                with urllib.request.urlopen(peticion, timeout=30) as r:
                    return r.status, r.read(None if url.startswith(API) else MAX_BYTES)
            except urllib.error.HTTPError as e:
                codigo = e.code
                if codigo < 500 and codigo != 429:
                    break
            except OSError:
                codigo = 0
        return codigo, b""

    return pedir


def main() -> int:
    pedir = peticion_real(os.environ["GITHUB_TOKEN"])
    activa = os.environ.get("VIGILANCIA_ACTIVA", "").lower() == "true"
    try:
        print(vigilar(pedir, os.environ["GITHUB_REPOSITORY"], dt.datetime.now(dt.UTC), activa))
    except RuntimeError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
