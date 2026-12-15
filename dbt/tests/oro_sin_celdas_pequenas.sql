-- Nada publicado por debajo del mínimo, y ningún valor acompaña a un estado distinto de «publicado».
with valores as (
    select estado, viviendas as valor, true as exige_minimo from {{ ref('mart_barrio_mes') }}
    union all
    select estado, plazas, false from {{ ref('mart_barrio_mes') }}
    union all
    select estado_stock, viviendas, true from {{ ref('mart_ciudad_mes') }}
    union all
    select estado_stock, plazas, false from {{ ref('mart_ciudad_mes') }}
    union all
    select estado_con_barrio, pct_con_barrio, false from {{ ref('mart_ciudad_mes') }}
    union all
    select estado_altas, altas_observadas, true from {{ ref('mart_ciudad_mes') }}
    union all
    select estado_bajas, bajas_inferidas, true from {{ ref('mart_ciudad_mes') }}
    union all
    select estado_ausentes, ausentes_provisionales, true from {{ ref('mart_ciudad_mes') }}
    union all
    select estado, inscripciones, true from {{ ref('mart_inscripcion_mes') }}
)

select estado, count(*) as celdas
from valores
where (estado = 'publicado') <> (valor is not null) or (exige_minimo and valor < {{ var('min_celda') }})
group by estado
