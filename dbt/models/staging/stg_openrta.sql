{{ config(
    pre_hook="set variable ficheros_bronce = (
        select list(distinct '{{ raiz_datos() }}/' || captura || '/openrta.parquet') from {{ ref('observaciones') }}
    )"
) }}
-- Filas del bronce de las capturas que cuentan como observación, una vez por captura aunque la
-- repitan varios días «sin_cambios». Solo se abren esos ficheros, nunca un glob.
-- depends_on: {{ ref('observaciones') }}
with filas as (
    select
        {{ ruta_revision('filename') }} as captura,
        {{ codigo_normalizado('registration_code') }} as codigo,
        id as id_fuente,
        registration_date as fecha_inscripcion,
        province_id as provincia_id,
        municipality_id as municipio_id,
        municipalities as municipio,
        nullif(nullif(trim(postal_code), ''), '-') as codigo_postal,
        object_type_id as tipo_id,
        objects_type_id as tipo,
        group_id as grupo_id,
        "group" as grupo,
        category_id as categoria_id,
        categories as categoria,
        modality_id as modalidad_id,
        modalities as modalidad,
        nullif(nullif(trim(rental_type_ind), ''), '-') as rental_type_ind,
        tot_gen_places as plazas,
        tot_gen_ua as unidades
    from read_parquet(
        getvariable('ficheros_bronce'), filename = true, hive_partitioning = false, union_by_name = true
    )
)

select
    *,
    {{ clave_hash(atributos_versionados()) }} as hash_atributos
from filas
