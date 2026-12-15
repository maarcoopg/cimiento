-- Dentro de una versión, y con una misma cartografía, un alojamiento no está en dos barrios. Solo
-- versiones con una única cartografía: al recalcular capturas antiguas con otra, la nueva puede
-- separar ubicaciones que la anterior daba por iguales, y eso no reescribe la historia.
select v.num_version
from {{ ref('presencias') }} as v
inner join {{ ref('asignacion_barrio') }} as a
    on a.captura = v.captura and a.codigo = v.codigo and a.estado = 'asignado'
group by v.codigo, v.generacion, v.num_version
having count(distinct a.version_cartografia) = 1 and count(distinct a.barrio_id) > 1
