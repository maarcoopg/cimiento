-- Un «sin_cambios» cuya captura de referencia no es válida deja el día como desconocido: se avisa.
{{ config(severity='warn') }}
select e.fecha
from {{ ref('stg_ejecuciones') }} as e
left join {{ ref('stg_capturas') }} as c on c.captura = e.igual_a
where e.estado = 'sin_cambios' and c.captura is null
