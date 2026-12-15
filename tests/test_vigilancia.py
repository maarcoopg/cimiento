"""Vigilancia independiente (F7): un solo issue, que se cierra al recuperarse. Con un GitHub simulado."""

from __future__ import annotations

import datetime as dt
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from jsonschema import Draft202012Validator

from collacion import vigilancia
from collacion.vigilancia import API, MARCA, REPO_PUBLICO, URL_ESTADO

REPO = "dueno/codigo"
AHORA = dt.datetime(2026, 12, 20, 12, tzinfo=dt.UTC)


PROPIO = {"login": "github-actions[bot]"}


def hora(horas: float) -> str:
    return (AHORA - dt.timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")


def documento(horas: float | None = 1, **cambios) -> dict:
    return {
        "esquema": 1,
        "generado_utc": hora(0.5 if horas is None or horas > 0.5 else horas),
        "ultimo_exito_utc": None if horas is None else hora(horas),
        "fecha_fuente": "2026-12-20",
        "dias": [{"fecha": "2026-12-19", "estado": "error"}, {"fecha": "2026-12-20", "estado": "ok"}],
        "calidad": {"pasados": 98, "avisos": 0, "fallos": 0},
        "versiones": {"collacion": "0.5.0", "codigo_sha": "a" * 40},
        "oro": {"edicion": "2026-12", "provisional": True},
    } | cambios


def estado(horas: float | None = 1, **cambios) -> bytes:
    return json.dumps(documento(horas, **cambios)).encode()


class GitHub:
    def __init__(self, cuerpo: bytes = b"", codigo: int = 200, existe: bool = True):
        self.cuerpo, self.codigo, self.existe = cuerpo, codigo, existe
        self.issues: list[dict] = []
        self.comentarios = 0

    def __call__(self, metodo: str, url: str, cuerpo: dict | None) -> tuple[int, bytes]:
        if url == URL_ESTADO:
            return self.codigo, self.cuerpo
        if url == f"{API}/repos/{REPO_PUBLICO}":
            return (200, b"{}") if self.existe else (404, b"")
        ruta = url.removeprefix(f"{API}/repos/{REPO}/issues")
        assert ruta != url, "petición a un sitio inesperado"
        if metodo == "GET":
            consulta = parse_qs(urlsplit(url).query)
            pagina, tam = int(consulta.get("page", ["1"])[0]), int(consulta["per_page"][0])
            lista = [i for i in self.issues if i["state"] == "open"]
            return 200, json.dumps(lista[(pagina - 1) * tam : pagina * tam]).encode()
        if metodo == "PATCH":
            self.issues[int(ruta.strip("/")) - 1] |= cuerpo
        elif ruta.endswith("/comments"):
            self.comentarios += 1
        else:
            self.issues.append(cuerpo | {"number": len(self.issues) + 1, "state": "open", "user": PROPIO})
        return 201, b"{}"

    def abiertos(self) -> int:
        return sum(i["state"] == "open" for i in self.issues)


def pasar(gh: GitHub, **kw) -> str:
    return vigilancia.vigilar(gh, REPO, AHORA, **kw)


def test_un_solo_issue_y_se_cierra_al_recuperarse():
    gh = GitHub(estado(35.9))
    pasar(gh)
    assert gh.issues == []
    gh.cuerpo = estado(36.1)
    for _ in range(3):
        pasar(gh)
    assert len(gh.issues) == 1 and gh.abiertos() == 1
    issue = gh.issues[0]
    assert issue["labels"] == ["pipeline-fallo"] and issue["assignees"] == ["dueno"] and MARCA in issue["body"]
    gh.cuerpo = estado(1)
    pasar(gh)
    pasar(gh)
    assert gh.abiertos() == 0 and gh.comentarios == 1
    gh.cuerpo = estado(50)  # un fallo nuevo abre otro
    pasar(gh)
    assert len(gh.issues) == 2


@pytest.mark.parametrize(
    "cuerpo",
    [
        b"",
        b"<html>",
        b"[]",
        b"null",
        b"\xff\xfe",
        b'{"esquema": 1}',
        b'{"esquema": 2, "ultimo_exito_utc": "2026-12-20T11:00:00Z"}',
        b'{"esquema": 1, "ultimo_exito_utc": 5}',
        b'{"esquema": 1, "ultimo_exito_utc": "2026-99-20T11:00:00Z"}',
        b'{"esquema": 1, "ultimo_exito_utc": "@todos https://malo.example"}',
        estado(None),
        b"[" * 100_000,
        b'{"a":' * 20_000,
        # Nada futuro, aunque el último éxito sea reciente.
        estado(-5),
        estado(generado_utc=hora(-1)),
        estado(fecha_fuente="2026-12-21"),
        estado(dias=[{"fecha": "2026-12-21", "estado": "ok"}]),
        # Fechas que no existen o días que faltan.
        estado(fecha_fuente="2026-02-31"),
        estado(dias=[{"fecha": "2026-12-32", "estado": "ok"}]),
        estado(dias=[{"fecha": "2026-12-18", "estado": "ok"}, {"fecha": "2026-12-20", "estado": "ok"}]),
        # El éxito no puede ser posterior al propio fichero.
        estado(1, generado_utc=hora(5)),
        # Contrato incompleto con un éxito reciente.
        json.dumps({"esquema": 1, "ultimo_exito_utc": hora(1)}).encode(),
        estado(viviendas=9494),
        estado(esquema=True),
        estado(calidad={"pasados": 98, "avisos": 0}),
        estado(calidad={"pasados": True, "avisos": 0, "fallos": 0}),
    ],
)
def test_estado_corrupto_o_sin_exito_abre_issue(cuerpo):
    gh = GitHub(cuerpo)
    pasar(gh)
    assert gh.abiertos() == 1
    assert "malo.example" not in gh.issues[0]["body"]  # nada del fichero llega al issue


@pytest.mark.parametrize("codigo", [0, 404, 500])
def test_estado_ilegible_abre_issue(codigo):
    gh = GitHub(codigo=codigo)
    pasar(gh)
    assert gh.abiertos() == 1


def test_sin_repo_publico_no_hay_issue_salvo_que_se_declare_activo():
    gh = GitHub(codigo=404, existe=False)
    assert "todavía no existe" in pasar(gh)
    assert gh.issues == []
    pasar(gh, activa=True)
    assert gh.abiertos() == 1


def test_no_toca_issues_ajenos_ni_pull_requests():
    gh = GitHub(estado(1))
    gh.issues = [
        {"number": 1, "state": "open", "body": "abierto a mano"},
        {"number": 2, "state": "open", "body": None},
        {"number": 3, "state": "open", "body": MARCA, "pull_request": {}, "user": PROPIO},
        {"number": 4, "state": "open", "body": f"copio {MARCA}", "user": {"login": "cualquiera"}},
        {"number": 5, "state": "open", "body": MARCA, "user": None},
    ]
    pasar(gh)
    assert gh.abiertos() == 5
    gh.cuerpo = estado(40)
    pasar(gh)  # el que copia la marca tampoco impide abrir el bueno
    assert gh.abiertos() == 6


@pytest.mark.parametrize("ajenos", [99, 100, 250])
def test_encuentra_su_issue_en_cualquier_pagina(ajenos):
    gh = GitHub(estado(40))
    gh.issues = [{"number": i + 1, "state": "open", "body": "ajeno", "user": PROPIO} for i in range(ajenos)]
    pasar(gh)
    pasar(gh)
    assert gh.abiertos() == ajenos + 1
    gh.cuerpo = estado(1)
    pasar(gh)
    assert gh.abiertos() == ajenos and gh.issues[-1]["state"] == "closed"


def test_margen_de_reloj_pequeno():
    assert vigilancia.evaluar(200, estado(-0.1), AHORA) is None
    assert vigilancia.evaluar(200, estado(-0.3), AHORA) is not None


def test_el_validador_propio_coincide_con_jsonschema():
    """La vigilancia no instala nada: su validador tiene que decir lo mismo que el oficial."""
    esquema = json.loads(vigilancia.ESQUEMA.read_text(encoding="utf-8"))
    oficial = Draft202012Validator(esquema)
    raros = (None, True, 1, -1, 7, "", "x", "2026-12", [], {}, [{}], [documento()["dias"][0]] * 31)
    casos = [documento(), *raros]
    for clave, valor in documento().items():
        casos.append({k: v for k, v in documento().items() if k != clave})
        casos += [documento(**{clave: raro}) for raro in raros]
        if isinstance(valor, dict):
            for sub in valor:
                casos.append(documento(**{clave: {k: v for k, v in valor.items() if k != sub}}))
                casos += [documento(**{clave: valor | {sub: raro}}) for raro in raros]
            casos.append(documento(**{clave: valor | {"extra": 1}}))
    veredictos = [vigilancia.cumple(c, esquema, esquema) for c in casos]
    assert veredictos == [oficial.is_valid(c) for c in casos] and 0 < sum(veredictos) < len(casos)


def test_si_falla_la_api_el_trabajo_falla(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)

    def pedir(_metodo, url, _cuerpo):
        return (200, estado(40)) if url == URL_ESTADO else (503, b"")

    monkeypatch.setattr(vigilancia, "peticion_real", lambda _t: pedir)
    assert vigilancia.main() == 1 and "503" in capsys.readouterr().err


def test_el_token_solo_viaja_a_la_api(monkeypatch):
    vistas = []

    def urlopen(peticion, timeout):
        vistas.append((peticion.full_url, peticion.has_header("Authorization")))
        raise OSError

    monkeypatch.setattr(vigilancia.urllib.request, "urlopen", urlopen)
    pedir = vigilancia.peticion_real("secreto", espera_s=0)
    assert pedir("GET", URL_ESTADO, None) == (0, b"")
    assert pedir("POST", f"{API}/repos/{REPO}/issues", {}) == (0, b"")
    assert vistas == [(URL_ESTADO, False)] * 3 + [(f"{API}/repos/{REPO}/issues", True)]
