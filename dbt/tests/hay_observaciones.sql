-- Sin ninguna observación válida no se construye nada aguas abajo.
select 1 as sin_observaciones
where not exists (select 1 from {{ ref('observaciones') }})
