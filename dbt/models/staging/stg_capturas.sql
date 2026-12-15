-- Revisiones válidas del bronce. Se parte de los manifiestos: sin manifiesto, la revisión no existe.
with manifiestos as (
    select
        {{ ruta_revision('filename') }} as captura,
        *
    from read_json(
        '{{ raiz_datos() }}/bronze/openrta/capture_date=*/rev=*/manifest.json',
        filename = true,
        hive_partitioning = false,
        columns = {
            estado: 'VARCHAR', captura_utc: 'VARCHAR', fecha_fuente: 'VARCHAR', fuente_sha256: 'VARCHAR',
            liberada_de: 'VARCHAR', liberacion: 'JSON', ficheros: 'JSON'
        }
    )
)

select
    captura,
    cast(regexp_extract(captura, 'capture_date=([0-9-]+)', 1) as date) as fecha,
    cast(regexp_extract(captura, 'rev=([0-9]+)', 1) as integer) as rev,
    -- Una cuarentena liberada se acepta cuando se libera, no cuando se descargó.
    cast(coalesce(liberacion ->> 'utc', captura_utc) as timestamp) as aceptada_utc,
    try_cast(fecha_fuente as timestamp) as fecha_fuente,
    fuente_sha256,
    liberada_de,
    cast(ficheros -> 'openrta.parquet' ->> 'filas' as bigint) as filas,
    ficheros -> 'openrta.parquet' ->> 'sha256' as parquet_sha256
from manifiestos
where captura <> '' and estado = 'valida'
