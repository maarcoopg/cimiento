-- Todo barrio asignado existe en el catálogo de su cartografía. También falla si el catálogo no se
-- ha podido leer: sin él, los barrios sin viviendas desaparecerían de la salida y se delatarían.
select a.version_cartografia, count(distinct a.barrio_id) as barrios
from {{ ref('asignacion_barrio') }} as a
left join {{ ref('stg_barrios') }} as b
    on b.version_cartografia = a.version_cartografia and b.barrio_id = a.barrio_id
where a.barrio_id is not null and b.barrio_id is null
group by a.version_cartografia
