-- Comprobación independiente de las ventanas: en las N primeras observaciones desde `hasta`
-- (inclusive) el código no aparece en la captura, y esas N observaciones existen.
with bajas as (
    select codigo, generacion, hasta
    from {{ ref('dim_alojamiento_version') }}
    where estado_cierre = 'baja_inferida'
),

ventana as (
    select b.codigo, b.generacion, o.captura
    from bajas as b
    inner join {{ ref('observaciones') }} as o on o.fecha >= b.hasta
    qualify row_number() over (partition by b.codigo, b.generacion order by o.fecha) <= {{ var('n_ausencias') }}
)

select b.generacion
from bajas as b
left join ventana as v on v.codigo = b.codigo and v.generacion = b.generacion
left join {{ ref('stg_openrta') }} as r on r.captura = v.captura and r.codigo = v.codigo
group by b.codigo, b.generacion
having count(v.captura) <> {{ var('n_ausencias') }} or count(r.codigo) > 0
