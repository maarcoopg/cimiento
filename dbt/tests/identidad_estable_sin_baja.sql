-- Test continuo de identidad (PLAN §2.1): cambia la inscripción o el id interno sin baja de por medio.
-- No abre generación; se avisa para revisarlo con la fuente.
{{ config(severity='warn') }}
select fecha
from {{ ref('presencias') }}
where cambia_registro_sin_baja
