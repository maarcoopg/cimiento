-- Observaciones sin asignación de barrio: sus cambios de barrio se verán más tarde. Se avisa.
{{ config(severity='warn') }}
select o.fecha
from {{ ref('observaciones') }} as o
left join {{ ref('stg_asignaciones') }} as a on a.captura = o.captura
where a.captura is null
