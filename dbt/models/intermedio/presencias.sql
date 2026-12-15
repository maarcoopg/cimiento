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
),

-- Cambio de barrio respecto a la última vez que se le conocía uno. Solo se comparan asignaciones
-- hechas con la MISMA cartografía; si hay varias en común decide la más antigua, para que añadir una
-- cartografía no reescriba lo ya decidido. Sin barrio conocido (sin asignación, sin coordenada o
-- fuera de los polígonos) no hay cambio: se espera al siguiente dato.
asignadas as (
    select * from {{ ref('asignacion_barrio') }} where estado = 'asignado'
),

con_barrio as (
    select
        codigo,
        n,
        captura,
        lag(captura) over (partition by codigo, generacion order by n) as captura_previa
    from con_generacion
    where (captura, codigo) in (select (captura, codigo) from asignadas)
),

cambios_barrio as (
    select c.codigo, c.n
    from con_barrio as c
    inner join asignadas as a on a.captura = c.captura and a.codigo = c.codigo
    inner join asignadas as b
        on b.captura = c.captura_previa
        and b.codigo = c.codigo
        and b.version_cartografia = a.version_cartografia
    where c.captura_previa <> c.captura
    qualify
        row_number() over (partition by c.codigo, c.n order by a.orden_cartografia) = 1
        and a.barrio_id <> b.barrio_id
),

con_cambios as (
    select g.*, c.n is not null as cambia_barrio
    from con_generacion as g
    left join cambios_barrio as c on c.codigo = g.codigo and c.n = g.n
)

select
    codigo,
    n,
    fecha,
    captura,
    hash_atributos,
    generacion,
    cast(
        sum(cast(abre_generacion or cambian_atributos or cambia_barrio as integer))
            over (partition by codigo, generacion order by n)
        as integer
    ) as num_version,
    case when abre_generacion then 0 else ausencias_previas end as ausencias_transitorias,
    -- Reaparece tras una baja inferida con otra fecha de inscripción, provincia o municipio (PLAN §2.1).
    abre_generacion and generacion > 1 and cambia_identidad as es_identidad_ambigua,
    -- Cambia el registro sin baja de por medio: no abre generación, pero se vigila (test continuo).
    not abre_generacion and cambia_registro as cambia_registro_sin_baja,
    cambia_barrio
from con_cambios
