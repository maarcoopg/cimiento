-- SCD2: una fila por versión, vigente en [desde, hasta) sobre fechas de observación válida.
-- Se reconstruye entera desde el bronce (sin `dbt snapshot`): mismas observaciones, mismas claves.
with ultima as (
    select max(n) as n from {{ ref('observaciones') }}
),

calendario as (
    select max(fecha) as ultimo_dia from {{ ref('dias_captura') }}
),

versiones as (
    select
        codigo,
        generacion,
        num_version,
        min(n) as n_desde,
        max(n) as n_ultima,
        count(*) as presencias,
        arg_min(captura, n) as captura_desde
    from {{ ref('presencias') }}
    group by codigo, generacion, num_version
),

con_siguiente as (
    select
        v.*,
        u.n as n_final,
        lead(v.n_desde) over (partition by v.codigo, v.generacion order by v.num_version) as n_siguiente
    from versiones as v
    cross join ultima as u
),

cerradas as (
    select
        *,
        case
            when n_siguiente is not null then 'cambio'
            when n_final - n_ultima >= {{ var('n_ausencias') }} then 'baja_inferida'
            else 'abierta'
        end as estado_cierre
    from con_siguiente
),

con_fin as (
    select
        *,
        -- La baja se fecha en la primera ausencia válida, no cuando se confirma.
        case estado_cierre when 'cambio' then n_siguiente when 'baja_inferida' then n_ultima + 1 end as n_hasta
    from cerradas
)

select
    {{ clave_hash(['v.codigo', 'v.generacion', 'd.fecha']) }} as id_version,
    v.codigo,
    v.generacion,
    v.num_version,
    d.fecha as desde,
    h.fecha as hasta,
    v.estado_cierre,
    r.hash_atributos,
    r.plazas,
    r.unidades,
    r.rental_type_ind,
    r.tipo_id,
    r.tipo,
    r.grupo_id,
    r.grupo,
    r.modalidad_id,
    r.modalidad,
    r.categoria_id,
    r.categoria,
    r.municipio_id,
    r.municipio,
    r.codigo_postal,
    -- F5 los rellenará desde asignacion_barrio; hasta entonces son nulos y no entran en el hash.
    cast(null as varchar) as barrio_id,
    cast(null as varchar) as version_cartografia,
    -- Días naturales sin observación válida dentro del intervalo (si sigue abierta,
    -- hasta el último día de dias_captura inclusive, aunque acabe en días desconocidos).
    cast((case when v.n_hasta is null then c.ultimo_dia else f.fecha end - d.fecha) - (f.n - v.n_desde) as integer) as dias_desconocidos_dentro,
    cast(coalesce(v.n_hasta, v.n_ultima + 1) - v.n_desde - v.presencias as integer) as ausencias_transitorias_dentro
from con_fin as v
cross join calendario as c
inner join {{ ref('observaciones') }} as d on d.n = v.n_desde
left join {{ ref('observaciones') }} as h on h.n = v.n_hasta
inner join {{ ref('observaciones') }} as f on f.n = coalesce(v.n_hasta, v.n_final)
inner join {{ ref('stg_openrta') }} as r on r.captura = v.captura_desde and r.codigo = v.codigo
