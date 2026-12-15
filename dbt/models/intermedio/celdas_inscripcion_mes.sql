-- Recuentos SIN suprimir de las viviendas presentes en la última observación, por mes de inscripción.
-- Los meses van de `inicio_registral` al de la última observación; lo demás, a la celda de mes nulo.
with ultimo as (
    select max_by(mes, n) as mes, max(fecha_observacion) as fecha from {{ ref('meses') }}
),

viviendas as (
    select
        case
            when fecha_inscripcion between cast('{{ var("inicio_registral") }}' as date) and (select fecha from ultimo)
                then cast(date_trunc('month', fecha_inscripcion) as date)
        end as mes
    from {{ ref('vut_mes') }}
    where mes = (select mes from ultimo)
),

universo as (
    select
        cast(
            unnest(generate_series(cast('{{ var("inicio_registral") }}' as date), (select mes from ultimo), interval 1 month))
            as date
        ) as mes
    union all
    select cast(null as date)
)

select
    u.mes,
    cast(count(v.uno) as integer) as viviendas
from universo as u
left join (select mes, 1 as uno from viviendas) as v on v.mes is not distinct from u.mes
group by u.mes
