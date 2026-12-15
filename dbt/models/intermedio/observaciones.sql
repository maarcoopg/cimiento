-- Observación efectiva: como mucho una por fecha (PLAN §2.1, docs/decisiones.md D5).
-- Cuenta la primera aceptada del día, sea una revisión nueva o un «sin_cambios» que repite una
-- captura válida. Otra revisión solo la sustituye con un registro «supersede» explícito.
-- `n` numera las observaciones: los días desconocidos no tienen número.
with sustituciones as (
    select fecha, rev
    from {{ ref('stg_ejecuciones') }}
    where tipo = 'supersede' and estado = 'ok'
    qualify row_number() over (partition by fecha order by inicio_utc desc, rev desc) = 1
),

candidatas as (
    select c.fecha, c.captura, c.rev, c.aceptada_utc, 'captura' as origen, s.rev is not null as es_sustitucion
    from {{ ref('stg_capturas') }} as c
    left join sustituciones as s on s.fecha = c.fecha and s.rev = c.rev
    union all
    select e.fecha, c.captura, null as rev, e.inicio_utc as aceptada_utc, 'sin_cambios' as origen, false
    from {{ ref('stg_ejecuciones') }} as e
    inner join {{ ref('stg_capturas') }} as c on c.captura = e.igual_a
    where e.estado = 'sin_cambios'
),

efectivas as (
    select *
    from candidatas
    qualify row_number() over (
        partition by fecha order by es_sustitucion desc, aceptada_utc, origen, rev, captura
    ) = 1
)

select
    cast(row_number() over (order by e.fecha) as integer) as n,
    e.fecha,
    e.captura,
    e.origen,
    e.es_sustitucion,
    e.aceptada_utc,
    c.fecha_fuente,
    c.fuente_sha256
from efectivas as e
inner join {{ ref('stg_capturas') }} as c on c.captura = e.captura
