-- Meses con observación en los que tampoco puede publicarse el total de ciudad: es menor que el
-- mínimo o ninguna supresión por barrio evitaría despejar una celda a partir de él. Privado.
with total as (
    select mes, count(*) as viviendas from {{ ref('vut_mes') }} group by mes
)

select
    m.mes,
    coalesce(t.viviendas, 0) < {{ var('min_celda') }} or coalesce(s.total_suprimible, false) as total_suprimible
from {{ ref('meses') }} as m
left join total as t on t.mes = m.mes
left join {{ ref('supresion_barrio_mes') }} as s on s.grupo = m.mes
where m.n is not null
