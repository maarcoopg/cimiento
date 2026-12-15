-- La variación del stock entre dos meses con dato se explica entera con los movimientos de la plata.
-- El primer mes se compara con la primera observación.
with stock as (
    select m.mes, m.n, count(v.codigo) as viviendas
    from {{ ref('meses') }} as m
    left join {{ ref('vut_mes') }} as v on v.mes = m.mes
    where m.n is not null
    group by m.mes, m.n
),

inicial as (
    select count(*) as viviendas
    from {{ ref('observaciones') }} as o
    inner join {{ ref('stg_openrta') }} as r on r.captura = o.captura
    where o.n = 1 and r.municipio_id = {{ var('municipio_capital') }} and r.tipo_id = {{ var('tipo_vut') }}
),

saldos as (
    select
        s.mes,
        s.viviendas + x.ausentes + x.transitorios as vigentes,
        x.altas + x.reapariciones + x.entradas - x.bajas - x.salidas as neto
    from stock as s
    inner join {{ ref('movimientos_mes') }} as x on x.mes = s.mes
)

select mes, vigentes, neto
from saldos
qualify vigentes - coalesce(lag(vigentes) over (order by mes), (select viviendas from inicial)) <> neto
