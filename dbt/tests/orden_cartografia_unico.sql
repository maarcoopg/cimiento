-- Cada cartografía tiene siempre el mismo orden de activación, y ninguna lo comparte con otra.
select 'versión con varios órdenes' as problema
from {{ ref('stg_asignaciones') }}
group by version_cartografia
having count(distinct orden_cartografia) > 1
union all
select 'orden con varias versiones'
from {{ ref('stg_asignaciones') }}
group by orden_cartografia
having count(distinct version_cartografia) > 1
