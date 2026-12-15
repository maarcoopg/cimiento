-- Viviendas de uso turístico de la capital presentes en la última observación de cada mes, con su
-- barrio: el último conocido hasta esa fecha con la cartografía del mes (docs/decisiones.md D8 y D9).
-- Privado: una fila por alojamiento.
with presentes as (
    select m.mes, m.n, m.version_cartografia, p.codigo, p.generacion, coalesce(r.plazas, 0) as plazas, r.fecha_inscripcion
    from {{ ref('meses') }} as m
    inner join {{ ref('presencias') }} as p on p.n = m.n
    inner join {{ ref('stg_openrta') }} as r on r.captura = p.captura and r.codigo = p.codigo
    where r.municipio_id = {{ var('municipio_capital') }} and r.tipo_id = {{ var('tipo_vut') }}
),

conocidos as (
    select p.mes, p.codigo, arg_max(a.barrio_id, q.n) as barrio_id
    from presentes as p
    inner join {{ ref('presencias') }} as q
        on q.codigo = p.codigo and q.generacion = p.generacion and q.n <= p.n
    inner join {{ ref('asignacion_barrio') }} as a
        on a.captura = q.captura and a.codigo = q.codigo
        and a.version_cartografia = p.version_cartografia and a.estado = 'asignado'
    group by p.mes, p.codigo
)

select p.mes, p.codigo, p.plazas, p.fecha_inscripcion, p.version_cartografia, c.barrio_id
from presentes as p
left join conocidos as c on c.mes = p.mes and c.codigo = p.codigo
