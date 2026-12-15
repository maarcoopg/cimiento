-- Asignaciones de barrio guardadas por la captura: una por captura y versión de cartografía.
-- `read_text` admite que no haya ninguna (repo de datos anterior a F5); `read_json`, no.
with manifiestos as (
    select
        replace(filename, '\', '/') as fichero,
        cast(content as json) as m
    from read_text('{{ raiz_datos() }}/asignacion_barrio/capture_date=*/rev=*/cartografia=*/manifest.json')
),

asignaciones as (
    select
        regexp_extract(fichero, '(asignacion_barrio/capture_date=[0-9-]+/rev=\d+/cartografia=[0-9a-f]+)/[^/]+$', 1)
            as asignacion,
        m ->> 'version_cartografia' as version_cartografia,
        cast(m ->> 'calculada_utc' as timestamp) as calculada_utc,
        cast(m ->> 'filas' as bigint) as filas,
        m ->> 'sha256' as parquet_sha256
    from manifiestos
)

select
    asignacion,
    regexp_replace(asignacion, '^asignacion_barrio/(.*)/cartografia=.*$', 'bronze/openrta/\1') as captura,
    version_cartografia,
    -- Las cartografías se ordenan por su primer uso.
    cast(dense_rank() over (order by primer_uso_utc, version_cartografia) as integer) as orden_cartografia,
    calculada_utc,
    filas,
    parquet_sha256
from (
    select *, min(calculada_utc) over (partition by version_cartografia) as primer_uso_utc from asignaciones
)
