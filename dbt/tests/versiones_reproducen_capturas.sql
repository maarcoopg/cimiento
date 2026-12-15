-- Cada presencia observada cae en exactamente una versión y con los mismos atributos: con las
-- versiones se puede reconstruir lo que decía la fuente en cualquier observación.
select count(v.id_version) as versiones
from {{ ref('observaciones') }} as o
inner join {{ ref('stg_openrta') }} as r on r.captura = o.captura
left join {{ ref('dim_alojamiento_version') }} as v
    on v.codigo = r.codigo
    and o.fecha >= v.desde
    and (o.fecha < v.hasta or v.hasta is null)
    and v.hash_atributos = r.hash_atributos
group by o.n, r.codigo
having count(v.id_version) <> 1
