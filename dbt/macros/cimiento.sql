{#- Raíz del repo de datos (solo lectura), con barras normales también en Windows. -#}
{%- macro raiz_datos() -%}
{{ env_var('CIMIENTO_DATOS') | replace('\\', '/') | replace("'", "''") }}
{%- endmacro -%}

{#- Ruta relativa de una revisión («bronze/openrta/capture_date=.../rev=NN») desde el nombre de un fichero. -#}
{%- macro ruta_revision(columna) -%}
regexp_extract(replace({{ columna }}, '\', '/'), '(bronze/openrta/capture_date=\d{4}-\d{2}-\d{2}/rev=\d+)/[^/]+$', 1)
{%- endmacro -%}

{#- Misma normalización que `expresion_codigo` en src/cimiento/contrato.py (una prueba las compara). -#}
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
