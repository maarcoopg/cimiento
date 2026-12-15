-- Registro de ejecuciones. Las líneas ilegibles se saltan, igual que en collacion.almacen.
select
    coalesce(tipo, 'captura') as tipo,
    estado,
    cast(capture_date as date) as fecha,
    rev,
    igual_a,
    cast(inicio_utc as timestamp) as inicio_utc
from read_json(
    '{{ raiz_datos() }}/ops/pipeline_runs.jsonl',
    format = 'newline_delimited',
    ignore_errors = true,
    columns = {
        tipo: 'VARCHAR', estado: 'VARCHAR', capture_date: 'VARCHAR', rev: 'INTEGER', igual_a: 'VARCHAR',
        inicio_utc: 'VARCHAR'
    }
)
where capture_date is not null
