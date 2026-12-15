-- Calendario desde la primera observación: cada día es observado o desconocido (con motivo).
with limites as (
    select
        (select min(fecha) from {{ ref('observaciones') }}) as desde,
        greatest(
            (select max(fecha) from {{ ref('observaciones') }}),
            (select max(fecha) from {{ ref('stg_ejecuciones') }})
        ) as hasta
),

dias as (
    select cast(unnest(generate_series(desde, hasta, interval 1 day)) as date) as fecha from limites
),

intentos as (
    select
        fecha,
        bool_or(estado = 'cuarentena') as hay_cuarentena,
        bool_or(estado = 'error') as hay_error
    from {{ ref('stg_ejecuciones') }}
    group by fecha
)

select
    d.fecha,
    o.n is not null as es_observado,
    case
        when o.n is not null then null
        when i.hay_cuarentena then 'cuarentena'
        when i.hay_error then 'error'
        when i.fecha is not null then 'otro'
        else 'sin_ejecucion'
    end as motivo_desconocido
from dias as d
left join {{ ref('observaciones') }} as o on o.fecha = d.fecha
left join intentos as i on i.fecha = d.fecha
