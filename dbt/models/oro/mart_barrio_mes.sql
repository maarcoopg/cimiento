-- Publicable. Viviendas de uso turístico y plazas por barrio y mes, ya con supresión.
-- `estado` no distingue supresión primaria de complementaria; un cero también sale «suprimido».
-- Un mes sin observación repite los barrios de la última cartografía conocida como «sin_dato».
with relleno as (
    select
        mes,
        last_value(version_cartografia ignore nulls) over (
            order by mes rows between unbounded preceding and current row
        ) as version_cartografia
    from {{ ref('meses') }}
),

celdas as (
    select
        c.mes,
        c.version_cartografia,
        c.barrio_id,
        case when s.umbral is null or c.viviendas > s.umbral then 'publicado' else 'suprimido' end as estado,
        c.viviendas,
        c.plazas
    from {{ ref('celdas_barrio_mes') }} as c
    inner join {{ ref('supresion_barrio_mes') }} as s on s.grupo = c.mes
    union all
    select r.mes, r.version_cartografia, b.barrio_id, 'sin_dato', null, null
    from relleno as r
    inner join {{ ref('meses') }} as m on m.mes = r.mes and m.version_cartografia is null
    inner join (
        select version_cartografia, barrio_id from {{ ref('stg_barrios') }}
        union all
        select distinct version_cartografia, '{{ var("sin_barrio") }}' from {{ ref('stg_barrios') }}
    ) as b on b.version_cartografia = r.version_cartografia
)

select
    c.mes,
    m.fecha_observacion,
    m.dias_observados,
    m.dias_desconocidos,
    m.es_provisional,
    m.es_parcial,
    c.version_cartografia,
    c.barrio_id,
    case when c.barrio_id = '{{ var("sin_barrio") }}' then 'Sin barrio' else coalesce(b.barrio, c.barrio_id) end as barrio,
    b.distrito,
    c.estado,
    case when c.estado = 'publicado' then c.viviendas end as viviendas,
    case when c.estado = 'publicado' then c.plazas end as plazas
from celdas as c
inner join {{ ref('meses') }} as m on m.mes = c.mes
left join {{ ref('stg_barrios') }} as b
    on b.version_cartografia = c.version_cartografia and b.barrio_id = c.barrio_id
