"""F3: la descarga real (`fuente.descargar`) con respuestas HTTP simuladas: redirecciones, cortes, HTML."""

from __future__ import annotations

import hashlib
import json

import pytest
import requests

from collacion import captura, fuente
from tests.adversarial.util import auditar_datos, dia, n_bronce, runs
from tests.conftest import generar_filas

BUENO = json.dumps(generar_filas(), ensure_ascii=False).encode()
URL = "https://datos.juntadeandalucia.es/api/v0/openrta/all?format=json"
CONFIG = {
    **captura.cargar_config(),
    "descarga": {"reintentos": 3, "espera_s": 0},
}


class Respuesta:
    def __init__(self, cuerpo=BUENO, url=URL, status=200, cabeceras=None, historial=(), error_http=False):
        self.cuerpo, self.url, self.status_code = cuerpo, url, status
        self.headers = {"Content-Length": str(len(cuerpo)), **(cabeceras or {})}
        self.history = [type("H", (), {"status_code": 302})() for _ in historial]
        self.error_http = error_http

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.error_http:
            raise requests.HTTPError("500 Server Error: titular.ficticio@example.com")

    def iter_content(self, n):
        for i in range(0, len(self.cuerpo), n):
            yield self.cuerpo[i : i + n]


def con_respuestas(monkeypatch, *respuestas):
    cola = list(respuestas)
    llamadas = []

    def get(url, **k):
        llamadas.append(url)
        r = cola.pop(0) if len(cola) > 1 else cola[0]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(fuente.time, "sleep", lambda s: None)
    return llamadas


def correr(datos, ahora=None):
    r = captura.capturar(datos, config=CONFIG, consultas=lambda: {}, ahora=ahora or dia(0))
    auditar_datos(datos, r)
    return r


def test_redireccion_infinita(datos, monkeypatch):
    llamadas = con_respuestas(monkeypatch, requests.TooManyRedirects("Exceeded 30 redirects: https://x.example/"))
    r = correr(datos)
    assert r["estado"] == "error" and r["motivos"] == [
        "E_DESCARGA: descarga fallida tras 3 intentos (TooManyRedirects)"
    ]
    assert len(llamadas) == 3 and n_bronce(datos) == 0


def test_error_http_500_no_copia_el_texto_de_la_excepcion(datos, monkeypatch):
    con_respuestas(monkeypatch, Respuesta(error_http=True))
    r = correr(datos)
    assert r["estado"] == "error" and "titular" not in json.dumps(r)


def test_reintenta_y_acaba_bien(datos, monkeypatch):
    con_respuestas(monkeypatch, requests.ConnectionError("reset"), requests.Timeout("lento"), Respuesta())
    r = correr(datos)
    assert r["estado"] == "ok" and r["fuente"]["intentos"] == 3


