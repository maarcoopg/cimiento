-- Una fila por alojamiento y observación en la que aparece, con su generación y versión.
-- Huecos e islas sobre el número de observación: los días desconocidos no cuentan ni rompen la racha.
with presentes as (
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
)

select
    codigo,
    n,
    fecha,
    captura,
    hash_atributos,
    generacion,
    cast(
        sum(cast(abre_generacion or cambian_atributos as integer)) over (partition by codigo, generacion order by n)
        as integer
    ) as num_version,
    case when abre_generacion then 0 else ausencias_previas end as ausencias_transitorias,
    -- Reaparece tras una baja inferida con otra fecha de inscripción, provincia o municipio (PLAN §2.1).
    abre_generacion and generacion > 1 and cambia_identidad as es_identidad_ambigua,
    -- Cambia el registro sin baja de por medio: no abre generación, pero se vigila (test continuo).
    not abre_generacion and cambia_registro as cambia_registro_sin_baja
from con_generacion
