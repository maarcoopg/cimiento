{#- Raíz del repo de datos (solo lectura), con barras normales también en Windows. -#}
{%- macro raiz_datos() -%}
{{ env_var('COLLACION_DATOS') | replace('\\', '/') | replace("'", "''") }}
{%- endmacro -%}

{#- Ruta relativa de una revisión («bronze/openrta/capture_date=.../rev=NN») desde el nombre de un fichero. -#}
{%- macro ruta_revision(columna) -%}
regexp_extract(replace({{ columna }}, '\', '/'), '(bronze/openrta/capture_date=\d{4}-\d{2}-\d{2}/rev=\d+)/[^/]+$', 1)
{%- endmacro -%}

{#- Misma normalización que `expresion_codigo` en src/collacion/contrato.py (una prueba las compara). -#}
{%- macro codigo_normalizado(columna) -%}
nullif(upper(regexp_replace(cast("{{ columna }}" as varchar), '[\p{Z}\p{Cc}\p{Cf}]+', '', 'g')), '')
{%- endmacro -%}

{#- Clave sustituta determinista. La lista JSON evita ambigüedades entre nulos, vacíos y separadores. -#}
{%- macro clave_hash(columnas) -%}
sha256(cast(to_json([{% for c in columnas %}cast({{ c }} as varchar){{ ', ' if not loop.last }}{% endfor %}]) as varchar))
{%- endmacro -%}

{#-
  Atributos cuyo cambio abre una versión nueva (PLAN §2.3). Se comparan identificadores, no
  etiquetas: que la fuente reescriba un texto no es un cambio del alojamiento.
  El barrio no está aquí: abre versión solo si cambia bajo la misma cartografía (modelo presencias).
-#}
{%- macro atributos_versionados() -%}
{{ return(['plazas', 'unidades', 'rental_type_ind', 'tipo_id', 'grupo_id', 'modalidad_id', 'categoria_id',
           'municipio_id', 'codigo_postal']) }}
{%- endmacro -%}

{%- macro validar_parametros() -%}
  {%- set n, g = var('n_ausencias'), var('gracia') -%}
  {%- if n is not integer or g is not integer or g < 0 or n != g + 1 -%}
    {{ exceptions.raise_compiler_error("n_ausencias y gracia deben ser enteros con n_ausencias = gracia + 1") }}
  {%- endif -%}
  select 1
{%- endmacro -%}

{#- Cartografías versionadas (públicas, en este repo). La ruta por defecto es relativa a la raíz del
    repo, desde donde se ejecuta dbt; si no existe, falla el test barrios_en_catalogo. -#}
{%- macro raiz_cartografia() -%}
{{ env_var('COLLACION_CARTOGRAFIA', 'cartografia/barrios') | replace('\\', '/') | replace("'", "''") }}
{%- endmacro -%}

{#-
  Supresión estadística por umbral (docs/decisiones.md D9). Para cada grupo de celdas que suman un
  total publicado devuelve `umbral`: se suprimen las celdas con viviendas <= umbral.
    - nulo: todas tienen al menos `min_celda` viviendas y no se suprime nada;
    - en otro caso, el menor valor >= min_celda (la celda complementaria) tal que, entre las suprimidas,
      a) hay al menos 3 celdas, b) sus plazas no son todas iguales, y c) cualquiera podría valer 0
      aunque el atacante sepa que todas son menores que la menor publicada;
    - 2147483647 sin ningún umbral válido: se suprime todo y `total_suprimible` es cierto.
  Es un umbral y no una elección de celdas a propósito: depende solo de los valores, no de a qué
  barrio pertenecen, así que conocer la regla no dice cuál es la celda pequeña.
-#}
{%- macro umbral_supresion(relacion, grupo, plazas=none) -%}
with celdas as (
    select {{ grupo }} as grupo, viviendas, {{ plazas or 'null' }} as plazas from {{ relacion }}
),

candidatos as (
    select distinct grupo, viviendas as umbral from celdas where viviendas >= {{ var('min_celda') }}
),

evaluados as (
    select
        k.grupo,
        k.umbral,
        count(*) filter (where c.viviendas <= k.umbral) as celdas,
        sum(c.viviendas) filter (where c.viviendas <= k.umbral) as suma,
        min(c.viviendas) filter (where c.viviendas > k.umbral) as menor_publicada,
        count(distinct c.plazas) filter (where c.viviendas <= k.umbral) as plazas_distintas
    from candidatos as k
    inner join celdas as c on c.grupo = k.grupo
    group by k.grupo, k.umbral
),

validos as (
    select grupo, min(umbral) as umbral
    from evaluados
    where
        celdas >= 3
        {%- if plazas %}
        and plazas_distintas >= 2
        {%- endif %}
        and (menor_publicada is null or suma <= (celdas - 1) * (menor_publicada - 1))
    group by grupo
)

select
    g.grupo,
    case when g.pequenas > 0 then cast(coalesce(v.umbral, 2147483647) as integer) end as umbral,
    g.total < {{ var('min_celda') }} or (g.pequenas > 0 and v.umbral is null) as total_suprimible
from (
    select grupo, count(*) filter (where viviendas < {{ var('min_celda') }}) as pequenas, sum(viviendas) as total
    from celdas
    group by grupo
) as g
left join validos as v on v.grupo = g.grupo
{%- endmacro -%}

{#-
  Movimientos de la ciudad (D9). Entre dos meses, altas - bajas - ausentes = variación del stock, que
  se publica; por eso nunca se suprime uno solo. Bajas y ausentes nulos: no pueden existir todavía.
    - todo: altas < mínimo o salidas (bajas + ausentes) < mínimo. Solo se conoce una diferencia.
    - salidas: si no, bajas y ausentes juntos si alguno es < mínimo. Solo se conoce su suma, >= mínimo.
-#}
{%- macro oculta_movimientos(altas, bajas, ausentes) -%}
({{ altas }} < {{ var('min_celda') }} or coalesce({{ bajas }}, 0) + coalesce({{ ausentes }}, 0) < {{ var('min_celda') }})
{%- endmacro -%}

{%- macro oculta_salidas(bajas, ausentes) -%}
(least({{ bajas }}, {{ ausentes }}) < {{ var('min_celda') }})
{%- endmacro -%}
