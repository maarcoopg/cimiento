-- Todo lo que mueve el stock de VUT de la capital entre dos meses con dato, SIN suprimir. Privado.
-- Solo altas, bajas y ausentes se publican. El test movimientos_cuadran comprueba la identidad:
--   stock = anterior + altas + reapariciones + entradas - bajas - salidas - (ausentes + transitorios)
--           + (ausentes + transitorios) del mes anterior
with versiones as (
    select
        *,
        coalesce(municipio_id = {{ var('municipio_capital') }} and tipo_id = {{ var('tipo_vut') }}, false) as es_vut,
        num_version = max(num_version) over (partition by codigo, generacion) as es_ultima
    from {{ ref('dim_alojamiento_version') }}
),

-- Un cambio de tipo o de municipio puede meter o sacar un alojamiento del recuento.
cambios as (
    select
        cast(date_trunc('month', desde) as date) as mes,
        es_vut,
        lag(es_vut) over (partition by codigo, generacion order by num_version) as era_vut
    from versiones
),

eventos as (
    select cast(date_trunc('month', e.fecha) as date) as mes, e.tipo
    from {{ ref('eventos_alojamiento') }} as e
    inner join versiones as v on v.codigo = e.codigo and v.generacion = e.generacion and v.es_vut
    where (e.tipo in ('alta_observada', 'reaparicion') and v.num_version = 1) or (e.tipo = 'baja_inferida' and v.es_ultima)
    union all
    select mes, case when es_vut then 'entrada' else 'salida' end
    from cambios
    where es_vut <> era_vut
),

-- Ausentes en la última observación del mes que siguen siendo viviendas vigentes: sin resolver, o de
-- las que ya se sabe que volvieron (ausencia transitoria).
faltan as (
    select m.mes, g.estado = 'ausente_provisional' and g.primera_ausencia_valida <= m.fecha_observacion as sin_resolver
    from {{ ref('meses') }} as m
    inner join versiones as v
        on v.es_vut and v.desde <= m.fecha_observacion and (v.hasta is null or v.hasta > m.fecha_observacion)
    inner join {{ ref('dim_alojamiento_generacion') }} as g on g.codigo = v.codigo and g.generacion = v.generacion
    left join {{ ref('presencias') }} as p on p.codigo = v.codigo and p.n = m.n
    where p.codigo is null
)

select
    m.mes,
    {%- for tipo, columna in [('alta_observada', 'altas'), ('baja_inferida', 'bajas'), ('reaparicion', 'reapariciones'),
                              ('entrada', 'entradas'), ('salida', 'salidas')] %}
    cast((select count(*) from eventos as e where e.mes = m.mes and e.tipo = '{{ tipo }}') as integer) as {{ columna }},
    {%- endfor %}
    cast((select count(*) from faltan as f where f.mes = m.mes and f.sin_resolver) as integer) as ausentes,
    cast((select count(*) from faltan as f where f.mes = m.mes and not f.sin_resolver) as integer) as transitorios
from {{ ref('meses') }} as m