def test_cuerpo_cortado_segun_content_length(datos, monkeypatch):
    corto = Respuesta(BUENO[: len(BUENO) // 2], cabeceras={"Content-Length": str(len(BUENO))})
    con_respuestas(monkeypatch, corto)
    r = correr(datos)
    assert r["estado"] == "error" and n_bronce(datos) == 0


def test_cuerpo_cortado_sin_content_length(datos, monkeypatch):
    r0 = Respuesta(BUENO[: len(BUENO) // 2])
    del r0.headers["Content-Length"]
    con_respuestas(monkeypatch, r0)
    r = correr(datos)
    assert r["estado"] in ("error", "cuarentena") and n_bronce(datos) == 0


def test_html_de_error_con_200_y_content_type_html(datos, monkeypatch):
    html = b"<html>502 Bad Gateway soporte.ficticio@example.com</html>"
    con_respuestas(monkeypatch, Respuesta(html, cabeceras={"Content-Type": "text/html"}))
    r = correr(datos)
    assert r["estado"] == "error" and n_bronce(datos) == 0


def test_redireccion_https_al_host_oficial_es_normal(datos, monkeypatch):
    con_respuestas(monkeypatch, Respuesta(url="https://www.juntadeandalucia.es/openrta/all.json", historial=[302]))
    r = correr(datos)
    assert r["estado"] == "ok"
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["fuente_url_final"].startswith("https://www.juntadeandalucia.es/")


@pytest.mark.parametrize(
    "destino",
    [
        "https://datos-falsos.example.net/openrta.json",
        "http://www.juntadeandalucia.es/openrta.json",
        "https://www.juntadeandalucia.es.malicioso.example/openrta.json",
        "https://usuario:clave@www.juntadeandalucia.es/openrta.json",
    ],
    ids=["otro_host", "http_sin_tls", "host_parecido", "con_credenciales"],
)
def test_redireccion_a_otro_host_no_se_promueve(datos, monkeypatch, destino):
    con_respuestas(monkeypatch, Respuesta(url=destino, historial=[302]))
    r = correr(datos)
    assert r["estado"] != "ok" and n_bronce(datos) == 0


def test_redireccion_a_otro_host_da_motivo_y_no_guarda_la_url(datos, monkeypatch):
    con_respuestas(monkeypatch, Respuesta(url="https://datos-falsos.example.net/openrta.json", historial=[302]))
    r = correr(datos)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_REDIRECCION")
    assert "datos-falsos" not in (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8")


# ---- cada salto se comprueba antes de seguirlo --------------------------------------------------

OFICIAL = "https://www.juntadeandalucia.es/openrta/all.json"
DESTINOS_MALOS = {
    "otro_host": "https://datos-falsos.example.net/openrta.json",
    "http_sin_tls": "http://www.juntadeandalucia.es/openrta.json",
    "host_parecido": "https://www.juntadeandalucia.es.malicioso.example/openrta.json",
    "con_credenciales": "https://usuario:clave@www.juntadeandalucia.es/openrta.json",
    "host_como_credencial": "https://www.juntadeandalucia.es@malicioso.example/openrta.json",
    "barra_invertida": "https://malicioso.example\\@www.juntadeandalucia.es/openrta.json",
    "subdominio_no_listado": "https://otro.juntadeandalucia.es/openrta.json",
    "punto_final": "https://www.juntadeandalucia.es./openrta.json",
    "otro_puerto": "https://www.juntadeandalucia.es:8443/openrta.json",
    "puerto_no_numerico": "https://www.juntadeandalucia.es:abc/openrta.json",
    "sin_esquema": "//malicioso.example/openrta.json",
    "ipv6_roto": "https://[::1/openrta.json",
    "fichero_local": "file:///etc/passwd",
    "salto_de_linea": OFICIAL + "\n",
}


def redirige(url=URL, a=OFICIAL, status=302):
    return Respuesta(b"", url=url, status=status, cabeceras={"Location": a} if a else {})


@pytest.mark.parametrize("nombre", sorted(DESTINOS_MALOS))
@pytest.mark.parametrize("tras_salto_bueno", [False, True], ids=["primer_salto", "segundo_salto"])
def test_destino_no_permitido_nunca_se_pide(datos, monkeypatch, nombre, tras_salto_bueno):
    malo = DESTINOS_MALOS[nombre]
    cola = [redirige(), redirige(url=OFICIAL, a=malo)] if tras_salto_bueno else [redirige(a=malo)]
    llamadas = con_respuestas(monkeypatch, *cola, Respuesta())
    r = correr(datos)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_REDIRECCION")
    assert n_bronce(datos) == 0 and not (datos / "quarantine").exists()
    # Ni se conecta al destino ni se reintenta, y el registro no copia la dirección.
    assert llamadas == ([URL, OFICIAL] if tras_salto_bueno else [URL])
    assert "malicioso" not in json.dumps(r) and "clave" not in json.dumps(r)


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_salto_oficial_se_sigue(datos, monkeypatch, status):
    llamadas = con_respuestas(monkeypatch, redirige(status=status), Respuesta(url=OFICIAL))
    r = correr(datos)
    assert r["estado"] == "ok" and llamadas == [URL, OFICIAL]


def test_salto_relativo_se_resuelve_en_el_mismo_host(datos, monkeypatch):
    final = "https://datos.juntadeandalucia.es/ficheros/all.json"
    llamadas = con_respuestas(monkeypatch, redirige(a="/ficheros/all.json"), Respuesta(url=final))
    assert correr(datos)["estado"] == "ok" and llamadas == [URL, final]


def test_bucle_entre_hosts_permitidos_se_corta(datos, monkeypatch):
    llamadas = con_respuestas(monkeypatch, redirige(a=URL))
    r = correr(datos)
    assert r["estado"] == "error" and r["motivos"] == ["E_REDIRECCION: más de 5 redirecciones"]
    assert len(llamadas) == 6


def test_redireccion_sin_destino(datos, monkeypatch):
    con_respuestas(monkeypatch, redirige(a=None))
    assert correr(datos)["motivos"] == ["E_REDIRECCION: redirección sin destino"]


@pytest.mark.parametrize("status", [204, 206, 300, 304])
def test_respuesta_que_no_es_200_no_vale(datos, monkeypatch, status):
    con_respuestas(monkeypatch, Respuesta(status=status))
    r = correr(datos)
    assert r["estado"] == "error" and n_bronce(datos) == 0


def test_consulta_de_control_redirigida_fuera_impide_la_captura(datos, monkeypatch):
    """La descarga es buena, pero la API de control redirige a un tercero: error y sin captura."""
    llamadas = con_respuestas(monkeypatch, Respuesta(), redirige(a=DESTINOS_MALOS["otro_host"]))
    r = captura.capturar(datos, config=CONFIG, ahora=dia(0))
    auditar_datos(datos, r)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_REDIRECCION")
    assert n_bronce(datos) == 0 and llamadas == [URL, fuente.URL_ULTIMA_ACTUALIZACION]


def test_consulta_de_control_caida_solo_avisa(datos, monkeypatch):
    con_respuestas(monkeypatch, Respuesta(), requests.ConnectionError("caída"))
    r = captura.capturar(datos, config=CONFIG, ahora=dia(0))
    auditar_datos(datos, r)
    assert r["estado"] == "ok" and any("lastUpdateData" in a for a in r["avisos"])


def test_sin_hosts_en_la_configuracion_no_se_descarga(datos, monkeypatch):
    llamadas = con_respuestas(monkeypatch, Respuesta())
    r = captura.capturar(datos, config={k: v for k, v in CONFIG.items() if k != "fuente"}, ahora=dia(0))
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_CONFIG") and llamadas == []


def test_hosts_permitidos_son_los_del_contrato():
    from collacion.contrato import cargar_contrato

    origen = cargar_contrato()["source"]
    politica = fuente.Politica.desde_config(captura.cargar_config())
    assert politica.hosts == {requests.utils.urlparse(origen["url"]).hostname, origen["redirect_host"]}


def test_sha256_de_la_descarga_coincide_con_el_manifiesto(datos, monkeypatch):
    con_respuestas(monkeypatch, Respuesta())
    r = correr(datos)
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["fuente_sha256"] == hashlib.sha256(BUENO).hexdigest()
    assert runs(datos)[-1]["fuente"]["sha256"] == m["fuente_sha256"]
