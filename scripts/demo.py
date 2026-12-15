"""Demostración de una orden: todo el recorrido con datos sintéticos, sin claves ni datos reales.

    python scripts/demo.py          (macOS y Linux: python3)

Crea su propio entorno en `.demo/` y encadena las piezas reales del proyecto: captura con una fuente
falsa (bronce), `dbt build` (plata y oro), exportación del oro con sus controles y la web, que enseña
esos ficheros rotulados como ejemplo. Solo usa la red para instalar dependencias. Borrar `.demo/` y
`web/node_modules/` lo deja todo como estaba.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DEMO = RAIZ / ".demo"
VENV = DEMO / "venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
DATOS, ORO, PLATA, REGISTROS = DEMO / "datos", DEMO / "oro", DEMO / "plata.duckdb", DEMO / "registros"
LOCK = RAIZ / "requirements" / "dev.lock"  # con pytest: la historia sintética es la de las pruebas
WEB = RAIZ / "web"
VITE = WEB / "node_modules" / "vite" / "bin" / "vite.js"
PYTHON_MIN = (3, 12)
NODE_MIN = (22, 18)  # `engines` de web/package.json
RUTA_MAX_WINDOWS = 80  # hay dependencias con rutas internas de unos 175 caracteres, y el límite clásico es 260


class Fallo(Exception):
    """Error con un mensaje que ya dice qué hacer."""


def entorno() -> dict[str, str]:
    """Variables de los procesos hijos. Nada de lo que tuviera puesto quien ejecuta puede desviar las rutas."""
    limpio = {k: v for k, v in os.environ.items() if not k.startswith(("COLLACION_", "DBT_", "PYTHON", "VITE_"))}
    return limpio | {
        "COLLACION_DATOS": str(DATOS),
        "COLLACION_PLATA": str(PLATA),
        "COLLACION_ORO_DEMO": str(ORO),
        "DBT_TARGET_PATH": str(DEMO / "target"),
        "DBT_LOG_PATH": str(REGISTROS),
        "DO_NOT_TRACK": "1",
        "PYTHONUTF8": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        # Los datos están dentro de este clon: sin esto, la captura lo tomaría por el repo de datos
        # y crearía en él la rama `geo`.
        "GIT_CEILING_DIRECTORIES": str(DEMO),
        "VITE_CASO": "demo",
    }


def ejecutar(nombre: str, *orden: str | Path, cwd: Path = RAIZ) -> str:
    """Ejecuta y guarda la salida en `.demo/registros/`; si falla, enseña el final."""
    registro = REGISTROS / f"{nombre}.log"
    inicio = time.monotonic()
    with open(registro, "wb") as salida:
        proceso = subprocess.Popen(
            [str(o) for o in orden],
            cwd=cwd,
            env=entorno(),
            stdin=subprocess.DEVNULL,
            stdout=salida,
            stderr=subprocess.STDOUT,
        )
        try:
            while True:
                try:
                    codigo = proceso.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    print(f"  sigue en marcha: {nombre}, {time.monotonic() - inicio:.0f} s", flush=True)
        except BaseException:
            parar(proceso)
            raise
    texto = registro.read_text(encoding="utf-8", errors="replace")
    if codigo:
        final = "\n".join(texto.splitlines()[-25:])
        raise Fallo(f"«{nombre}» ha terminado con error {codigo}. Registro completo: {registro}\n\n{final}")
    return texto


def version_node() -> tuple[int, ...] | None:
    node = shutil.which("node")
    if not node or not shutil.which("npm"):
        return None
    texto = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    m = re.match(r"v(\d+)\.(\d+)", texto)
    return tuple(map(int, m.groups())) if m else None


def puerto_ocupado(puerto: int) -> bool:
    try:
        with socket.create_connection(("localhost", puerto), timeout=1):
            return True
    except OSError:
        return False


def preparar_python() -> str:
    """Entorno propio con las versiones fijadas (y comprobadas por hash). Se reutiliza si no han cambiado."""
    huella = hashlib.sha256(LOCK.read_bytes() + (RAIZ / "pyproject.toml").read_bytes() + str(RAIZ).encode())
    huella.update(sys.version.encode())
    marca = VENV / "demo-instalada"
    if marca.is_file() and marca.read_text(encoding="utf-8") == huella.hexdigest():
        return "ya estaba instalado"
    if VENV.exists():
        shutil.rmtree(VENV)
    try:
        ejecutar("venv", sys.executable, "-m", "venv", VENV)
    except Fallo as e:
        raise Fallo(f"{e}\n\nEn Debian o Ubuntu suele faltar el paquete python3-venv.") from None
    ejecutar("pip", PY, "-m", "pip", "install", "--require-hashes", "-r", LOCK)
    ejecutar("pip-collacion", PY, "-m", "pip", "install", "--no-deps", "--no-build-isolation", "-e", RAIZ)
    marca.write_text(huella.hexdigest(), encoding="utf-8")
    return "dependencias instaladas en .demo/venv"


def bronce() -> str:
    ejecutar("bronce", PY, "-m", "tests.sinteticos", "--oro", DATOS)
    lineas = (DATOS / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8").splitlines()
    estados = [json.loads(linea)["estado"] for linea in lineas]
    capturas = len(list((DATOS / "bronze").rglob("manifest.json")))
    resumen = ", ".join(f"{estados.count(e)} {e}" for e in dict.fromkeys(estados))
    return f"{len(estados)} ejecuciones de la captura ({resumen}); {capturas} capturas archivadas"


def dbt() -> str:
    salida = ejecutar(
        "dbt", PY, "-m", "dbt.cli.main", "--no-use-colors", "build", "--project-dir", "dbt", "--profiles-dir", "dbt"
    )
    m = re.search(r"PASS=(\d+) WARN=(\d+) ERROR=(\d+)", salida)
    cuenta = f"{m[1]} pasos correctos, {m[2]} avisos, {m[3]} errores" if m else "correcto"
    return f"modelos y tests: {cuenta}; base en .demo/plata.duckdb"


def oro() -> str:
    """Vuelve a construir en un temporal, como en producción, y solo escribe si pasa todos los controles."""
    ejecutar("oro", PY, "-m", "collacion", "exportar-oro", "--datos", DATOS, "--salida", ORO)
    ejecutar("comprobar-oro", PY, "-m", "collacion", "comprobar-oro", "--salida", ORO)
    ciudad = json.loads((ORO / "ciudad.json").read_text(encoding="utf-8"))
    barrios = json.loads((ORO / "barrios.json").read_text(encoding="utf-8"))
    lineas = ["ciudad.json, barrios.json y meta.json en .demo/oro"]
    for c, b in zip(ciudad["meses"], barrios["meses"], strict=True):
        if c["estado"] == "sin_dato":
            lineas.append(f"  {c['mes']}: sin ninguna observación válida; no se rellena")
            continue
        lineas.append(
            f"  {c['mes']}: {c['viviendas'].get('valor', 'suprimido')} viviendas; celdas de barrio:"
            f" {len(b['publicados'])} publicadas y {len(b['suprimidos'])} suprimidas"
        )
    return "\n".join(lineas)


def construir_web() -> str:
    npm, node = shutil.which("npm"), shutil.which("node")
    ejecutar("npm", npm, "ci", "--no-audit", "--no-fund", cwd=WEB)
    # Lo mismo que `npm run ejemplo`, sin npm en medio para poder parar el servidor limpiamente.
    ejecutar("web", node, VITE, "build", "--mode", "ejemplo", cwd=WEB)
    return "construida en web/dist-ejemplo"


def servir(puerto: int) -> subprocess.Popen:
    """Arranca la web y comprueba que sirve justo los ficheros que acaba de escribir la tubería."""
    with open(REGISTROS / "servidor.log", "w", encoding="utf-8") as registro:
        servidor = subprocess.Popen(
            [shutil.which("node"), str(VITE), "preview", "--mode", "ejemplo", "--port", str(puerto)],
            cwd=WEB,
            env=entorno(),
            stdin=subprocess.DEVNULL,
            stdout=registro,
            stderr=subprocess.STDOUT,
        )
    try:
        local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        limite = time.monotonic() + 30
        while not puerto_ocupado(puerto):
            if servidor.poll() is not None or time.monotonic() > limite:
                raise Fallo(f"la web no ha arrancado. Registro: {REGISTROS / 'servidor.log'}")
            time.sleep(0.2)
        for nombre in ("ciudad.json", "barrios.json", "meta.json"):
            with local.open(f"http://localhost:{puerto}/ejemplo/demo/oro/{nombre}", timeout=10) as r:
                if r.read() != (ORO / nombre).read_bytes():
                    raise Fallo(f"la web no sirve el {nombre} recién generado")
    except BaseException:
        parar(servidor)
        raise
    return servidor


def parar(proceso: subprocess.Popen) -> None:
    proceso.terminate()
    try:
        proceso.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proceso.kill()


def paso(titulo: str, accion) -> None:
    print(f"\n== {titulo}", flush=True)
    inicio = time.monotonic()
    resultado = accion()
    print(f"{resultado}\n({time.monotonic() - inicio:.0f} s)", flush=True)


def demo(args: argparse.Namespace) -> None:
    inicio = time.monotonic()
    con_web = not args.sin_web
    if con_web:
        node = version_node()
        if node is None or node < NODE_MIN:
            minimo = ".".join(map(str, NODE_MIN))
            tiene = "no está instalado" if node is None else f"es la versión {'.'.join(map(str, node))}"
            aviso = f"Node {tiene} y la web necesita Node {minimo} o posterior con npm (https://nodejs.org)."
            if args.comprobar:
                raise Fallo(aviso)
            print(f"AVISO: {aviso}\nLa demo sigue sin la web: verás los JSON. Al instalarlo, repite la orden.")
            con_web = False
        elif puerto_ocupado(args.puerto):
            raise Fallo(f"el puerto {args.puerto} está ocupado. Elige otro con --puerto.")

    REGISTROS.mkdir(parents=True, exist_ok=True)
    for resto in (DATOS, ORO):
        if resto.exists():
            shutil.rmtree(resto)
    PLATA.unlink(missing_ok=True)

    if os.name == "nt" and len(str(RAIZ)) > RUTA_MAX_WINDOWS:
        print(
            "AVISO: la ruta de este clon es larga. Si falla la instalación, clónalo en una más corta (C:\\collacion)."
        )
    print("Todos los datos son sintéticos: ninguna cifra es real.")
    paso("1. Entorno de Python (la primera vez descarga unos 170 MB)", preparar_python)
    paso("2. Bronce: captura diaria con una fuente falsa", bronce)
    paso("3. Plata y oro: dbt build", dbt)
    paso("4. Exportación del oro: esquemas, privacidad y ataque de deducción", oro)
    if not con_web:
        print(f"\nTerminado en {time.monotonic() - inicio:.0f} s, sin la web.")
        return
    paso("5. Web con esos datos", construir_web)
    servidor = servir(args.puerto)
    try:
        url = f"http://localhost:{args.puerto}/"
        print(f"\nTerminado en {time.monotonic() - inicio:.0f} s. Comprobado: la web sirve los JSON del paso 4.")
        if args.comprobar:
            return
        print(f"Abre {url} (Ctrl+C para parar).", flush=True)
        if not args.sin_navegador:
            webbrowser.open(url)
        while servidor.poll() is None:
            time.sleep(0.5)
        raise Fallo(f"la web se ha parado sola. Registro: {REGISTROS / 'servidor.log'}")
    except KeyboardInterrupt:
        print("\nWeb parada.")
    finally:
        parar(servidor)


def main() -> int:
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Todo el recorrido con datos sintéticos: bronce, dbt, oro y web.")
    parser.add_argument("--puerto", type=int, default=5189, help="puerto de la web (por defecto, 5189)")
    parser.add_argument("--sin-navegador", action="store_true", help="no abre el navegador")
    parser.add_argument("--sin-web", action="store_true", help="termina en los JSON del oro; no necesita Node")
    parser.add_argument("--comprobar", action="store_true", help="comprueba que la web sirve los datos y termina")
    args = parser.parse_args()
    if sys.version_info < PYTHON_MIN:
        print(f"Hace falta Python {'.'.join(map(str, PYTHON_MIN))} o posterior.", file=sys.stderr)
        return 1
    try:
        demo(args)
    except Fallo as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrumpido.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
