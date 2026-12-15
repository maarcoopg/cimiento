-- Un mes por fila desde la primera observación. El estado del mes es el de su última observación
-- válida; un mes sin ninguna no se rellena. Todo sale de los datos, nada del reloj.
with dias as (
    select
        cast(date_trunc('month', d.fecha) as date) as mes,
        d.fecha,
        d.es_observado,
        o.n
    from {{ ref('dias_captura') }} as d
    left join {{ ref('observaciones') }} as o on o.fecha = d.fecha
),

por_mes as (
    select
        mes,
        min(n) as n_primera,
        max(n) as n,
        max(fecha) filter (where es_observado) as fecha_observacion,
        cast(count(*) filter (where es_observado) as integer) as dias_observados,
        cast(count(*) filter (where not es_observado) as integer) as dias_desconocidos
    from dias
    group by mes
),

limites as (
    select min(fecha) as primer_dia, max(mes) as ultimo_mes, max(n) as n_final from dias
),

-- Cartografía del mes: la más reciente de la última captura ya asignada. Una sola para todo el mes.
cartografias as (
    select
        m.mes,
        a.version_cartografia
    from por_mes as m
    inner join {{ ref('observaciones') }} as o on o.n <= m.n
    inner join {{ ref('stg_asignaciones') }} as a on a.captura = o.captura
    qualify row_number() over (partition by m.mes order by o.n desc, a.orden_cartografia desc) = 1
)

select
    m.*,
    o.captura,
    c.version_cartografia,
    m.mes = l.ultimo_mes as es_provisional,
    m.mes = date_trunc('month', l.primer_dia) and m.mes <> l.primer_dia as es_parcial,
    -- Qué movimientos pueden existir ya, según el número de observaciones (no según los datos).
    -- Nada puede aparecer ni faltar antes de la observación 2; una baja se fecha en su primera ausencia,
    -- que tiene que caer en el mes y tener detrás las observaciones que la confirman.
    coalesce(m.n >= 2, false) as admite_altas,
    coalesce(
        greatest(m.n_primera, 2) <= m.n and greatest(m.n_primera, 2) + {{ var('n_ausencias') }} - 1 <= l.n_final, false
    ) as admite_bajas,
    coalesce(m.n >= 2 and l.n_final < m.n + {{ var('n_ausencias') }} - 1, false) as admite_ausentes,
    -- Con n_ausencias - 1 observaciones posteriores, toda ausencia del mes está resuelta.
    coalesce(l.n_final >= m.n + {{ var('n_ausencias') }} - 1, false) as bajas_cerradas
from por_mes as m
cross join limites as l
left join {{ ref('observaciones') }} as o on o.n = m.n
left join cartografias as c on c.mes = m.mes
{%- if var('oro_hasta_mes') %}
-- Edición mensual: los meses posteriores no salen, pero sus observaciones sí cierran las bajas de este.
where m.mes <= cast('{{ var("oro_hasta_mes") }}-01' as date)
{%- endif %}
