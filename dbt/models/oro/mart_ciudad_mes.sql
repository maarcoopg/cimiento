-- Publicable. Total de la capital por mes: stock, plazas, cobertura de barrio y movimientos observados.
-- Estados: publicado, suprimido, sin_dato (no hay observación o cartografía) y no_aplica (con las
-- observaciones que hay todavía no puede existir: depende del calendario, nunca del recuento).
with stock as (
    select
        mes,
        count(*) as viviendas,
        sum(plazas) as plazas,
        count(barrio_id) as con_barrio
    from {{ ref('vut_mes') }}
    group by mes
),

base as (
    select
        m.*,
        s.viviendas,
        s.plazas,
        s.con_barrio,
        t.total_suprimible,
        -- Stock, altas, bajas y ausentes cuadran entre dos meses seguidos con dato: si falta uno de
        -- los dos stocks, publicar los movimientos lo devolvería.
        coalesce(t.total_suprimible, false)
        or coalesce(lag(t.total_suprimible ignore nulls) over (order by m.mes), false) as stock_oculto,
        case when m.admite_altas then v.altas end as altas,
        case when m.admite_bajas then v.bajas end as bajas,
        case when m.admite_ausentes then v.ausentes end as ausentes
    from {{ ref('meses') }} as m
    left join stock as s on s.mes = m.mes
    left join {{ ref('supresion_total_mes') }} as t on t.mes = m.mes
    inner join {{ ref('movimientos_mes') }} as v on v.mes = m.mes
),

reglas_del_mes as (
    select
        *,
        stock_oculto or {{ oculta_movimientos('altas', 'bajas', 'ausentes') }} as oculta_por_si_mismo,
        {{ oculta_salidas('bajas', 'ausentes') }} as oculta_salidas
    from base
),

-- El balance de un mes incluye los ausentes del anterior: si están suprimidos, publicar los
-- movimientos de este los despejaría. Solo ocurre el primer día de un mes, hasta que se resuelven.
reglas as (
    select
        *,
        oculta_por_si_mismo or coalesce(
            lag(
                case when n is not null then admite_ausentes and coalesce(oculta_por_si_mismo or oculta_salidas, false) end
                ignore nulls
            ) over (order by mes),
            false
        ) as oculta_todo
    from reglas_del_mes
),

estados as (
    select
        *,
        case when n is null then 'sin_dato' when total_suprimible then 'suprimido' else 'publicado' end as estado_stock,
        case
            when n is null or version_cartografia is null then 'sin_dato'
            when total_suprimible then 'suprimido'
            -- El porcentaje acota la celda «sin barrio»: se oculta con ella.
            when (
                select b.estado from {{ ref('mart_barrio_mes') }} as b
                where b.mes = reglas.mes and b.barrio_id = '{{ var("sin_barrio") }}'
            ) = 'publicado' then 'publicado'
            else 'suprimido'
        end as estado_con_barrio,
        case
            when n is null then 'sin_dato'
            when not admite_altas then 'no_aplica'
            when oculta_todo then 'suprimido'
            else 'publicado'
        end as estado_altas,
        case
            when n is null then 'sin_dato'
            when not admite_bajas then 'no_aplica'
            when oculta_todo or oculta_salidas then 'suprimido'
            else 'publicado'
        end as estado_bajas,
        case
            when n is null then 'sin_dato'
            when not admite_ausentes then 'no_aplica'
            when oculta_todo or oculta_salidas then 'suprimido'
            else 'publicado'
        end as estado_ausentes
    from reglas
)

select
    mes,
    fecha_observacion,
    dias_observados,
    dias_desconocidos,
    es_provisional,
    es_parcial,
    bajas_cerradas,
    version_cartografia,
    estado_stock,
    cast(case when estado_stock = 'publicado' then viviendas end as integer) as viviendas,
    cast(case when estado_stock = 'publicado' then plazas end as integer) as plazas,
    estado_con_barrio,
    cast(
        case when estado_con_barrio = 'publicado' then round(100.0 * con_barrio / viviendas, 1) end as decimal(4, 1)
    ) as pct_con_barrio,
    estado_altas,
    case when estado_altas = 'publicado' then altas end as altas_observadas,
    estado_bajas,
    case when estado_bajas = 'publicado' then bajas end as bajas_inferidas,
    estado_ausentes,
    case when estado_ausentes = 'publicado' then ausentes end as ausentes_provisionales
from estados
