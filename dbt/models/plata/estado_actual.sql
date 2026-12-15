{{ config(materialized='view') }}
-- Último estado conocido de cada código. Una baja inferida no tiene versión vigente (id_version nulo).
select
    g.codigo,
    g.generacion,
    g.estado,
    g.primera_presencia,
    g.ultima_presencia,
    g.primera_ausencia_valida,
    g.identidad_ambigua,
    v.id_version,
    (select max(fecha) from {{ ref('observaciones') }}) as ultima_observacion
from {{ ref('dim_alojamiento_generacion') }} as g
left join {{ ref('dim_alojamiento_version') }} as v
    on v.codigo = g.codigo and v.generacion = g.generacion and v.estado_cierre = 'abierta'
qualify row_number() over (partition by g.codigo order by g.generacion desc) = 1
