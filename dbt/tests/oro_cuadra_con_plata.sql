-- Las celdas sin suprimir suman el stock de cada mes, y las inscripciones, el del último.
with stock as (
    select mes, count(*) as viviendas, sum(plazas) as plazas from {{ ref('vut_mes') }} group by mes
),

barrios as (
    select mes, sum(viviendas) as viviendas, sum(plazas) as plazas from {{ ref('celdas_barrio_mes') }} group by mes
)

select 'barrios' as tabla, s.mes
from stock as s
inner join barrios as b on b.mes = s.mes
where b.viviendas <> s.viviendas or b.plazas <> s.plazas
union all
select 'inscripciones', max(mes)
from stock
having (select sum(viviendas) from {{ ref('celdas_inscripcion_mes') }}) <> arg_max(viviendas, mes)
