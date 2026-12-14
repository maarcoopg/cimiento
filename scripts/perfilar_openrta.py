"""Perfila OpenRTA (Registro de Turismo de Andalucía) y, opcionalmente, guarda una captura.

Uso:
    python scripts/perfilar_openrta.py                      # descarga, perfila y borra el crudo
    python scripts/perfilar_openrta.py --informe perfil.json
    python scripts/perfilar_openrta.py --capturar _interno/capturas
    python scripts/perfilar_openrta.py --local fichero.json # sin descarga (sin cabeceras HTTP)

Privacidad: el informe solo contiene recuentos y metadatos agregados; nunca filas,
códigos de registro, nombres ni coordenadas. La captura aplica la lista blanca de
contracts/openrta.yml y separa las coordenadas en geo.parquet (bronce-geo privado).
El fichero crudo se descarga a un directorio temporal fuera del repo y se borra al final.

Dependencias: duckdb, pyyaml, requests.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
import requests
import yaml

RAIZ = Path(__file__).resolve().parent.parent
CONTRATO = RAIZ / "contracts" / "openrta.yml"
CHUNK = 1 << 20


def cargar_contrato(ruta: Path = CONTRATO) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


def descargar(url: str, destino: Path) -> dict:
    """Descarga en streaming, calcula sha256 y devuelve metadatos HTTP útiles."""
    h = hashlib.sha256()
    n = 0
    with requests.get(url, stream=True, timeout=(30, 300), allow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for trozo in r.iter_content(CHUNK):
                f.write(trozo)
                h.update(trozo)
                n += len(trozo)
        cab = r.headers
        meta = {
            "url": url,
            "url_final": r.url,
            "redirecciones": [x.status_code for x in r.history],
            "status": r.status_code,
            "last_modified": cab.get("Last-Modified"),
            "etag": (cab.get("ETag") or "").strip('"') or None,
            "content_length": int(cab["Content-Length"]) if cab.get("Content-Length") else None,
            "content_type": cab.get("Content-Type"),
        }
    meta["bytes_recibidos"] = n
    meta["sha256"] = h.hexdigest()
    meta["tamano_coherente"] = meta["content_length"] in (None, n)
    return meta


def sha256_fichero(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(CHUNK), b""):
            h.update(trozo)
    return h.hexdigest()


def cargar(con: duckdb.DuckDBPyConnection, ruta: Path) -> None:
    # sample_size=-1: las claves guide_* solo aparecen en ~1.500 registros.
    ruta_sql = str(ruta).replace("\\", "/").replace("'", "''")
    con.execute(
        f"""create or replace table src as select * from read_json('{ruta_sql}',
        format='array', sample_size=-1, maximum_object_size=1000000000)"""
    )


def q(con, sql: str):
    return con.execute(sql).fetchall()


def q1(con, sql: str):
    return con.execute(sql).fetchone()[0]


def comprobar_contrato(con, contrato: dict) -> dict:
    presentes = {r[0]: r[1] for r in q(con, "describe src")}
    requeridas = set(contrato["columns"]) | set(contrato["geo_columns"])
    conocidas = requeridas | {c for lista in contrato["excluded"].values() for c in lista}
    opcionales = set(contrato["excluded"].get("personal_optional", []))
    return {
        "columnas_fuente": len(presentes),
        "tipos_fuente": presentes,
        "faltan_requeridas": sorted(requeridas - set(presentes)),  # fallo duro
        "nuevas_desconocidas": sorted(set(presentes) - conocidas),  # aviso
        "conocidas_ausentes": sorted(conocidas - set(presentes) - requeridas - opcionales),
    }


def perfilar(con, contrato: dict) -> dict:
    f = contrato["filter"]
    prov, mun = f["province_id"], f["analysis_municipality_id"]
    p: dict = {}
    p["filas"] = q1(con, "select count(*) from src")
    tipos = {r[0]: r[1] for r in q(con, "describe src")}
    cols = list(tipos)
    # Nulos: NULL, cadena vacía o «-» (la fuente usa «-» como «no publicado»).
    p["vacios_por_columna"] = {}
    for c, tipo in tipos.items():
        if tipo == "VARCHAR":
            expr = f"count(*) filter (where \"{c}\" is null or trim(\"{c}\") in ('', '-'))"
        else:
            expr = f"count(*) filter (where \"{c}\" is null)"
        p["vacios_por_columna"][c] = q1(con, f"select {expr} from src")

    # Identidad
    rc = "registration_code"
    p["identidad"] = {
        "registration_code_distintos": q1(con, f"select count(distinct {rc}) from src"),
        "registration_code_distintos_normalizado": q1(
            con, f"select count(distinct upper(trim({rc}))) from src"
        ),
        "registration_code_nulos": q1(con, f"select count(*) filter (where {rc} is null) from src"),
        "registration_code_con_minusculas": q1(
            con, f"select count(*) filter (where {rc} <> upper({rc})) from src"
        ),
        "registration_code_con_espacios": q1(
            con, f"select count(*) filter (where {rc} <> trim({rc})) from src"
        ),
        "id_distintos": q1(con, "select count(distinct id) from src"),
        "patrones": dict(
            q(
                con,
                f"""select regexp_replace(regexp_replace(upper({rc}), '[0-9]', '9', 'g'),
                '[A-Z]', 'A', 'g') pat, count(*) n from src group by 1 order by 2 desc""",
            )
        ),
        "prefijo_por_tipo": [
            {"prefijo": a, "tipo": b, "n": n}
            for a, b, n in q(
                con,
                f"""select upper(regexp_extract({rc}, '^([^/]*)/', 1)), objects_type_id, count(*)
                from src group by all order by 3 desc""",
            )
        ],
        # Abreviatura de provincia del código (VUT/SE/...) frente a la provincia declarada.
        "provincia_codigo_vs_declarada": [
            {"abrev": a, "provincia": b, "n": n}
            for a, b, n in q(
                con,
                f"""select upper(regexp_extract({rc}, '^[^/]+/([^/]+)/', 1)) a, provinces, count(*)
                from src where a <> '' group by all order by 1, 3 desc""",
            )
        ],
    }
    # Coherencia número de código frente a registration_date (VUT por provincia).
    con.execute(
        f"""create or replace temp view vut as
        select upper(regexp_extract({rc}, '^VUT/([A-Z]+)/', 1)) abrev,
               try_cast(regexp_extract({rc}, '^VUT/[A-Za-z]+/([0-9]+)', 1) as bigint) num,
               try_strptime(registration_date, '%Y%m%d')::date fecha
        from src where upper({rc}) like 'VUT/%'"""
    )
    p["identidad"]["vut_numero_vs_fecha"] = [
        {"abrev": a, "n": n, "spearman": round(s, 4) if s is not None else None,
         "pares_consecutivos_desordenados": d}
        for a, n, s, d in q(
            con,
            """with r as (
                 select abrev, num, fecha,
                   rank() over (partition by abrev order by num) rn,
                   rank() over (partition by abrev order by fecha) rf,
                   lag(fecha) over (partition by abrev order by num) fecha_prev
                 from vut where num is not null)
               select abrev, count(*), corr(rn, rf),
                 count(*) filter (where fecha < fecha_prev)
               from r group by 1 order by 2 desc""",
        )
    ]

    # Fechas
    p["fechas"] = {
        c: dict(
            zip(
                ["min", "max", "no_parsean", "antes_1950", "futuras"],
                q(
                    con,
                    f"""select min(d)::varchar, max(d)::varchar,
                      count(*) filter (where {c} is not null and d is null),
                      count(*) filter (where d < date '1950-01-01'),
                      count(*) filter (where d > current_date)
                    from (select {c}, try_strptime({c}, '%Y%m%d')::date d from src)""",
                )[0],
            )
        )
        for c in ("registration_date", "activity_start_date")
    }

    # Catálogos
    def vc(col, where="true"):
        return [{"valor": v, "n": n} for v, n in q(
            con, f'select "{col}", count(*) from src where {where} group by 1 order by 2 desc')]

    p["valores"] = {c: vc(c) for c in (
        "objects_type_id", "group", "modalities", "categories", "rental_type_ind",
        "shared_ind", "private_use_ind", "ind_pub_open_rta", "srid")}
    p["provincias"] = [
        {"province_id": a, "provincia": b, "n": n}
        for a, b, n in q(con, "select province_id, provinces, count(*) from src group by all order by 3 desc")
    ]
    p["municipio_id_vs_nombre"] = {
        "ids_con_varios_nombres": q1(con, """select count(*) from (select municipality_id from src
            group by 1 having count(distinct municipalities) > 1)"""),
        "nombres_con_varios_ids": q1(con, """select count(*) from (select municipalities from src
            group by 1 having count(distinct municipality_id) > 1)"""),
    }

    # Sevilla
    sev = f"province_id = {prov}"
    cap = f"municipality_id = {mun}"
    p["sevilla"] = {
        "provincia_filas": q1(con, f"select count(*) from src where {sev}"),
        "provincia_plazas": q1(con, f"select sum(tot_gen_places) from src where {sev}"),
        "capital_filas": q1(con, f"select count(*) from src where {cap}"),
        "capital_plazas": q1(con, f"select sum(tot_gen_places) from src where {cap}"),
        "capital_por_tipo": [
            {"tipo": t, "filas": n, "plazas": pl, "unidades": ua}
            for t, n, pl, ua in q(con, f"""select objects_type_id, count(*), sum(tot_gen_places),
                sum(tot_gen_ua) from src where {cap} group by 1 order by 2 desc""")
        ],
        "capital_vut_por_grupo": vc("group", f"{cap} and object_type_id = 46"),
        "capital_sin_coordenadas": q1(con, f"select count(*) from src where {cap} and coord_x is null"),
        "capital_srid": vc("srid", cap),
        # Caja aproximada del término municipal en EPSG:25830 (comprobación de cordura, no de límite).
        "capital_coords_fuera_caja_aprox": q1(con, f"""select count(*) from src where {cap}
            and coord_x is not null and not (try_cast(replace(coord_x, ',', '.') as double) between 225000 and 250000
            and try_cast(replace(coord_y, ',', '.') as double) between 4130000 and 4160000)"""),
        "capital_coords_no_numericas": q1(con, f"""select count(*) from src where {cap}
            and coord_x is not null and (try_cast(replace(coord_x, ',', '.') as double) is null
            or try_cast(replace(coord_y, ',', '.') as double) is null)"""),
        "provincia_codigo_duplicado": q1(con, f"""select count(*) from (select upper(trim(registration_code))
            from src where {sev} group by 1 having count(*) > 1)"""),
        "provincia_codigo_abrev_no_SE": q1(con, f"""select count(*) from src where {sev}
            and upper(registration_code) like '%/%/%' and upper(registration_code) not like '%/SE/%'"""),
    }
    # Formato de coordenadas (la fuente mezcla «,» y «.» como separador decimal).
    p["formato_coordenadas"] = {
        c: dict(q(con, f"""select coalesce(regexp_replace(regexp_replace({c}, '[0-9]+', '9', 'g'),
            '9+', '9', 'g'), '<nulo>'), count(*) from src group by 1 order by 2 desc"""))
        for c in ("coord_x", "coord_y")
    }
    # Datos personales visibles (recuentos de valores publicados, no los valores).
    p["pii_recuentos"] = {
        c: q1(con, f"select count(*) filter (where \"{c}\" is not null and trim(\"{c}\") not in ('', '-')) from src")
        for c in ("holder", "email", "phone", "mobile", "url", "establishment_address",
                  "catastral_ref", "name", "guide_email", "guide_phone", "guide_mobile", "guide_fax")
        if c in cols
    }
    return p


def capturar(con, contrato: dict, meta: dict, base: Path, captura_utc: dt.datetime) -> dict:
    destino = base / captura_utc.strftime("%Y-%m-%d")
    if (destino / "manifest.json").exists():
        raise SystemExit(f"La captura {destino.name} ya existe (inmutable); no se sobrescribe.")
    destino.mkdir(parents=True, exist_ok=True)
    prov = contrato["filter"]["province_id"]

    def select(cols: dict) -> str:
        partes = []
        for c, spec in cols.items():
            t = spec["type"]
            if t == "DATE":
                partes.append(f"try_strptime(\"{c}\", '{spec['format']}')::date as \"{c}\"")
            elif t == "DOUBLE":
                partes.append(f"try_cast(replace(\"{c}\", ',', '.') as double) as \"{c}\"")
            else:
                partes.append(f"cast(\"{c}\" as {t}) as \"{c}\"")
        return ", ".join(partes)

    ficheros = {}
    for nombre, cols in (("openrta.parquet", contrato["columns"]), ("geo.parquet", contrato["geo_columns"])):
        tmp = destino / (nombre + ".tmp")
        ruta_sql = str(tmp).replace("\\", "/")
        con.execute(
            f"""copy (select {select(cols)} from src where province_id = {prov}
            order by registration_code) to '{ruta_sql}' (format parquet, compression zstd)"""
        )
        final = destino / nombre
        tmp.replace(final)
        filas = q1(con, f"select count(*) from read_parquet('{str(final).replace(chr(92), '/')}')")
        ficheros[nombre] = {
            "sha256": sha256_fichero(final),
            "bytes": final.stat().st_size,
            "filas": filas,
            "columnas": {c: s["type"] for c, s in cols.items()},
        }

    try:
        sha_codigo = subprocess.run(
            ["git", "-C", str(RAIZ), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        sha_codigo = None
    manifest = {
        "fuente": "openrta",
        "capture_date": captura_utc.strftime("%Y-%m-%d"),
        "captura_utc": captura_utc.isoformat(timespec="seconds"),
        "revision": 0,
        "fuente_last_modified": meta.get("last_modified"),
        "fuente_etag": meta.get("etag"),
        "fuente_url": meta.get("url"),
        "fuente_url_final": meta.get("url_final"),
        "fuente_sha256": meta.get("sha256"),
        "fuente_bytes": meta.get("bytes_recibidos"),
        "fuente_filas_andalucia": q1(con, "select count(*) from src"),
        "filtro": {"province_id": prov},
        "contrato_version": contrato["version"],
        "duckdb_version": duckdb.__version__,
        "codigo_sha": sha_codigo,
        "ficheros": ficheros,
    }
    # El manifiesto se escribe el último: la captura solo «existe» cuando está.
    (destino / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--local", type=Path, help="JSON ya descargado (no hace petición HTTP)")
    ap.add_argument("--informe", type=Path, help="escribe el perfil agregado en este JSON")
    ap.add_argument("--capturar", type=Path, help="directorio base de capturas (privado)")
    ap.add_argument("--conservar-crudo", action="store_true", help="no borrar el fichero descargado")
    args = ap.parse_args(argv)

    contrato = cargar_contrato()
    captura_utc = dt.datetime.now(dt.timezone.utc)
    tmpdir = None
    try:
        if args.local:
            if args.capturar:
                raise SystemExit("--capturar exige descarga real (hace falta Last-Modified y sha256 de la fuente).")
            crudo, meta = args.local, {"url": None, "sha256": sha256_fichero(args.local)}
        else:
            tmpdir = Path(tempfile.mkdtemp(prefix="openrta_"))
            crudo = tmpdir / "openrta.json"
            meta = descargar(contrato["source"]["url"], crudo)
        con = duckdb.connect()
        cargar(con, crudo)
        informe = {"descarga": meta, "contrato": comprobar_contrato(con, contrato)}
        if informe["contrato"]["faltan_requeridas"]:
            print(json.dumps(informe["contrato"], ensure_ascii=False, indent=2))
            raise SystemExit("Faltan columnas requeridas por el contrato: fallo duro.")
        informe["perfil"] = perfilar(con, contrato)
        if args.capturar:
            informe["captura"] = capturar(con, contrato, meta, args.capturar, captura_utc)
        texto = json.dumps(informe, ensure_ascii=False, indent=2, default=str)
        if args.informe:
            args.informe.write_text(texto, encoding="utf-8", newline="\n")
        else:
            sys.stdout.reconfigure(encoding="utf-8")
            print(texto)
        con.close()
    finally:
        if tmpdir and not args.conservar_crudo:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
