-- Cada asignación tiene exactamente los alojamientos de la capital de su captura.
with esperadas as (
    select a.captura, a.version_cartografia, a.filas, r.codigo
    from {{ ref('stg_asignaciones') }} as a
    inner join {{ ref('stg_openrta') }} as r on r.captura = a.captura
    where r.municipio_id = {{ var('municipio_capital') }}
)

select coalesce(e.captura, a.captura) as captura
from esperadas as e
full join {{ ref('asignacion_barrio') }} as a
    on a.captura = e.captura and a.version_cartografia = e.version_cartografia and a.codigo = e.codigo
group by 1, coalesce(e.version_cartografia, a.version_cartografia)
having count(e.codigo) <> count(*) or count(a.codigo) <> count(*) or max(e.filas) <> count(*)
