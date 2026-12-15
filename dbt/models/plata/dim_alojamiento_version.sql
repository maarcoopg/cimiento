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
),

-- Barrio de cada versión: el último conocido en sus presencias, con la cartografía más reciente.
barrio_observado as (
    select
        p.codigo,
        p.generacion,
        p.num_version,
        a.barrio_id,
        a.version_cartografia
    from {{ ref('presencias') }} as p
    inner join {{ ref('asignacion_barrio') }} as a
        on a.captura = p.captura and a.codigo = p.codigo and a.estado = 'asignado'
    qualify row_number() over (
        partition by p.codigo, p.generacion, p.num_version order by p.n desc, a.orden_cartografia desc
    ) = 1
),

-- Una versión sin barrio conocido hereda el de la anterior: desconocido no es un cambio.
barrio_version as (
    select
        v.codigo,
        v.generacion,
        v.num_version,
        last_value(b.barrio_id ignore nulls) over previas as barrio_id,
        last_value(b.version_cartografia ignore nulls) over previas as version_cartografia
    from versiones as v
    left join barrio_observado as b
        on b.codigo = v.codigo and b.generacion = v.generacion and b.num_version = v.num_version
    window previas as (
        partition by v.codigo, v.generacion order by v.num_version
        rows between unbounded preceding and current row
    )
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
    -- Fuera del hash: el barrio abre versión por su cuenta (modelo presencias). Solo en la capital.
    case when r.municipio_id = {{ var('municipio_capital') }} then b.barrio_id end as barrio_id,
    case when r.municipio_id = {{ var('municipio_capital') }} then b.version_cartografia end as version_cartografia,
    -- Días naturales sin observación válida dentro del intervalo (si sigue abierta,
    -- hasta el último día de dias_captura inclusive, aunque acabe en días desconocidos).
    cast((case when v.n_hasta is null then c.ultimo_dia else f.fecha end - d.fecha) - (f.n - v.n_desde) as integer) as dias_desconocidos_dentro,
    cast(coalesce(v.n_hasta, v.n_ultima + 1) - v.n_desde - v.presencias as integer) as ausencias_transitorias_dentro
from con_fin as v
cross join calendario as c
inner join {{ ref('observaciones') }} as d on d.n = v.n_desde
left join {{ ref('observaciones') }} as h on h.n = v.n_hasta
inner join {{ ref('observaciones') }} as f on f.n = coalesce(v.n_hasta, v.n_final)
inner join barrio_version as b
    on b.codigo = v.codigo and b.generacion = v.generacion and b.num_version = v.num_version
inner join {{ ref('stg_openrta') }} as r on r.captura = v.captura_desde and r.codigo = v.codigo
