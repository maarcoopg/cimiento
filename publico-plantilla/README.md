# Collación: datos publicados

Viviendas de uso turístico de Sevilla por barrio y mes, y estado diario de la tubería que las calcula. Los ficheros los escribe un proceso automático; este README se mantiene a mano.

Código, metodología y decisiones: <https://github.com/maarcoopg/collacion>

## Ficheros

| Fichero | Frecuencia | Contenido |
|---|---|---|
| `estado.json` | Diaria | Resultado de los últimos 30 días, último éxito, tests de calidad, versiones y edición publicada. No incluye recuentos de viviendas |
| `oro/ciudad.json` | Mensual | Total de la capital por mes: viviendas, plazas, altas observadas, bajas inferidas y serie por mes de inscripción |
| `oro/barrios.json` | Mensual | Viviendas y plazas por barrio y mes |
| `oro/meta.json` | Mensual | Versiones, atribuciones, notas de lectura y huella SHA-256 de los otros dos ficheros del oro |

`oro/` aparece con la primera edición. Los esquemas JSON están en [`contracts/`](https://github.com/maarcoopg/collacion/tree/main/contracts).

## Antes de usar los datos

- No hay datos de viviendas concretas. Una celda con menos de 5 viviendas sale «suprimido», y a veces otras con ella para que no se pueda despejar.
- Las altas son las observadas desde diciembre de 2026 y las bajas son inferidas: una vivienda que deja de aparecer en el registro. No equivalen a trámites administrativos.
- Una edición marcada como `provisional` corresponde a un mes sin terminar.
- Cada edición mensual sustituye a la anterior y puede revisar meses ya publicados.

## Fuentes y licencias

Los ficheros son obras derivadas de estas dos fuentes, ambas con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.es). Al reutilizarlos hay que citar las dos e indicar que los datos están transformados.

- **Registro de Turismo de Andalucía (OpenRTA)**, Junta de Andalucía. Datos filtrados, agregados y con supresión estadística.
- **Barrios de Sevilla**, IDE.SEVILLA, Gerencia de Urbanismo, Ayuntamiento de Sevilla. Se usan para asignar cada vivienda a su barrio.

Ni la Junta de Andalucía ni el Ayuntamiento de Sevilla participan en este proyecto ni lo avalan.
