-- [desde, hasta) no vacío, sin solapes por código y contiguo dentro de cada generación.
with ordenadas as (
    select
        desde,
        hasta,
        generacion,
        lead(desde) over por_codigo as siguiente_desde,
        lead(generacion) over por_codigo as siguiente_generacion
    from {{ ref('dim_alojamiento_version') }}
    window por_codigo as (partition by codigo order by generacion, num_version)
)

select *
from ordenadas
where hasta <= desde
    or (siguiente_desde is not null and (hasta is null or hasta > siguiente_desde))
    or (siguiente_generacion = generacion and hasta is distinct from siguiente_desde)
