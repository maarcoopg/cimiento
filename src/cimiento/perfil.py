"""Perfil agregado de OpenRTA (F0): recuentos y metadatos, nunca filas ni identificadores."""

from __future__ import annotations


def q(con, sql: str):
    return con.execute(sql).fetchall()


def q1(con, sql: str):
    return con.execute(sql).fetchone()[0]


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
            expr = f'count(*) filter (where "{c}" is null)'
        p["vacios_por_columna"][c] = q1(con, f"select {expr} from src")

    # Identidad
    rc = "registration_code"
    p["identidad"] = {
        "registration_code_distintos": q1(con, f"select count(distinct {rc}) from src"),
        "registration_code_distintos_normalizado": q1(con, f"select count(distinct upper(trim({rc}))) from src"),
        "registration_code_nulos": q1(con, f"select count(*) filter (where {rc} is null) from src"),
        "registration_code_con_minusculas": q1(con, f"select count(*) filter (where {rc} <> upper({rc})) from src"),
        "registration_code_con_espacios": q1(con, f"select count(*) filter (where {rc} <> trim({rc})) from src"),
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
        {"abrev": a, "n": n, "spearman": round(s, 4) if s is not None else None, "pares_consecutivos_desordenados": d}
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
                strict=True,
            )
        )
        for c in ("registration_date", "activity_start_date")
    }

    # Catálogos
    def vc(col, where="true"):
        return [
            {"valor": v, "n": n}
            for v, n in q(con, f'select "{col}", count(*) from src where {where} group by 1 order by 2 desc')
        ]

    p["valores"] = {
        c: vc(c)
        for c in (
            "objects_type_id",
            "group",
            "modalities",
            "categories",
            "rental_type_ind",
            "shared_ind",
            "private_use_ind",
            "ind_pub_open_rta",
            "srid",
        )
    }
    p["provincias"] = [
        {"province_id": a, "provincia": b, "n": n}
        for a, b, n in q(con, "select province_id, provinces, count(*) from src group by all order by 3 desc")
    ]
    p["municipio_id_vs_nombre"] = {
        "ids_con_varios_nombres": q1(
            con,
            """select count(*) from (select municipality_id from src
            group by 1 having count(distinct municipalities) > 1)""",
        ),
        "nombres_con_varios_ids": q1(
            con,
            """select count(*) from (select municipalities from src
            group by 1 having count(distinct municipality_id) > 1)""",
        ),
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
            for t, n, pl, ua in q(
                con,
                f"""select objects_type_id, count(*), sum(tot_gen_places),
                sum(tot_gen_ua) from src where {cap} group by 1 order by 2 desc""",
            )
        ],
        "capital_vut_por_grupo": vc("group", f"{cap} and object_type_id = 46"),
        "capital_sin_coordenadas": q1(con, f"select count(*) from src where {cap} and coord_x is null"),
        "capital_srid": vc("srid", cap),
        # Caja aproximada del término municipal en EPSG:25830 (comprobación de cordura, no de límite).
        "capital_coords_fuera_caja_aprox": q1(
            con,
            f"""select count(*) from src where {cap}
            and coord_x is not null and not (try_cast(replace(coord_x, ',', '.') as double) between 225000 and 250000
            and try_cast(replace(coord_y, ',', '.') as double) between 4130000 and 4160000)""",
        ),
        "capital_coords_no_numericas": q1(
            con,
            f"""select count(*) from src where {cap}
            and coord_x is not null and (try_cast(replace(coord_x, ',', '.') as double) is null
            or try_cast(replace(coord_y, ',', '.') as double) is null)""",
        ),
        "provincia_codigo_duplicado": q1(
            con,
            f"""select count(*) from (select upper(trim(registration_code))
            from src where {sev} group by 1 having count(*) > 1)""",
        ),
        "provincia_codigo_abrev_no_SE": q1(
            con,
            f"""select count(*) from src where {sev}
            and upper(registration_code) like '%/%/%' and upper(registration_code) not like '%/SE/%'""",
        ),
    }
    # Formato de coordenadas (la fuente mezcla «,» y «.» como separador decimal).
    p["formato_coordenadas"] = {
        c: dict(
            q(
                con,
                f"""select coalesce(regexp_replace(regexp_replace({c}, '[0-9]+', '9', 'g'),
            '9+', '9', 'g'), '<nulo>'), count(*) from src group by 1 order by 2 desc""",
            )
        )
        for c in ("coord_x", "coord_y")
    }
    # Datos personales visibles (recuentos de valores publicados, no los valores).
    p["pii_recuentos"] = {
        c: q1(con, f"select count(*) filter (where \"{c}\" is not null and trim(\"{c}\") not in ('', '-')) from src")
        for c in (
            "holder",
            "email",
            "phone",
            "mobile",
            "url",
            "establishment_address",
            "catastral_ref",
            "name",
            "guide_email",
            "guide_phone",
            "guide_mobile",
            "guide_fax",
        )
        if c in cols
    }
    return p
