-- Una fila por (código, generación): periodo observado entre una aparición y su baja inferida.
with ultima as (
    select max(n) as n from {{ ref('observaciones') }}
),

generaciones as (
    select
        codigo,
        generacion,
        min(n) as n_primera,
        max(n) as n_ultima,
        arg_max(captura, n) as captura_ultima,
        cast(sum(ausencias_transitorias) as integer) as ausencias_transitorias,
        bool_or(es_identidad_ambigua) as identidad_ambigua
    from {{ ref('presencias') }}
    group by codigo, generacion
),

con_estado as (
    select
        g.*,
        u.n - g.n_ultima as ausencias_posteriores
    from generaciones as g
    cross join ultima as u
)

select
    {{ clave_hash(['g.codigo', 'g.generacion']) }} as id_generacion,
    g.codigo,
    g.generacion,
    case
        when g.ausencias_posteriores = 0 then 'presente'
        when g.ausencias_posteriores <= {{ var('gracia') }} then 'ausente_provisional'
        else 'baja_inferida'
    end as estado,
    p.fecha as primera_presencia,
    l.fecha as ultima_presencia,
    a.fecha as primera_ausencia_valida,
    -- Observación en la que se cumplen las N ausencias: cuándo se supo, no cuándo ocurrió.
    d.fecha as baja_detectada,
    g.n_primera = 1 as es_carga_inicial,
    g.identidad_ambigua,
    g.ausencias_transitorias,
    r.fecha_inscripcion,
    r.provincia_id
from con_estado as g
inner join {{ ref('observaciones') }} as p on p.n = g.n_primera
inner join {{ ref('observaciones') }} as l on l.n = g.n_ultima
left join {{ ref('observaciones') }} as a on a.n = g.n_ultima + 1
left join {{ ref('observaciones') }} as d on d.n = g.n_ultima + {{ var('n_ausencias') }}
inner join {{ ref('stg_openrta') }} as r on r.captura = g.captura_ultima and r.codigo = g.codigo
