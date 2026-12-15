"""Producción (F7): modelado que no pierde capturas, cadencia de ediciones, estado.json y publicación."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from collacion import calidad, cli, ediciones, estado, oro, publicacion
from collacion.almacen import Almacen
from collacion.captura import sustituir_revision
from collacion.errores import ErrorCaptura
from tests.sinteticos import FECHAS_ORO, construir, ejecutar_fecha, filas_oro
from tests.test_plata import RAIZ

PLANTILLA = RAIZ / "datos-plantilla" / ".github" / "workflows" / "captura.yml"
CLAVE = "COLLACION_PUBLICO_CLAVE"


def utc(fecha: str, hora: int = 15) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(fecha), dt.time(hora), tzinfo=dt.UTC)


def capturar(datos: Path, desde: str, hasta: str) -> None:
    for fecha in FECHAS_ORO:
        if desde <= fecha <= hasta:
            r = ejecutar_fecha(datos, dt.date.fromisoformat(fecha), 14, filas_oro(fecha))
            assert r["estado"] in ("ok", "sin_cambios")


def arbol(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes() for p in raiz.rglob("*") if p.is_file()}


# ---- cadencia ----------------------------------------------------------------------------------


def calendario(cerrado: str | None, en_curso: str, hasta: str, primero: str = "2026-12") -> dict:
    return {"primer_mes": primero, "mes_cerrado": cerrado, "mes_en_curso": en_curso, "datos_hasta": hasta}


DIC_PROV, DIC = {"mes": "2026-12", "provisional": True}, {"mes": "2026-12", "provisional": False}


@pytest.mark.parametrize(
    ("ultima", "cal", "toca"),
    [
        (None, calendario(None, "2026-12", "2026-12-15"), DIC_PROV),
        (None, calendario(None, "2026-12", "2026-12-24"), DIC_PROV),
        # Demasiado cerca de la definitiva: compararlas mostraría los movimientos de pocos días.
        (None, calendario(None, "2026-12", "2026-12-25"), None),
        # Solo el primer mes de la historia puede salir como provisional.
        (None, calendario(None, "2027-01", "2027-01-01"), None),
        (None, calendario("2026-12", "2027-01", "2027-01-02"), DIC),
        (DIC_PROV, calendario(None, "2026-12", "2026-12-16"), None),
        (DIC_PROV, calendario(None, "2027-01", "2027-01-01"), None),
        (DIC_PROV, calendario("2026-12", "2027-01", "2027-01-02"), DIC),
        (DIC, calendario("2026-12", "2027-01", "2027-01-20"), None),
        (DIC, calendario("2026-12", "2027-02", "2027-02-01"), None),
        (DIC, calendario("2027-01", "2027-02", "2027-02-02"), {"mes": "2027-01", "provisional": False}),
        # Una corrección que reabre un mes no hace retroceder la edición.
        (DIC, calendario(None, "2026-12", "2026-12-31"), None),
    ],
)
def test_decidir_edicion(ultima, cal, toca):
    assert ediciones.decidir(ultima, cal) == toca


@pytest.fixture(scope="module")
def recorrido(tmp_path_factory) -> tuple[Path, dict]:
    """De la edición provisional a la mensual de enero, con marzo ya empezado."""
    datos = tmp_path_factory.mktemp("prod") / "datos"
    datos.mkdir()
    pasos: dict = {}
    capturar(datos, "2026-01-14", "2026-01-15")
    pasos["modelado"] = calidad.modelar(datos, ahora=utc("2026-01-15"))
    pasos["provisional"] = ediciones.generar(datos, ahora=utc("2026-01-15"))
    pasos["repetida"] = ediciones.generar(datos, ahora=utc("2026-01-16"))
    pasos["guardado"] = arbol(datos / "ediciones")
    capturar(datos, "2026-01-30", "2026-03-03")
    calidad.modelar(datos, ahora=utc("2026-03-03"))
    pasos["mensual"] = ediciones.generar(datos, ahora=utc("2026-03-03"))
    return datos, pasos


def test_cadencia_de_punta_a_punta(recorrido):
    datos, pasos = recorrido
    assert (pasos["modelado"]["estado"], pasos["modelado"]["fallos"]) == ("ok", 0)
    assert pasos["provisional"]["estado"] == "ok" and pasos["provisional"]["provisional"]
    assert pasos["repetida"] == {"estado": "sin_edicion", "vigente": "2026-01"}
    mensual = pasos["mensual"]
    assert (mensual["mes"], mensual["rev"], mensual["provisional"]) == ("2026-01", 1, False)
    # La provisional guardada no cambia, y la mensual no enseña nada de marzo.
    ahora = arbol(datos / "ediciones")
    assert all(ahora[k] == v for k, v in pasos["guardado"].items())
    ficheros = ediciones.leer(Almacen(datos), mensual)
    assert not any(b"2026-03" in c or b"2026-02" in c for c in ficheros.values())
    (enero,) = json.loads(ficheros["ciudad.json"])["meses"]
    assert enero["bajas_cerradas"] and not enero["provisional"] and enero["viviendas"]["valor"] == 119
    assert enero["fecha_observacion"] == "2026-01-30" == mensual["datos_hasta"]


def test_rehacer_exige_motivo_y_lo_registra(recorrido, tmp_path, capsys):
    datos = tmp_path / "datos"
    shutil.copytree(recorrido[0], datos)
    orden = ["edicion", "--datos", str(datos), "--rehacer"]
    assert cli.main(orden) == 1
    assert "E_MOTIVO" in capsys.readouterr().err
    assert len(Almacen(datos).leer_ops("ediciones.jsonl")) == 2
    assert cli.main([*orden, "--motivo", "se corrigió una revisión"]) == 0
    ultima = ediciones.vigente(Almacen(datos))
    assert (ultima["mes"], ultima["rev"], ultima["motivo"]) == ("2026-01", 2, "se corrigió una revisión")


def test_un_mes_abierto_no_se_exporta_como_mensual(recorrido, tmp_path):
    with pytest.raises(ErrorCaptura, match="E_MES_ABIERTO"):
        oro.exportar(recorrido[0], tmp_path / "oro", hasta_mes="2026-03")
    assert not (tmp_path / "oro").exists()


# ---- fallo del modelado --------------------------------------------------------------------------


def test_un_fallo_de_dbt_conserva_la_captura_y_el_ultimo_exito(recorrido, tmp_path, capsys):
    datos = tmp_path / "datos"
    shutil.copytree(recorrido[0], datos)
    antes = estado.componer(datos, ahora=utc("2026-03-03", 16))
    capturar(datos, "2026-03-04", "2026-03-04")
    parquets = sorted((datos / "bronze").rglob("openrta.parquet"))
    parquets[0].write_bytes(parquets[2].read_bytes())  # no coincide con su manifiesto
    bronce, runs = arbol(datos / "bronze"), (datos / "ops" / "pipeline_runs.jsonl").read_bytes()
    assert cli.main(["modelar", "--datos", str(datos)]) == 1
    salida = capsys.readouterr()
    assert "bronce_integro" in salida.out and "VUT/" not in salida.out + salida.err
    assert arbol(datos / "bronze") == bronce and (datos / "ops" / "pipeline_runs.jsonl").read_bytes() == runs
    doc = estado.componer(datos, ahora=utc("2026-03-04", 16))
    assert doc["calidad"]["fallos"] >= 1 and doc["dias"][-1] == {"fecha": "2026-03-04", "estado": "sin_cambios"}
    assert doc["ultimo_exito_utc"] == antes["ultimo_exito_utc"] and doc["oro"] == antes["oro"]
    with pytest.raises(ErrorCaptura, match="E_SIN_MODELADO"):
        ediciones.generar(datos)


# ---- estado.json ---------------------------------------------------------------------------------


def linea(fecha: str, estado_: str, hora: int = 14, **campos) -> dict:
    return {
        "run_id": f"r-{fecha}-{hora}",
        "tipo": "captura",
        "capture_date": fecha,
        "inicio_utc": f"{fecha}T{hora}:00:00+00:00",
        "fin_utc": f"{fecha}T{hora}:10:00+00:00",
        "estado": estado_,
    } | campos


def escribir_ops(datos: Path, nombre: str, *registros: dict) -> None:
    for r in registros:
        Almacen(datos).anotar_ops(nombre, r)


def modelado(captura_utc: str | None, estado_: str = "ok", fallos: int = 0) -> dict:
    return {
        "estado": estado_,
        "captura_utc": captura_utc,
        "pasados": 98,
        "avisos": 1,
        "fallos": fallos,
        "con_aviso": ["nombre_interno"],
    }


def test_estado_por_dia(tmp_path):
    escribir_ops(
        tmp_path,
        "pipeline_runs.jsonl",
        linea("2026-12-01", "ok"),
        linea("2026-12-02", "error"),
        linea("2026-12-02", "sin_cambios", 18),
        linea("2026-12-03", "cuarentena"),
        linea("2026-12-04", "cuarentena"),
        linea("2026-12-04", "liberada", 20, tipo="liberacion"),
        linea("2026-12-06", "error"),
        linea("2026-12-06", "ok", 19, tipo="supersede"),  # no es una ejecución
        {"tipo": "asignacion", "estado": "ok", "inicio_utc": "2026-12-06T20:00:00+00:00"},
        linea("2026-12-07", "desconocido"),
    )
    with open(tmp_path / "ops" / "pipeline_runs.jsonl", "a", encoding="utf-8") as f:
        f.write('{"cortada": \n3\n')
    doc = estado.componer(tmp_path, ahora=utc("2026-12-08"))
    assert [d["estado"] for d in doc["dias"]] == [
        "ok",
        "sin_cambios",
        "cuarentena",
        "ok",
        "sin_ejecucion",
        "error",
        "error",
        "sin_ejecucion",
    ]
    assert doc["ultimo_exito_utc"] is None and doc["oro"] == {"edicion": None, "provisional": False}
    assert doc["calidad"] == {"pasados": 0, "avisos": 0, "fallos": 0}
    largo = estado.componer(tmp_path, ahora=utc("2027-01-15"))["dias"]
    assert len(largo) == 30 and largo[0]["fecha"] == "2026-12-17" and largo[-1]["fecha"] == "2027-01-15"


def test_estado_tras_un_error_y_sin_ninguna_ejecucion(tmp_path):
    vacio = estado.componer(tmp_path / "nada", ahora=utc("2026-12-01"))
    assert vacio["dias"] == [] and vacio["ultimo_exito_utc"] is None
    ejecutar_fecha(tmp_path, dt.date(2026, 12, 2), 14, None)  # la descarga falla
    doc = estado.componer(tmp_path, ahora=utc("2026-12-02"))
    assert doc["dias"] == [{"fecha": "2026-12-02", "estado": "error"}]
    assert "descarga" not in json.dumps(doc) and "E_" not in json.dumps(doc)


def test_el_exito_es_la_hora_de_la_captura_y_exige_modelado(tmp_path):
    escribir_ops(tmp_path, "pipeline_runs.jsonl", linea("2026-12-01", "ok"), linea("2026-12-02", "ok"))
    escribir_ops(tmp_path, "calidad.jsonl", modelado("2026-12-01T14:10:00+00:00"))
    escribir_ops(tmp_path, "calidad.jsonl", modelado("2026-12-02T14:10:00+00:00", "error", 2))
    doc = estado.componer(tmp_path, ahora=utc("2026-12-02"))
    assert doc["ultimo_exito_utc"] == "2026-12-01T14:10:00Z"
    assert doc["calidad"] == {"pasados": 98, "avisos": 1, "fallos": 2}


def numeros(obj, ruta: str = "") -> dict[str, int]:
    if isinstance(obj, dict):
        return {k2: v2 for k, v in obj.items() for k2, v2 in numeros(v, f"{ruta}.{k}").items()}
    if isinstance(obj, list):
        return {k2: v2 for i, v in enumerate(obj) for k2, v2 in numeros(v, f"{ruta}[{i}]").items()}
    return {ruta: obj} if isinstance(obj, int | float) and not isinstance(obj, bool) else {}


def test_estado_sin_fugas(recorrido):
    """Con datos que sí tienen recuentos y motivos en ops/, nada de eso sale."""
    datos, _ = recorrido
    doc = estado.componer(datos, ahora=utc("2026-03-03", 16))
    assert set(numeros(doc)) == {".esquema", ".calidad.pasados", ".calidad.avisos", ".calidad.fallos"}
    assert "filas_bronce" in (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8")
    texto = json.dumps(doc)
    assert not any(p in texto for p in ("filas", "motivo", "VUT", "run_id", "sha256", "con_aviso", str(datos)))


def test_esquema_del_estado_es_una_lista_blanca(recorrido):
    doc = estado.componer(recorrido[0], ahora=utc("2026-03-03", 16))
    alteraciones = (
        lambda d: d.update(viviendas=9494),
        lambda d: d["dias"][0].update(filas=13701),
        lambda d: d["dias"][0].update(motivos=["x"]),
        lambda d: d["dias"][0].update(estado="otro"),
        lambda d: d["calidad"].update(con_fallo=["x"]),
        lambda d: d["versiones"].update(codigo_sha="main"),
        lambda d: d["oro"].update(datos_hasta="2026-01-30"),
        lambda d: d.update(ultimo_exito_utc="ayer, con 9494 viviendas"),
        lambda d: d.update(fecha_fuente="2026-01-30 (9494)"),
        lambda d: d.update(dias=d["dias"] * 2),
        lambda d: d.pop("ultimo_exito_utc"),
    )
    for alterar in alteraciones:
        malo = copy.deepcopy(doc)
        alterar(malo)
        with pytest.raises(ErrorCaptura, match="E_ESQUEMA_ESTADO"):
            estado.validar(malo)


# ---- publicación -----------------------------------------------------------------------------------


@pytest.fixture
def publico(recorrido, tmp_path) -> Path:
    destino = tmp_path / "publico"
    destino.mkdir()
    publicacion.preparar(recorrido[0], destino, ahora=utc("2026-03-03", 16))
    return destino


def test_publicacion_exacta_y_repetible(recorrido, publico):
    assert set(arbol(publico)) == {"estado.json", "oro/ciudad.json", "oro/barrios.json", "oro/meta.json"}
    antes = arbol(publico)
    publicacion.preparar(recorrido[0], publico, ahora=utc("2026-03-04", 16))
    despues = arbol(publico)
    assert antes.pop("estado.json") != despues.pop("estado.json") and antes == despues


def test_respeta_los_ficheros_mantenidos_a_mano(recorrido, publico, tmp_path):
    plantilla = (RAIZ / "publico-plantilla" / "README.md").read_bytes()
    (publico / "README.md").write_bytes(plantilla)
    (publico / "LICENSE").write_bytes(b"licencia\r\n")
    publicacion.preparar(recorrido[0], publico, ahora=utc("2026-03-04", 16))
    publicacion.comprobar(publico)
    assert (publico / "README.md").read_bytes() == plantilla and (publico / "LICENSE").read_bytes() == b"licencia\r\n"
    # También sin ninguna edición, recién creado el repo.
    nuevo = tmp_path / "nuevo"
    nuevo.mkdir()
    (nuevo / "README.md").write_bytes(plantilla)
    publicacion.preparar(tmp_path / "datos", nuevo, ahora=utc("2026-12-01"))
    assert set(arbol(nuevo)) == {"README.md", "estado.json"}


def test_la_web_entiende_lo_publicado(publico, tmp_path):
    """El lector de la web (web/src/contrato.ts) acepta los ficheros recién generados, con y sin edición."""
    node = shutil.which("node")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout if node else "v0.0"
    if tuple(int(x) for x in version.strip().lstrip("v").split(".")[:2]) < (22, 18):
        assert not os.environ.get("CI"), "en CI tiene que haber Node 22.18 o posterior"
        pytest.skip("sin Node 22.18 o posterior")

    def validar(raiz: Path) -> subprocess.CompletedProcess:
        guion = RAIZ / "web" / "pruebas" / "validar_salida.ts"
        return subprocess.run([node, str(guion), str(raiz)], capture_output=True, encoding="utf-8")

    r = validar(publico)
    assert r.returncode == 0 and "valido 2026-01" in r.stdout, r.stderr
    vacio = tmp_path / "vacio"
    vacio.mkdir()
    publicacion.preparar(tmp_path / "datos", vacio, ahora=utc("2026-12-01"))
    r = validar(vacio)
    assert r.returncode == 0 and "valido sin edición" in r.stdout, r.stderr
    (publico / "oro" / "ciudad.json").write_text("{}", encoding="utf-8")
    assert validar(publico).returncode != 0


def test_sin_edicion_solo_sale_el_estado(tmp_path):
    destino = tmp_path / "publico"
    destino.mkdir()
    publicacion.preparar(tmp_path / "datos", destino, ahora=utc("2026-12-01"))
    assert set(arbol(destino)) == {"estado.json"}


def test_comprobar_publicacion_rechaza(recorrido, publico, tmp_path, capsys):
    provisional = json.loads((publico / "estado.json").read_text(encoding="utf-8"))
    provisional["oro"]["provisional"] = True
    sin_oro = provisional | {"oro": {"edicion": None, "provisional": False}}
    casos = {
        "E_LISTA_BLANCA": lambda d: (d / "plata.duckdb").write_bytes(b""),
        "E_CONJUNTO": lambda d: (d / "oro" / "meta.json").unlink(),
        "E_ESTADO": lambda d: (d / "estado.json").write_text("{", encoding="utf-8"),
        "E_ESQUEMA_ESTADO": lambda d: (d / "estado.json").write_text("{}", encoding="utf-8"),
        "E_CONJUNTO ": lambda d: (d / "estado.json").write_text(json.dumps(provisional), encoding="utf-8"),
        "E_CONJUNTO  ": lambda d: (d / "estado.json").write_text(json.dumps(sin_oro), encoding="utf-8"),
        "E_LISTA_BLANCA ": lambda d: (d / "oro" / "README.md").write_text("x", encoding="utf-8"),
    }
    for i, (codigo, alterar) in enumerate(casos.items()):
        copia = tmp_path / f"caso{i}"
        shutil.copytree(publico, copia)
        alterar(copia)
        assert cli.main(["comprobar-publicacion", "--destino", str(copia)]) == 1
        assert capsys.readouterr().err.startswith(codigo.strip() + ":")
    with pytest.raises(ErrorCaptura, match="E_LISTA_BLANCA"):  # ni siquiera escribe encima
        publicacion.preparar(recorrido[0], tmp_path / "caso0")


def test_una_edicion_guardada_alterada_no_se_publica(recorrido, tmp_path):
    datos, destino = tmp_path / "datos", tmp_path / "publico"
    shutil.copytree(recorrido[0], datos)
    destino.mkdir()
    ruta = ediciones.ruta(Almacen(datos), ediciones.vigente(Almacen(datos)))
    (ruta / "ciudad.json").write_bytes((ruta / "ciudad.json").read_bytes() + b" ")
    with pytest.raises(ErrorCaptura, match="E_CONJUNTO"):
        publicacion.preparar(datos, destino)
    assert arbol(destino) == {}


# ---- sustituir una revisión -------------------------------------------------------------------------


def test_sustituir_revision(tmp_path, capsys):
    datos = construir(tmp_path / "datos", hasta=8)  # el día 8 tiene dos revisiones; cuenta la primera
    alm = Almacen(datos)
    assert alm.observaciones_efectivas(1)[0].rev == 0
    orden = ["sustituir-revision", "--datos", str(datos), "--fecha", "2026-01-08"]
    previas = len(alm.leer_ejecuciones())
    assert cli.main([*orden, "--rev", "7", "--motivo", "no existe"]) == 1
    assert cli.main([*orden, "--rev", "1", "--motivo", "VUT/SE/12345"]) == 1
    errores = capsys.readouterr().err
    assert "E_NO_EXISTE" in errores and "E_MOTIVO" in errores and "12345" not in errores
    assert len(alm.leer_ejecuciones()) == previas
    assert cli.main([*orden, "--rev", "1", "--motivo", "la primera era errónea"]) == 0
    assert alm.observaciones_efectivas(1)[0].rev == 1
    sustituir_revision(datos, "2026-01-08", 0, "se deshace", ahora=utc("2099-01-01"))  # manda la más reciente
    assert alm.observaciones_efectivas(1)[0].rev == 0


# ---- workflows ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def trabajos() -> dict:
    return yaml.safe_load(PLANTILLA.read_text(encoding="utf-8"))["jobs"]


def paso(trabajo: dict, nombre: str) -> dict:
    return next(p for p in trabajo["steps"] if p.get("name", "").startswith(nombre))


def test_la_captura_se_sube_antes_de_modelar(trabajos):
    assert "collacion.subida" in paso(trabajos["capturar"], "Guardar")["run"]
    assert trabajos["modelar"]["needs"] == "capturar"
    assert not any("dbt" in str(p) or "modelado.lock" in str(p) for p in trabajos["capturar"]["steps"])
    assert paso(trabajos["capturar"], "Capturar")["timeout-minutes"] < trabajos["capturar"]["timeout-minutes"]


def test_el_checkout_es_siempre_el_main_actual(trabajos):
    for trabajo in trabajos.values():
        datos = next(p for p in trabajo["steps"] if p.get("with", {}).get("path") == "datos")
        assert datos["with"]["ref"] == "main"


def test_el_intento_se_anota_antes_de_instalar_y_se_guarda_aunque_falle(trabajos):
    assert trabajos["capturar"]["steps"][0]["id"] == "inicio"  # nada puede fallar antes
    assert "steps.inicio.outputs.ejecucion" in trabajos["capturar"]["outputs"]["ejecucion"]
    nombres = [p.get("name", "") for p in trabajos["modelar"]["steps"]]
    anotar, instalar, guardar = (
        next(i for i, n in enumerate(nombres) if n.startswith(x)) for x in ("Anotar", "Instalar", "Guardar")
    )
    assert anotar < instalar < guardar
    paso_guardar = paso(trabajos["modelar"], "Guardar")
    assert "!cancelled()" in paso_guardar["if"] and "instalar" not in paso_guardar["if"]
    assert "steps.instalar.outcome == 'success'" in paso(trabajos["modelar"], "Preparar")["if"]


def test_la_clave_solo_llega_al_paso_que_publica(trabajos):
    usos = re.findall(r"secrets\.\w+[^}]*", PLANTILLA.read_text(encoding="utf-8"))
    assert sorted(usos) == [f"secrets.{CLAVE} ", f"secrets.{CLAVE} != '' "]
    subir = trabajos["modelar"]["steps"][-1]
    assert subir["env"]["CLAVE"] == f"${{{{ secrets.{CLAVE} }}}}" and "python" not in subir["run"]
    assert "StrictHostKeyChecking=yes" in subir["run"] and "ssh-keyscan" not in subir["run"]
    for nombre in ("Edición", "Preparar"):
        assert "env.HAY_CLAVE == 'true'" in paso(trabajos["modelar"], nombre)["if"]
    assert "steps.preparar.outcome == 'success'" in subir["if"]


def test_permisos_de_la_vigilancia():
    doc = yaml.safe_load((RAIZ / ".github" / "workflows" / "vigilancia.yml").read_text(encoding="utf-8"))
    assert doc["permissions"] == {"issues": "write"} and "secrets." not in str(doc)


def bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")  # el bash de System32 es WSL
    rutas = [p / "bin" / "bash.exe" for p in Path(git).parents] if git else []
    return next((str(r) for r in rutas if r.is_file()), None)


@pytest.mark.skipif(bash() is None, reason="sin bash")
def test_pasos_de_guardar_y_publicar_de_verdad(recorrido, trabajos, tmp_path):
    """Ejecuta los pasos reales del workflow contra repositorios locales en lugar de GitHub."""

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], check=True, capture_output=True, encoding="utf-8").stdout

    privado, publico = tmp_path / "privado.git", tmp_path / "publico.git"
    for r in (privado, publico):
        git("init", "-q", "--bare", "-b", "main", str(r))
    trabajo = tmp_path / "w"
    shutil.copytree(recorrido[0], trabajo / "datos")
    datos = trabajo / "datos"
    git("init", "-q", "-b", "main", str(datos))
    git("-C", str(datos), "remote", "add", "origin", privado.as_uri())
    quien = ("-c", "user.name=x", "-c", "user.email=x@example.com")
    git("-C", str(datos), *quien, "commit", "-q", "--allow-empty", "-m", "inicio")
    git("-C", str(datos), "push", "-q", "origin", "main")
    clave_url = f"url.{publico.as_uri()}.insteadOf"
    env = os.environ | {
        "PYTHONPATH": str(RAIZ / "src"),
        "PYTHONUTF8": "1",
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": clave_url,
        "GIT_CONFIG_VALUE_0": "https://github.com/maarcoopg/collacion-publico.git",
        "GIT_CONFIG_KEY_1": clave_url,
        "GIT_CONFIG_VALUE_1": "git@github.com:maarcoopg/collacion-publico.git",
        "CLAVE": "clave-falsa",
        "GITHUB_RUN_ID": "123456789012",
        "GITHUB_RUN_ATTEMPT": "1",
        "EJECUCION": "123456789012-1",
        "INICIO": "2026-03-03T14:37:00Z",
        "HOST_GITHUB": "github.com ssh-ed25519 AAAA",
    }

    def ejecutar(nombre: str) -> subprocess.CompletedProcess:
        p = paso(trabajos["modelar"], nombre)
        guion = re.sub(r"\$\{\{.*?\}\}", "1", p["run"])
        cwd = trabajo / p.get("working-directory", ".")
        return subprocess.run(
            [bash(), "-eo", "pipefail", "-c", guion], cwd=cwd, env=env, capture_output=True, encoding="utf-8"
        )

    for nombre in ("Anotar", "Guardar", "Preparar", "Subir"):
        r = ejecutar(nombre)
        assert r.returncode == 0, nombre + r.stdout + r.stderr
        assert "clave-falsa" not in r.stdout + r.stderr
    assert "ops/ediciones.jsonl" in git("-C", str(privado), "ls-tree", "-r", "--name-only", "main")
    assert "E_SIN_REGISTRO" in git("-C", str(privado), "show", "main:ops/pipeline_runs.jsonl")
    subidos = git("-C", str(publico), "ls-tree", "-r", "--name-only", "main").split()
    assert subidos == ["estado.json", "oro/barrios.json", "oro/ciudad.json", "oro/meta.json"]
    # Un fichero que no debería estar en el repo público detiene la publicación.
    intruso = trabajo / "publico" / "intruso.txt"
    intruso.write_text("x", encoding="utf-8")
    git("-C", str(trabajo / "publico"), "add", "-A")
    git("-C", str(trabajo / "publico"), "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "x")
    git("-C", str(trabajo / "publico"), "push", "-q", publico.as_uri(), "HEAD:main")
    shutil.move(trabajo / "publico", trabajo / "viejo")
    r = ejecutar("Preparar")
    assert r.returncode != 0 and "E_LISTA_BLANCA" in r.stderr


def test_bloqueo_de_modelado_coincide_con_el_de_desarrollo():
    def versiones(nombre: str) -> dict[str, str]:
        texto = (RAIZ / "requirements" / f"{nombre}.lock").read_text(encoding="utf-8")
        return dict(re.findall(r"^([\w.-]+)==([^ \;]+)", texto, re.M))

    desarrollo, modelado_ = versiones("dev"), versiones("modelado")
    assert modelado_ and all(desarrollo.get(k) == v for k, v in modelado_.items())
