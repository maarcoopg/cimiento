"""F3: fallos en cada punto de la escritura (sin manifiesto = no visible), concurrencia y reejecución."""

from __future__ import annotations

import os
import threading

import pytest

from collacion import almacen, captura, geo, privacidad
from collacion.almacen import Almacen
from tests.adversarial.util import (
    a_bytes,
    auditar_datos,
    descargador_de,
    dia,
    ejecutar,
    n_bronce,
    n_cuarentena,
    runs,
)
from tests.conftest import CELDAS_BASE, generar_filas


def sin_nada_visible(datos):
    assert n_bronce(datos) == 0 and n_cuarentena(datos) == 0
    assert not list((datos / "bronze").rglob("manifest.json"))
    assert not list((datos / "quarantine").rglob("manifest.json"))


def reintento_ok(datos):
    r = ejecutar(datos, generar_filas(), dia(0, hora=20))
    assert r["estado"] == "ok" and r["rev"] == 0, r  # no es «sin_cambios»: la anterior no existió
    assert n_bronce(datos) == 1


# ---- un fallo en cada punto --------------------------------------------------------------------


def test_fallo_al_crear_staging(datos, monkeypatch):
    def falla(self, nombre):
        raise OSError("disco lleno")

    monkeypatch.setattr(Almacen, "nuevo_staging", falla)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error"
    sin_nada_visible(datos)
    monkeypatch.undo()
    reintento_ok(datos)


