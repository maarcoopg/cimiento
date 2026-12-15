-- El Parquet de cada revisión válida es, byte a byte, el que describe su manifiesto.
with leidos as (
    select {{ ruta_revision('filename') }} as captura, sha256(content) as sha256_real
    from read_blob('{{ raiz_datos() }}/bronze/openrta/capture_date=*/rev=*/openrta.parquet')
)

select c.captura
from {{ ref('stg_capturas') }} as c
left join leidos as l on l.captura = c.captura
where l.sha256_real is distinct from c.parquet_sha256
