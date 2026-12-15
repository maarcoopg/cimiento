select c.captura
from {{ ref('stg_capturas') }} as c
inner join {{ ref('stg_openrta') }} as r on r.captura = c.captura
group by c.captura, c.filas
having count(*) <> c.filas
