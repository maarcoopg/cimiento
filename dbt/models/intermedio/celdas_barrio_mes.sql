-- Recuentos SIN suprimir por mes y barrio, con los barrios a cero y la celda «sin-barrio».
-- Privado: lo publicable es mart_barrio_mes.
with universo as (
    select m.mes, m.version_cartografia, b.barrio_id
    from {{ ref('meses') }} as m
    inner join (
        select version_cartografia, barrio_id from {{ ref('stg_barrios') }}
        union
        select version_cartografia, barrio_id from {{ ref('asignacion_barrio') }} where barrio_id is not null
    ) as b on b.version_cartografia = m.version_cartografia
    union all
    select mes, version_cartografia, '{{ var("sin_barrio") }}' from {{ ref('meses') }}
    where version_cartografia is not null
),

recuentos as (
    select mes, coalesce(barrio_id, '{{ var("sin_barrio") }}') as barrio_id, count(*) as viviendas, sum(plazas) as plazas
    from {{ ref('vut_mes') }}
    group by all
)

select
    u.mes,
    u.version_cartografia,
    u.barrio_id,
    cast(coalesce(r.viviendas, 0) as integer) as viviendas,
    cast(coalesce(r.plazas, 0) as integer) as plazas
from universo as u
left join recuentos as r on r.mes = u.mes and r.barrio_id = u.barrio_id
