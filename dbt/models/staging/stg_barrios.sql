-- Catálogo de barrios de cada cartografía versionada (nombres oficiales, sin geometría).
with capas as (
    select
        regexp_extract(replace(filename, '\', '/'), '/([0-9a-f]+)/barrios\.geojson$', 1) as version_cartografia,
        unnest(cast(cast(content as json) -> 'features' as json[])) as f
    from read_text('{{ raiz_cartografia() }}/*/barrios.geojson')
)

select distinct
    version_cartografia,
    f -> 'properties' ->> 'barrio_id' as barrio_id,
    f -> 'properties' ->> 'barrio' as barrio,
    f -> 'properties' ->> 'distrito' as distrito
from capas
