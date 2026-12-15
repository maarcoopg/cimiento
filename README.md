# Collación

Tubería diaria de datos abiertos sobre las viviendas turísticas de Sevilla. Una collación es el nombre antiguo de cada barrio de la ciudad, agrupado en torno a su parroquia.

**Web:** <https://collacion.netlify.app> · **Datos:** [`collacion-publico`](https://github.com/maarcoopg/collacion-publico)

**El problema.** La Junta de Andalucía publica el registro de alojamientos turísticos como una foto del día: dice qué hay hoy, no qué había ayer ni qué ha desaparecido. Collación guarda cada día esa foto, comprueba que es fiable y reconstruye la historia: altas, cambios y bajas. Lo que publica son totales mensuales, de la ciudad y por barrio, nunca una vivienda concreta.

**La escala.** La fuente trae 179.273 registros (333 MB de JSON). El 14/12/2026 había 9.494 viviendas turísticas en Sevilla capital, y el 99,19 % quedó asignado a un barrio.

```mermaid
flowchart TD
    F[OpenRTA, JSON diario] --> V[Captura: ¿cumple el contrato<br/>y la cobertura?]
    subgraph privado [Repositorio privado de datos]
        V -- no --> Q[Cuarentena, con motivo]
        V -- sí --> B[Bronce: Parquet inmutable]
        Q -. liberación manual .-> B
        B --> P[Plata: versiones y bajas<br/>dbt + DuckDB]
        P --> O[Oro: barrio y mes<br/>con supresión]
        O --> A[Ataque: ¿se despeja<br/>algún valor oculto?]
    end
    A -- sí --> X[No se publica]
    A -- no --> J[JSON públicos]
    J --> W[Web estática]
    J --> G[Vigilancia independiente]
```

**Estado (15/12/2026).** En marcha desde diciembre de 2026, con una captura programada al día: el estado se publica a diario y los totales por barrio una vez al mes. La primera edición es provisional, porque diciembre no ha terminado.

## Decisiones de ingeniería

