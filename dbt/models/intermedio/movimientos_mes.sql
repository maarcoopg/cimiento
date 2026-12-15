-- Altas, bajas y ausencias provisionales de VUT de la capital SIN suprimir, por mes. Privado.
-- Un cambio de tipo o de municipio no es alta ni baja: mueve el stock sin aparecer aquí.
with vut as (
    select
        codigo,
        generacion,
        num_version,
        num_version = max(num_version) over (partition by codigo, generacion) as es_ultima
    from {{ ref('dim_alojamiento_version') }}
    qualify municipio_id = {{ var('municipio_capital') }} and tipo_id = {{ var('tipo_vut') }}
),

eventos as (
    select cast(date_trunc('month', e.fecha) as date) as mes, e.tipo
    from {{ ref('eventos_alojamiento') }} as e
    inner join vut as v on v.codigo = e.codigo and v.generacion = e.generacion
    where (e.tipo = 'alta_observada' and v.num_version = 1) or (e.tipo = 'baja_inferida' and v.es_ultima)
),

ausentes as (
    select g.primera_ausencia_valida
    from {{ ref('dim_alojamiento_generacion') }} as g
    inner join vut as v on v.codigo = g.codigo and v.generacion = g.generacion and v.es_ultima
    where g.estado = 'ausente_provisional'
)

select
    m.mes,
    cast((select count(*) from eventos as e where e.mes = m.mes and e.tipo = 'alta_observada') as integer) as altas,
    cast((select count(*) from eventos as e where e.mes = m.mes and e.tipo = 'baja_inferida') as integer) as bajas,
    cast(
        (select count(*) from ausentes as a where a.primera_ausencia_valida <= m.fecha_observacion) as integer
    ) as ausentes
from {{ ref('meses') }} as m
