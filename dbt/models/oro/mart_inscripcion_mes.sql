-- Publicable. Serie registral: viviendas presentes en la última observación según su mes de
-- inscripción. Solo ve a las supervivientes; no son altas observadas y nunca se suman a ellas.
-- La fila de mes nulo reúne las inscripciones sin fecha o fuera del rango: con ella, la suma de la
-- serie es el total de ciudad, así que se suprime con la misma regla que los barrios.
with umbral as (
    {{ umbral_supresion(ref('celdas_inscripcion_mes'), 'true') | indent(4) }}
),

total as (
    select s.total_suprimible
    from {{ ref('supresion_total_mes') }} as s
    inner join {{ ref('meses') }} as m on m.mes = s.mes
    where m.n is not null
    order by m.n desc
    limit 1
),

estados as (
    select
        c.mes,
        c.viviendas,
        case
            when not t.total_suprimible and (u.umbral is null or c.viviendas > u.umbral) then 'publicado'
            else 'suprimido'
        end as estado
    from {{ ref('celdas_inscripcion_mes') }} as c
    cross join umbral as u
    cross join total as t
)

select
    mes as mes_inscripcion,
    estado,
    case when estado = 'publicado' then viviendas end as inscripciones
from estados