- **Captura inmutable con cuarentena.** Cada captura se archiva con su manifiesto y no se sobrescribe. Si faltan columnas o un recuento se desploma, se aparta con su motivo, para que un fichero a medias no parezca una oleada de bajas. ([D3](docs/decisiones.md#d3-semántica-de-la-captura-diaria-15122026))
- **Historia reconstruible, sin `dbt snapshot`.** Un snapshot acumula estado en la base: si se pierde, se pierde la historia. Aquí las versiones (SCD2) se calculan desde todas las capturas, así que borrar la base y rehacerla da las mismas filas. ([D6](docs/decisiones.md#d6-capa-plata-scd2-con-dbt-duckdb-15122026))
- **Baja inferida tras 3 ausencias.** La fuente no avisa de las bajas, y faltar un día puede ser un fallo suyo. Hacen falta tres observaciones válidas seguidas sin la vivienda; un día sin captura válida no cuenta. ([D6](docs/decisiones.md#d6-capa-plata-scd2-con-dbt-duckdb-15122026))
- **Supresión con un ataque automático.** No se publican celdas de menos de 5 viviendas, ni las que permitirían despejarlas restando. Antes de exportar, un programa intenta deducir lo oculto usando solo los ficheros publicables; si despeja un valor, la exportación se detiene. ([D9](docs/decisiones.md#d9-capa-oro-publicable-con-supresión-estadística-f6-15122026))
- **Publicación y vigilancia separadas.** Un fallo al modelar o publicar no pierde la captura del día. La vigilancia corre en otro repositorio y mira solo lo publicado, así que también avisa si la tubería no llega a arrancar. ([D10](docs/decisiones.md#d10-producción-publicación-cadencia-y-vigilancia-f7-15122026))

## Pruébalo

Hacen falta Git, Python 3.13 (el script admite desde 3.12, pero solo se prueba con 3.13) y, para la web, [Node](https://nodejs.org) 22.18 o posterior. Ni claves ni datos: todo es sintético.

```bash
git clone https://github.com/maarcoopg/collacion.git
cd collacion
python scripts/demo.py      # en macOS y Linux: python3 scripts/demo.py
```

La orden crea su propio entorno, simula cuatro meses de capturas, ejecuta `dbt build`, exporta el oro con sus controles y abre la web en <http://localhost:5189> con esos datos, rotulados como ejemplo. Se para con Ctrl+C.

- **Tiempo:** en un PC con Windows, 12 minutos partiendo de cero con una conexión lenta (baja unos 200 MB, casi todo dbt y sus dependencias) y 2 minutos y medio con los paquetes ya en caché. Repetirla, menos de un minuto.
- **Sin Node**, avisa y termina en los JSON. Con `--sin-web` ni lo busca.
- **Qué mirar:** febrero sale sin dato, porque su única captura falla a propósito, y casi todos los barrios salen suprimidos, porque el ejemplo tiene poco más de cien viviendas. La página de estado es simulada.
- **Qué queda:** `.demo/` (datos, base DuckDB y registros) y `web/node_modules/`. Se pueden borrar.

Para trabajar en el código o lanzar las pruebas: [`docs/desarrollo.md`](docs/desarrollo.md).

## Estructura

| Ruta | Qué hay |
|---|---|
| [`src/collacion/`](src/collacion) | Captura, contrato, cuarentena, barrios, exportación, publicación y vigilancia |
| [`dbt/`](dbt) | Modelos de plata y oro, con sus tests |
| [`contracts/`](contracts) | Contrato de la fuente y esquemas de lo que se publica |
| [`cartografia/`](cartografia) | Capa oficial de barrios, versionada por su hash |
| [`datos-plantilla/`](datos-plantilla) | Workflow diario del repositorio privado de datos |
| [`web/`](web) | Web estática que lee los JSON |
| [`tests/`](tests) | Pruebas con datos sintéticos, incluidas fuentes rotas a propósito |
| [`docs/`](docs) | [Decisiones](docs/decisiones.md), [diccionario de datos](docs/diccionario.md), [operación](docs/operacion.md) y [desarrollo](docs/desarrollo.md) |

**Pila:** Python, DuckDB, dbt, Parquet, shapely, GitHub Actions y Docker. Web: TypeScript y Vite.

## Privacidad

- Titulares, direcciones, referencias catastrales y contactos se descartan al ingerir: nunca se guardan.
- Los códigos de registro y las coordenadas viven solo en el repositorio privado; las coordenadas, 90 días.
- Solo se publican agregados por barrio y mes, y de la ciudad. Este repositorio no contiene datos del registro.

## Límites

- La historia empieza el 14/12/2026. Lo anterior no se puede recuperar de esta fuente.
- Las bajas son inferidas, no trámites: dicen que la vivienda ya no aparece en el registro.
- El registro recoge lo inscrito, no lo que se alquila de verdad.
- La supresión impide conocer el valor exacto dentro de una edición. No impide acotarlo ni comparar ediciones ([detalle](docs/decisiones.md#qué-se-garantiza-y-qué-no)).
- Un repositorio Git como almacén basta para este volumen y un solo lector, no para mucho más ([D2](docs/decisiones.md#d2-puerta-g1-almacenamiento-repositorio-git-privado-15122026)).

## Licencias

- **Registro de Turismo de Andalucía (OpenRTA)**, Junta de Andalucía, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.es).
- **Barrios de Sevilla**, IDE.SEVILLA, Gerencia de Urbanismo, Ayuntamiento de Sevilla, CC BY 4.0. La copia de `cartografia/` está transformada: coordenadas redondeadas al milímetro, orden normalizado y campos renombrados.
- **Código:** [MIT](LICENSE). No cubre los datos ni la cartografía de `cartografia/` y `web/src/mapa/`, que mantienen la CC BY 4.0 de sus fuentes.
