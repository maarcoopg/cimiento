-- Ningún evento, versión ni ausencia se fecha en un día sin observación válida.
with fechas as (
    select fecha from {{ ref('eventos_alojamiento') }}
    union all
    select fecha_deteccion from {{ ref('eventos_alojamiento') }}
    union all
    select desde from {{ ref('dim_alojamiento_version') }}
    union all
    select hasta from {{ ref('dim_alojamiento_version') }} where hasta is not null
    union all
    select primera_ausencia_valida
    from {{ ref('dim_alojamiento_generacion') }}
    where primera_ausencia_valida is not null
)

select f.fecha
from fechas as f
left join {{ ref('dias_captura') }} as d on d.fecha = f.fecha
where not coalesce(d.es_observado, false)
