-- Nada de lo presente en la primera observación válida puede figurar como alta observada.
select e.fecha
from {{ ref('eventos_alojamiento') }} as e
left join {{ ref('observaciones') }} as o on o.n = 1
left join {{ ref('stg_openrta') }} as r on r.captura = o.captura and r.codigo = e.codigo
where e.tipo = 'alta_observada' and (e.fecha = o.fecha or r.codigo is not null)
