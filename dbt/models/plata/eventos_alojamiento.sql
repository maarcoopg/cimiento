-- Eventos observados. La carga inicial no genera altas y las ausencias transitorias no son eventos.
-- `fecha` es cuándo ocurre según las observaciones; `fecha_deteccion`, cuándo se pudo saber.
with eventos as (
    select codigo, generacion, 'alta_observada' as tipo, primera_presencia as fecha, primera_presencia as fecha_deteccion
    from {{ ref('dim_alojamiento_generacion') }}
    where generacion = 1 and not es_carga_inicial
    union all
    select codigo, generacion, 'reaparicion', primera_presencia, primera_presencia
    from {{ ref('dim_alojamiento_generacion') }}
    where generacion > 1
    union all
    select codigo, generacion, 'identidad_ambigua', primera_presencia, primera_presencia
    from {{ ref('dim_alojamiento_generacion') }}
    where identidad_ambigua
    union all
    select codigo, generacion, 'baja_inferida', primera_ausencia_valida, baja_detectada
    from {{ ref('dim_alojamiento_generacion') }}
    where estado = 'baja_inferida'
    union all
    select codigo, generacion, 'cambio', desde, desde
    from {{ ref('dim_alojamiento_version') }}
    where num_version > 1
)

select
    {{ clave_hash(['codigo', 'generacion', 'tipo', 'fecha']) }} as id_evento,
    *
from eventos
