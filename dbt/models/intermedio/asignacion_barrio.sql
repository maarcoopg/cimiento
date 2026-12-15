{{ config(
    pre_hook="set variable ficheros_asignacion = (
        select list('{{ raiz_datos() }}/' || asignacion || '/asignacion.parquet') from {{ ref('stg_asignaciones') }}
        where captura in (select captura from {{ ref('observaciones') }})
    )"
) }}
-- Barrio de cada alojamiento de la capital según cada cartografía, en las capturas que cuentan como
-- observación. Sin fila no hay dato: el barrio es desconocido, no «ninguno».
-- depends_on: {{ ref('stg_asignaciones') }}, {{ ref('observaciones') }}
{%- set contar -%}
select count(*) from {{ ref('stg_asignaciones') }} where captura in (select captura from {{ ref('observaciones') }})
{%- endset %}
{%- if execute and run_query(contar).columns[0].values()[0] > 0 %}
with filas as (
    select
        regexp_extract(replace(filename, '\', '/'), '(asignacion_barrio/.*)/[^/]+$', 1) as asignacion,
        codigo,
        barrio_id,
        estado
    from read_parquet(getvariable('ficheros_asignacion'), filename = true, hive_partitioning = false)
)

select
    a.captura,
    f.codigo,
    a.version_cartografia,
    a.orden_cartografia,
    f.estado,
    f.barrio_id
from filas as f
inner join {{ ref('stg_asignaciones') }} as a on a.asignacion = f.asignacion
{%- else %}
select
    null::varchar as captura, null::varchar as codigo, null::varchar as version_cartografia,
    null::integer as orden_cartografia, null::varchar as estado, null::varchar as barrio_id
where false
{%- endif %}
