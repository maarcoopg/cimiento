-- Parte de las capturas efectivas: una sin ninguna fila también debe fallar.
with efectivas as (
    select distinct captura from {{ ref('observaciones') }}
)

select c.captura
from efectivas as e
inner join {{ ref('stg_capturas') }} as c on c.captura = e.captura
left join {{ ref('stg_openrta') }} as r on r.captura = e.captura
group by c.captura, c.filas
having count(r.captura) <> c.filas
