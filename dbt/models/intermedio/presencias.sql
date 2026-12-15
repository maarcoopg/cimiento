-- Una fila por alojamiento y observación en la que aparece, con su generación y versión.
-- Huecos e islas sobre el número de observación: los días desconocidos no cuentan ni rompen la racha.
with recursive presentes as (
    select
        r.codigo, o.n, o.fecha, o.captura, r.hash_atributos,
        r.id_fuente, r.fecha_inscripcion, r.provincia_id, r.municipio_id
    from {{ ref('observaciones') }} as o
    inner join {{ ref('stg_openrta') }} as r on r.captura = o.captura
),

con_anterior as (
    select
        *,
        n - lag(n) over anterior - 1 as ausencias_previas,
        hash_atributos is distinct from lag(hash_atributos) over anterior as cambian_atributos,
        fecha_inscripcion is distinct from lag(fecha_inscripcion) over anterior
        or id_fuente is distinct from lag(id_fuente) over anterior as cambia_registro,
        fecha_inscripcion is distinct from lag(fecha_inscripcion) over anterior
        or provincia_id is distinct from lag(provincia_id) over anterior
        or municipio_id is distinct from lag(municipio_id) over anterior as cambia_identidad
    from presentes
    window anterior as (partition by codigo order by n)
),

marcadas as (
    select
        *,
        ausencias_previas is null or ausencias_previas >= {{ var('n_ausencias') }} as abre_generacion
    from con_anterior
),

con_generacion as (
    select
        *,
        cast(sum(cast(abre_generacion as integer)) over (partition by codigo order by n) as integer) as generacion
    from marcadas
),

-- Cambio de barrio (docs/decisiones.md D8). De cada cartografía se recuerda el último barrio conocido
-- del alojamiento; nunca se comparan barrios de cartografías distintas. Dos capturas las compara solo
-- la cartografía más antigua que comparten, conozca o no el barrio: añadir otra no reescribe nada.
asignadas as (
    select g.codigo, g.generacion, g.n, g.captura, a.orden_cartografia as orden, a.barrio_id
    from con_generacion as g
    inner join {{ ref('asignacion_barrio') }} as a on a.captura = g.captura and a.codigo = g.codigo
    where a.estado = 'asignado'
),

-- Solo interesa quien aparece en más de un barrio de una misma cartografía: son muy pocos.
conocidas as (
    select *
    from asignadas
    where (codigo, generacion) in (
        select (codigo, generacion) from asignadas
        group by codigo, generacion, orden
        having count(distinct barrio_id) > 1
    )
),

capturas_comparables as (
    select a.captura as captura_previa, b.captura, min(a.orden_cartografia) as orden
    from {{ ref('stg_asignaciones') }} as a
    inner join {{ ref('stg_asignaciones') }} as b on b.version_cartografia = a.version_cartografia
    group by a.captura, b.captura
),

comparaciones as (
    select
        c.codigo,
        c.generacion,
        c.n,
        c.orden,
        max(p.n) as n_previo,
        arg_max(p.barrio_id, p.n) <> c.barrio_id as difiere
    from conocidas as c
    inner join conocidas as p
        on p.codigo = c.codigo and p.generacion = c.generacion and p.orden = c.orden and p.n < c.n
    inner join capturas_comparables as k
        on k.captura_previa = p.captura and k.captura = c.captura and k.orden = c.orden
    group by c.codigo, c.generacion, c.n, c.orden, c.barrio_id
),

-- Presencias en las que alguna cartografía ve un cambio, en orden.
posibles as (
    select
        codigo,
        generacion,
        n,
        row_number() over (partition by codigo, generacion order by n) as paso
    from comparaciones
    group by codigo, generacion, n
    having bool_or(difiere)
),

-- Decide la cartografía más antigua cuyo recuerdo sea posterior al último cambio ya contado: un
-- recuerdo anterior volvería a contar la misma mudanza.
decisiones as (
    select codigo, generacion, cast(0 as bigint) as paso, 0 as n, 0 as n_ultimo_cambio, false as cambia
    from posibles
    where paso = 1
    union all
    select
        s.codigo,
        s.generacion,
        s.paso,
        s.n,
        case when coalesce(arg_min(c.difiere, c.orden), false) then s.n else d.n_ultimo_cambio end,
        coalesce(arg_min(c.difiere, c.orden), false)
    from decisiones as d
    inner join posibles as s on s.codigo = d.codigo and s.generacion = d.generacion and s.paso = d.paso + 1
    left join comparaciones as c
        on c.codigo = s.codigo and c.generacion = s.generacion and c.n = s.n and c.n_previo >= d.n_ultimo_cambio
    group by s.codigo, s.generacion, s.paso, s.n, d.n_ultimo_cambio
),

con_cambios as (
    select g.*, coalesce(d.cambia, false) as cambia_barrio
    from con_generacion as g
    left join decisiones as d on d.codigo = g.codigo and d.n = g.n
)

select
    codigo,
    n,
    fecha,
    captura,
    hash_atributos,
    generacion,
    cast(
        sum(cast(abre_generacion or cambian_atributos or cambia_barrio as integer))
            over (partition by codigo, generacion order by n)
        as integer
    ) as num_version,
    case when abre_generacion then 0 else ausencias_previas end as ausencias_transitorias,
    -- Reaparece tras una baja inferida con otra fecha de inscripción, provincia o municipio (PLAN §2.1).
    abre_generacion and generacion > 1 and cambia_identidad as es_identidad_ambigua,
    -- Cambia el registro sin baja de por medio: no abre generación, pero se vigila (test continuo).
    not abre_generacion and cambia_registro as cambia_registro_sin_baja,
    cambia_barrio
from con_cambios
