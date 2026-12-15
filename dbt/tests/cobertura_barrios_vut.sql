-- Al menos el 98 % de las viviendas de uso turístico de la capital tiene barrio en la última
-- observación con asignación. También falla si no hay ninguna asignación.
with ultima as (
    select o.captura, a.version_cartografia
    from {{ ref('observaciones') }} as o
    inner join {{ ref('stg_asignaciones') }} as a on a.captura = o.captura
    order by o.n desc, a.orden_cartografia desc
    limit 1
),

viviendas as (
    select count(*) as total, count(a.barrio_id) as con_barrio
    from ultima as u
    inner join {{ ref('stg_openrta') }} as r on r.captura = u.captura
    left join {{ ref('asignacion_barrio') }} as a
        on a.captura = r.captura and a.codigo = r.codigo and a.version_cartografia = u.version_cartografia
    where r.municipio_id = {{ var('municipio_capital') }} and r.tipo_id = {{ var('tipo_vut') }}
)

select total, con_barrio
from viviendas
where total = 0 or con_barrio < {{ var('min_cobertura_barrio') }} * total
