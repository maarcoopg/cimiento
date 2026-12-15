-- Con el total publicado, las celdas suprimidas de un mes son ninguna o al menos tres, y lo que
-- suman llega al mínimo. El ataque completo está en src/collacion/deduccion.py.
with barrios as (
    select
        c.mes,
        c.viviendas - coalesce(sum(b.viviendas), 0) as resto,
        count(*) filter (where b.estado = 'suprimido') as suprimidas
    from {{ ref('mart_ciudad_mes') }} as c
    inner join {{ ref('mart_barrio_mes') }} as b on b.mes = c.mes
    where c.estado_stock = 'publicado'
    group by c.mes, c.viviendas
)

select mes, suprimidas
from barrios
where
    (suprimidas = 0 and resto <> 0)
    or (suprimidas > 0 and (suprimidas < 3 or resto < {{ var('min_celda') }}))
