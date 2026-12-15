with ultima as (
    select r.codigo
    from {{ ref('observaciones') }} as o
    inner join {{ ref('stg_openrta') }} as r on r.captura = o.captura
    where o.n = (select max(n) from {{ ref('observaciones') }})
),

presentes as (
    select codigo from {{ ref('estado_actual') }} where estado = 'presente'
)

select 1 as diferencia
from ultima
full join presentes on presentes.codigo = ultima.codigo
where ultima.codigo is null or presentes.codigo is null
