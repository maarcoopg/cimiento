-- Un «supersede» que no apunta a una revisión válida de su fecha se ignoraría en silencio.
select e.fecha, e.rev
from {{ ref('stg_ejecuciones') }} as e
left join {{ ref('stg_capturas') }} as c on c.fecha = e.fecha and c.rev = e.rev
where e.tipo = 'supersede' and (c.captura is null or e.estado is distinct from 'ok')
