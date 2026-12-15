-- Cada Parquet de asignación es, byte a byte, el que describe su manifiesto. Sus columnas las limita
-- la captura (collacion.barrios) antes de guardarlo: nunca coordenadas ni distancias.
with leidos as (
    select
        regexp_extract(replace(filename, '\', '/'), '(asignacion_barrio/.*)/[^/]+$', 1) as asignacion,
        sha256(content) as sha256_real
    from read_blob('{{ raiz_datos() }}/asignacion_barrio/capture_date=*/rev=*/cartografia=*/asignacion.parquet')
)

select a.asignacion
from {{ ref('stg_asignaciones') }} as a
left join leidos as l on l.asignacion = a.asignacion
where l.sha256_real is distinct from a.parquet_sha256
