# Decisiones de arquitectura

Registro breve de decisiones (estilo ADR). Cada entrada: contexto, decisión, consecuencias.

## D1. Fuente en JSON, no CSV (14/12/2026)

- **Contexto:** la descarga CSV oficial de OpenRTA cambia de 72 a 92 columnas a mitad de fichero sin repetir cabecera y contiene separadores sin escapar en textos libres.
- **Decisión:** usar `?format=json` (~333 MB, mismos registros, claves por registro) y leerlo con DuckDB.
- **Consecuencias:** descarga mayor (333 MB frente a 70 MB), irrelevante en un runner de GitHub Actions. El contrato `contracts/openrta.yml` fija el formato.

## D2 (puerta G1). Almacenamiento: repositorio Git privado, sin nube de pago (15/12/2026)

- **Contexto:** el plan preveía Azure Blob tras un spike, con la alternativa de un repositorio Git privado de datos. El volumen medido en F0 es mínimo: ~130 KB/día de bronce y ~160 KB/día de coordenadas.
- **Decisión:** opción B, coste 0 €, sin tarjeta ni cuenta en la nube.
  - Dos repositorios: `cimiento` (público: código, contratos, documentación, CI) y `cimiento-datos` (privado: datos).
  - La captura diaria es un workflow programado **dentro del repo privado de datos**: descarga el código público (rama `main`), ejecuta `python -m cimiento capturar` y hace commit a sí mismo con el `GITHUB_TOKEN` del propio workflow (`contents: write`). No hay secretos que gestionar.
  - Coordenadas (bronce-geo, retención de 90 días): en una rama huérfana `geo` que cada ejecución reconstruye como un único commit con las últimas 90 capturas y sube con `--force`. Así no quedan en el historial de la rama principal, que no se puede podar sin reescribirlo.
- **Por qué:** con menos de 1 MB/día un repo privado aguanta años por debajo de los límites prácticos de GitHub; el coste es cero y no depende de una cuenta de nube ni de credenciales de larga duración. El historial Git da, además, trazabilidad de cada captura.
- **Limitaciones declaradas:**
  - Al reescribir la rama `geo`, los commits anteriores quedan inalcanzables, pero GitHub los purga a su ritmo (no inmediatamente) y pueden seguir siendo accesibles por su hash durante un tiempo. La retención de 90 días es, por tanto, «como mínimo 90 días, eliminación efectiva cuando GitHub recoja la basura». Para un borrado inmediato habría que contactar con el soporte de GitHub o recrear el repositorio.
  - Un repositorio Git no es un almacén de objetos: sin consultas remotas ni control de acceso fino. Basta para este volumen y este número de lectores (uno).
  - Las Actions en repos privados consumen minutos de la cuota gratuita (2.000 min/mes en el plan gratuito); la captura usa unos pocos minutos al día.
- **Ampliación:** Azure Blob (ADLS Gen2) con OIDC desde Actions sigue siendo el destino natural si el volumen o los lectores crecen. El almacenamiento queda aislado en un módulo propio (`cimiento.almacen`, F2), de modo que el cambio no afecta a la lógica de validación.

## D3. Semántica de la captura diaria (15/12/2026)

- **Revisiones inmutables:** cada ejecución que produce datos crea `rev=NN` nueva en su `capture_date` (numeración común a bronce y cuarentena); nunca se sobrescribe. Una captura solo existe cuando tiene `manifest.json`, que se escribe lo último; si falla esa escritura, el directorio vuelve a `.staging/` y la siguiente ejecución aparta cualquier revisión sin manifiesto.
- **Sin cambios:** si el sha256 del JSON descargado coincide con el de la última captura válida (o con una cuarentena posterior), se registra `sin_cambios` en `ops/pipeline_runs.jsonl` y no se crea revisión. Para el modelado, un día `sin_cambios` es una observación válida idéntica a la anterior.
- **Cuarentena:** fallo de contrato (columnas o tipos de la lista blanca, conversiones fallidas, nulos no admitidos, `registration_code` duplicado tras `upper()`, `srid` inesperado) o de cobertura (celda municipio x `object_type_id` con mediana ≥ 30 que cae > 10 % o sube > 15 %, total fuera de ±5 %, celda desaparecida). Umbrales en `config/captura.yml`.
  - Desviación respecto al plan: una celda desaparecida solo cuenta si su mediana era ≥ 5; con celdas de 1-2 establecimientos, el cierre de uno pondría la captura en cuarentena cada pocos días.
  - Pendiente: la liberación de cuarentenas (manual o automática al confirmarse el nivel en dos capturas, PLAN §3.1.5). Hasta entonces, un cambio real y brusco dejaría las capturas siguientes en cuarentena hasta revisarlo a mano.
- **Privacidad:** si el Parquet del bronce contiene columnas fuera de la lista blanca o valores con forma de correo o teléfono, la ejecución falla sin guardar nada. El registro de ejecución se revisa antes de escribirse (sin correos, teléfonos, códigos de registro ni coordenadas); si algo se cuela, se sustituye por un registro mínimo redactado.
- **Coordenadas:** solo de capturas válidas, nunca en el árbol de la rama principal (se escriben en un temporal y van directas a la rama `geo`).
