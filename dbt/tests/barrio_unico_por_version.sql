-- Los cambios de barrio son exactamente los que ve la cartografía que decide, también cuando hay
-- varias. En cada presencia se mira el tramo abierto por el último cambio anterior y, en él, el último
-- barrio conocido por cada cartografía; decide la más antigua (y, para cada par de capturas, solo la
-- más antigua que comparten). Se comprueba sobre el resultado, sin repetir el cálculo del modelo.
with presencias as (
    select
        codigo, generacion, n, captura, cambia_barrio,
        coalesce(max(case when cambia_barrio then n end) over (
            partition by codigo, generacion order by n rows between unbounded preceding and 1 preceding
        ), 0) as n_tramo
    from {{ ref('presencias') }}
),

conocidas as (
    select p.*, a.orden_cartografia as orden, a.barrio_id
    from presencias as p
    inner join {{ ref('asignacion_barrio') }} as a
        on a.captura = p.captura and a.codigo = p.codigo and a.estado = 'asignado'
),

-- Quien solo ha estado en un barrio según cada cartografía no puede tener cambios.
con_varios as (
    select distinct codigo, generacion
    from conocidas
    group by codigo, generacion, orden
    having count(distinct barrio_id) > 1
),

pares as (
    select
        c.codigo, c.generacion, c.n, c.orden, c.barrio_id <> p.barrio_id as difiere,
        row_number() over (partition by c.codigo, c.generacion, c.n order by c.orden, p.n desc) as puesto
    from conocidas as c
    inner join con_varios as v on v.codigo = c.codigo and v.generacion = c.generacion
    inner join conocidas as p
        on p.codigo = c.codigo
        and p.generacion = c.generacion
        and p.orden = c.orden
        and p.n < c.n
        and p.n >= c.n_tramo
    where not exists (
        select 1
        from {{ ref('stg_asignaciones') }} as x
        inner join {{ ref('stg_asignaciones') }} as y on y.version_cartografia = x.version_cartografia
        where x.captura = p.captura and y.captura = c.captura and x.orden_cartografia < c.orden
    )
)

select p.n
from presencias as p
left join pares as d on d.codigo = p.codigo and d.generacion = p.generacion and d.n = p.n and d.puesto = 1
where p.cambia_barrio <> coalesce(d.difiere, false)
