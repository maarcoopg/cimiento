"""Vigilancia independiente (F7): un solo issue, que se cierra al recuperarse. Con un GitHub simulado."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from cimiento import vigilancia
from cimiento.vigilancia import API, MARCA, REPO_PUBLICO, URL_ESTADO

REPO = "dueno/codigo"
AHORA = dt.datetime(2026, 12, 20, 12, tzinfo=dt.UTC)


def estado(horas: float | None) -> bytes:
    exito = None if horas is None else (AHORA - dt.timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps({"esquema": 1, "ultimo_exito_utc": exito}).encode()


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
            return 200, json.dumps([i for i in self.issues if i["state"] == "open"]).encode()
        if metodo == "PATCH":
            self.issues[int(ruta.strip("/")) - 1] |= cuerpo
        elif ruta.endswith("/comments"):
            self.comentarios += 1
        else:
            self.issues.append(cuerpo | {"number": len(self.issues) + 1, "state": "open"})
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
        estado(-5),
        estado(None),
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
        {"number": 3, "state": "open", "body": MARCA, "pull_request": {}},
    ]
    pasar(gh)
    assert gh.abiertos() == 3
    gh.cuerpo = estado(40)
    pasar(gh)
    assert gh.abiertos() == 4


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