def test_fallo_en_la_prueba_de_privacidad(datos, monkeypatch):
    monkeypatch.setattr(privacidad, "problemas_parquet", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error"
    sin_nada_visible(datos)
    monkeypatch.undo()
    reintento_ok(datos)


def test_fallo_al_mover_el_directorio_de_la_revision(datos, monkeypatch):
    real = os.replace

    def falla_el_primero(src, dst, *a, **k):
        if "rev=" in str(dst) and str(dst).endswith(("rev=00",)):
            raise OSError("no se puede mover")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(almacen.os, "replace", falla_el_primero)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error"
    sin_nada_visible(datos)
    monkeypatch.undo()
    reintento_ok(datos)


def test_fallo_al_escribir_el_manifiesto(datos, monkeypatch):
    def falla(self, destino, manifiesto):
        (destino / "manifest.json.tmp").write_text("{ medio", encoding="utf-8")
        raise OSError("sin espacio")

    monkeypatch.setattr(Almacen, "_escribir_manifiesto", falla)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error"
    sin_nada_visible(datos)
    assert not list(datos.rglob("manifest.json.tmp")), "manifiesto a medias en el árbol"
    monkeypatch.undo()
    reintento_ok(datos)


def test_fallo_en_el_renombrado_final_del_manifiesto(datos, monkeypatch):
    real = os.replace

    def falla_el_del_manifiesto(src, dst, *a, **k):
        if str(dst).endswith("manifest.json"):
            raise OSError("renombrado imposible")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(almacen.os, "replace", falla_el_del_manifiesto)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error"
    sin_nada_visible(datos)
    assert not list(datos.rglob("manifest.json.tmp"))
    monkeypatch.undo()
    reintento_ok(datos)


def test_fallo_al_escribir_ops_deja_captura_consistente(datos, monkeypatch):
    """La captura ya está completa (con manifiesto); solo falta la línea de ops. Nada a medias."""

    def falla(self, registro):
        raise OSError("ops de solo lectura")

    monkeypatch.setattr(Almacen, "registrar_ejecucion", falla)
    with pytest.raises(OSError):
        ejecutar(datos, generar_filas(), dia(0), auditar=False)
    monkeypatch.undo()
    auditar_datos(datos)
    assert n_bronce(datos) == 1
    r = ejecutar(datos, generar_filas(), dia(0, hora=20))
    assert r["estado"] == "sin_cambios" and n_bronce(datos) == 1


def test_fallo_de_git_en_geo_no_pierde_la_captura_y_se_repara(datos, monkeypatch):
    real = geo._git

    def falla_commit(repo, *args, **k):
        if args[0] == "commit-tree":
            raise geo.ErrorCaptura("E_GIT", "git commit-tree falló (código 1)")
        return real(repo, *args, **k)

    monkeypatch.setattr(geo, "_git", falla_commit)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "ok" and r["geo"] == {"estado": "error"}
    assert geo.entradas_rama(datos) == []
    monkeypatch.undo()
    r2 = ejecutar(datos, generar_filas(), dia(0, hora=20))
    assert r2["estado"] == "sin_cambios" and any("reparada" in a for a in r2["avisos"])
    assert geo.entradas_rama(datos) == [("2026-12-14", 0)]


def test_directorio_de_datos_sin_git_omite_geo_sin_romper(tmp_path):
    d = tmp_path / "sin-git"
    d.mkdir()
    r = ejecutar(d, generar_filas(), dia(0))
    assert r["estado"] == "ok" and r["geo"]["estado"] == "omitido"


# ---- corte duro (sin que corra ningún finally) --------------------------------------------------


def test_corte_duro_tras_mover_el_directorio_no_deja_captura_visible(datos):
    ejecutar(datos, generar_filas(), dia(0))
    # Se simula un proceso muerto: revisiones en el árbol, sin manifiesto, en ambas zonas.
    for zona, rev in (("bronze", 1), ("quarantine", 2)):
        d = datos / zona / "openrta" / "capture_date=2026-12-14" / f"rev={rev:02d}"
        d.mkdir(parents=True)
        (d / "openrta.parquet").write_bytes(b"PAR1 a medias")
        (d / "manifest.json.tmp").write_text("{ medio", encoding="utf-8")
    alm = Almacen(datos)
    assert len(alm.capturas("bronze")) == 1 and alm.capturas("quarantine") == []  # no visibles
    r = ejecutar(
        datos,
        generar_filas({**CELDAS_BASE, (6372, "SEVILLA", 46, "Vivienda de uso turístico"): 121}),
        dia(0, 20),
        auditar=False,
    )
    assert any("incompletas apartadas" in a for a in r["avisos"])
    auditar_datos(datos, r)
    assert (datos / ".staging" / "incompletas").is_dir()


def test_cerrojo_huerfano_bloquea_con_mensaje_y_no_se_borra(datos):
    alm = Almacen(datos)
    alm.preparar()
    (alm.staging / "captura.lock").write_text("99999")
    r = ejecutar(datos, generar_filas(), dia(0), auditar=False)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_CERROJO")
    assert (alm.staging / "captura.lock").exists(), "una ejecución bloqueada no debe borrar el cerrojo ajeno"
    sin_nada_visible(datos)
    (alm.staging / "captura.lock").unlink()
    reintento_ok(datos)


def test_interrupcion_de_teclado_libera_cerrojo_y_limpia(datos):
    def descargador(_url, destino):
        destino.write_bytes(b"[")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        captura.capturar(datos, descargador=descargador, consultas=lambda: {})
    auditar_datos(datos)
    sin_nada_visible(datos)
    reintento_ok(datos)


def test_interrupcion_a_mitad_de_promocion_no_deja_visible(datos, monkeypatch):
    def interrumpe(self, destino, manifiesto):
        raise KeyboardInterrupt

    monkeypatch.setattr(Almacen, "_escribir_manifiesto", interrumpe)
    with pytest.raises(KeyboardInterrupt):
        ejecutar(datos, generar_filas(), dia(0), auditar=False)
    monkeypatch.undo()
    auditar_datos(datos)
    sin_nada_visible(datos)
    reintento_ok(datos)


def test_manifiesto_corrupto_falla_cerrado(datos):
    ejecutar(datos, generar_filas(), dia(0))
    (datos / "bronze/openrta/capture_date=2026-12-14/rev=00/manifest.json").write_text("", encoding="utf-8")
    r = ejecutar(datos, generar_filas(), dia(1), auditar=False)
    assert r["estado"] == "error"
    assert n_cuarentena(datos) == 0


# ---- concurrencia -------------------------------------------------------------------------------


def test_dos_ejecuciones_concurrentes_solo_una_escribe(datos):
    dentro, soltar = threading.Event(), threading.Event()
    resultados: dict[str, dict] = {}
    contenido = a_bytes(generar_filas())
    inner = descargador_de(contenido)

    def lento(url, destino):
        dentro.set()
        assert soltar.wait(30)
        return inner(url, destino)

    def lanzar_a():
        resultados["a"] = captura.capturar(datos, descargador=lento, consultas=lambda: {}, ahora=dia(0))

    t = threading.Thread(target=lanzar_a)
    t.start()
    assert dentro.wait(30)
    b = captura.capturar(datos, descargador=inner, consultas=lambda: {}, ahora=dia(0, 15))
    assert b["estado"] == "error" and b["motivos"][0].startswith("E_CERROJO")
    assert (datos / ".staging" / "captura.lock").exists(), "B no debe haber borrado el cerrojo de A"
    soltar.set()
    t.join(60)
    assert resultados["a"]["estado"] == "ok"
    auditar_datos(datos)
    assert n_bronce(datos) == 1 and len(runs(datos)) == 2


def test_rafaga_de_ejecuciones_simultaneas(datos):
    contenido = a_bytes(generar_filas())
    inicio = threading.Barrier(5)
    res: list[dict] = []

    def trabajo(i):
        inicio.wait(30)
        res.append(
            captura.capturar(datos, descargador=descargador_de(contenido), consultas=lambda: {}, ahora=dia(0, 10 + i))
        )

    hilos = [threading.Thread(target=trabajo, args=(i,)) for i in range(5)]
    [h.start() for h in hilos]
    [h.join(120) for h in hilos]
    assert len(res) == 5
    estados = sorted(r["estado"] for r in res)
    assert estados.count("ok") == 1, estados
    assert set(estados) <= {"ok", "sin_cambios", "error"}
    assert all(r["motivos"][0].startswith("E_CERROJO") for r in res if r["estado"] == "error")
    assert n_bronce(datos) == 1 and len(runs(datos)) == 5
    auditar_datos(datos)


# ---- reejecución --------------------------------------------------------------------------------


def test_reejecucion_tras_fallo_a_mitad_repite_el_trabajo_y_no_duplica(datos, monkeypatch):
    real = Almacen._escribir_manifiesto
    llamadas = []

    def falla_la_primera(self, destino, manifiesto):
        llamadas.append(1)
        if len(llamadas) == 1:
            raise OSError("corte")
        return real(self, destino, manifiesto)

    monkeypatch.setattr(Almacen, "_escribir_manifiesto", falla_la_primera)
    assert ejecutar(datos, generar_filas(), dia(0))["estado"] == "error"
    r = ejecutar(datos, generar_filas(), dia(0, 16))
    assert r["estado"] == "ok" and r["rev"] == 0
    assert ejecutar(datos, generar_filas(), dia(0, 18))["estado"] == "sin_cambios"
    assert [x["estado"] for x in runs(datos)] == ["error", "ok", "sin_cambios"]
    assert n_bronce(datos) == 1
