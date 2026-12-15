-- Por código (más estricto que por código y generación). Cero abiertas es válido: baja inferida.
select count(*) as abiertas
from {{ ref('dim_alojamiento_version') }}
where hasta is null
group by codigo
having count(*) > 1
