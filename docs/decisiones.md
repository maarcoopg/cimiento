# Decisiones de arquitectura

Registro breve de decisiones (estilo ADR), en orden. Cada entrada conserva lo que se decidió en su fecha; si otra posterior la cambia, se indica. «El plan» (o `PLAN §…`) es un documento interno que no está en este repositorio, y F0-F9 son sus fases.

| | Decisión | Matizada en |
|---|---|---|
| [D1](#d1-fuente-en-json-no-csv-14122026) | Se lee el JSON de la fuente: el CSV oficial cambia de columnas a mitad de fichero |  |
| [D2](#d2-puerta-g1-almacenamiento-repositorio-git-privado-sin-nube-de-pago-15122026) | Los datos viven en un repositorio Git privado, sin nube de pago | [D4](#d4-revisión-de-codex-sobre-f2-15122026), [D10](#d10-producción-publicación-cadencia-y-vigilancia-f7-15122026) |
| [D3](#d3-semántica-de-la-captura-diaria-15122026) | Capturas inmutables, días sin cambios, cuarentena y lista blanca de columnas | [D4](#d4-revisión-de-codex-sobre-f2-15122026), [D5](#d5-observación-efectiva-la-primera-aceptada-del-día-15122026), [D7](#d7-arreglos-de-las-pruebas-adversariales-de-f3-15122026) |
| [D4](#d4-revisión-de-codex-sobre-f2-15122026) | Código fijado por commit, dependencias con hash y registros sin datos; por qué no se seudonimiza el código de registro | [D10](#d10-producción-publicación-cadencia-y-vigilancia-f7-15122026) |
| [D5](#d5-observación-efectiva-la-primera-aceptada-del-día-15122026) | Cuenta la primera captura aceptada de cada día; corregirla deja rastro |  |
| [D6](#d6-capa-plata-scd2-con-dbt-duckdb-15122026) | Historia de versiones reconstruible, sin `dbt snapshot`, y baja inferida tras 3 ausencias | [D8](#d8-barrio-de-cada-alojamiento-sin-guardar-su-ubicación-f5-15122026) |
| [D7](#d7-arreglos-de-las-pruebas-adversariales-de-f3-15122026) | Redirecciones acotadas, coordenadas no usables y un solo criterio para normalizar códigos |  |
| [D8](#d8-barrio-de-cada-alojamiento-sin-guardar-su-ubicación-f5-15122026) | Se guarda el barrio de cada alojamiento, nunca su ubicación |  |
| [D9](#d9-capa-oro-publicable-con-supresión-estadística-f6-15122026) | Agregados con supresión, y un ataque automático que impide exportar si despeja algo | [D10](#d10-producción-publicación-cadencia-y-vigilancia-f7-15122026) |
| [D10](#d10-producción-publicación-cadencia-y-vigilancia-f7-15122026) | Captura y modelado separados, una edición al mes y vigilancia fuera de la tubería |  |

## D1. Fuente en JSON, no CSV (14/12/2026)

- **Contexto:** la descarga CSV oficial de OpenRTA cambia de 72 a 92 columnas a mitad de fichero sin repetir cabecera y contiene separadores sin escapar en textos libres.
- **Decisión:** usar `?format=json` (~333 MB, mismos registros, claves por registro) y leerlo con DuckDB.
- **Consecuencias:** descarga mayor (333 MB frente a 70 MB), irrelevante en un runner de GitHub Actions. El contrato `contracts/openrta.yml` fija el formato.

## D2 (puerta G1). Almacenamiento: repositorio Git privado, sin nube de pago (15/12/2026)

- **Contexto:** el plan preveía Azure Blob tras un spike, con la alternativa de un repositorio Git privado de datos. El volumen medido en F0 es mínimo: ~130 KB/día de bronce y ~160 KB/día de coordenadas.
- **Decisión:** opción B, coste 0 €, sin tarjeta ni cuenta en la nube.
  - Dos repositorios: `collacion` (público: código, contratos, documentación, CI) y `collacion-datos` (privado: datos). D10 añade un tercero, `collacion-publico`, solo con lo publicable.
  - La captura diaria es un workflow programado **dentro del repo privado de datos**: descarga el código público (el commit revisado que fija `codigo.ref`, D4), ejecuta `python -m collacion capturar` y hace commit a sí mismo con el `GITHUB_TOKEN` del propio workflow (`contents: write`). La captura no necesita secretos; publicar necesita uno, una clave de despliegue (D10).
  - Coordenadas (bronce-geo, retención de 90 días): en una rama huérfana `geo` que cada ejecución reconstruye como un único commit con las capturas de los últimos 90 días y sube con `--force-with-lease` (D4). Así no quedan en el historial de la rama principal, que no se puede podar sin reescribirlo.
- **Por qué:** con menos de 1 MB/día un repo privado aguanta años por debajo de los límites prácticos de GitHub; el coste es cero y no depende de una cuenta de nube ni de credenciales de larga duración. El historial Git da, además, trazabilidad de cada captura.
- **Limitaciones declaradas:**
  - Al reescribir la rama `geo`, los commits anteriores quedan inalcanzables, pero GitHub los purga a su ritmo (no inmediatamente) y pueden seguir siendo accesibles por su hash durante un tiempo. La retención de 90 días es, por tanto, «como mínimo 90 días, eliminación efectiva cuando GitHub recoja la basura». Para un borrado inmediato habría que contactar con el soporte de GitHub o recrear el repositorio.
  - Un repositorio Git no es un almacén de objetos: sin consultas remotas ni control de acceso fino. Basta para este volumen y este número de lectores (uno).
  - Las Actions en repos privados consumen minutos de la cuota gratuita (2.000 min/mes en el plan gratuito); la tubería entera gasta unos 330-420 al mes ([`operacion.md`](operacion.md#consumo-de-actions)).
- **Ampliación:** Azure Blob (ADLS Gen2) con OIDC desde Actions sigue siendo el destino natural si el volumen o los lectores crecen. El almacenamiento queda aislado en un módulo propio (`collacion.almacen`, F2), de modo que el cambio no afecta a la lógica de validación.

## D3. Semántica de la captura diaria (15/12/2026)

- **Revisiones inmutables:** cada ejecución que produce datos crea `rev=NN` nueva en su `capture_date` (numeración común a bronce y cuarentena); nunca se sobrescribe. Una captura solo existe cuando tiene `manifest.json`, que se escribe lo último; si falla esa escritura, el directorio vuelve a `.staging/` y la siguiente ejecución aparta cualquier revisión sin manifiesto.
- **Sin cambios:** si el sha256 del JSON descargado y la versión de las reglas (`version_proceso`, D9) coinciden con los de la última captura válida, se registra `sin_cambios` en `ops/pipeline_runs.jsonl` y no se crea revisión. Si coinciden con una cuarentena posterior, el día sigue en cuarentena (D4). Para el modelado, un día `sin_cambios` es una observación válida idéntica a la anterior.
- **Cuarentena:** fallo de contrato (columnas o tipos de la lista blanca, conversiones fallidas, nulos no admitidos, `registration_code` duplicado tras `upper()`, `srid` inesperado) o de cobertura (celda municipio x `object_type_id` con mediana ≥ 30 que cae > 10 % o sube > 15 %, total fuera de ±5 %, celda desaparecida). Umbrales en `config/captura.yml`.
  - Desviación respecto al plan: una celda desaparecida solo cuenta si su mediana era ≥ 5; con celdas de 1-2 establecimientos, el cierre de uno pondría la captura en cuarentena cada pocos días.
  - La liberación es manual y deja rastro: `liberar-cuarentena` (D4). La automática del plan, al confirmarse el nivel en dos capturas, no se ha hecho: tras un cambio real y brusco, las capturas siguientes quedan en cuarentena hasta que alguien lo revisa.
- **Privacidad:** si el Parquet del bronce contiene columnas fuera de la lista blanca o valores con forma de correo o teléfono, la ejecución falla sin guardar nada. El registro de ejecución se revisa antes de escribirse (sin correos, teléfonos, códigos de registro ni coordenadas); si algo se cuela, se sustituye por un registro mínimo redactado.
- **Coordenadas:** nunca en el árbol de la rama principal (se escriben en un temporal y van directas a la rama `geo`). Se guardan también las de capturas en cuarentena, para poder liberarlas sin perderlas. Caducan por fecha (90 días) en cada ejecución.

## D4. Revisión de Codex sobre F2 (15/12/2026)

Aplicado en la rama `f2-arreglos-codex`:

- El workflow ejecuta un commit fijado en `codigo.ref` del repo de datos, nunca `main` mutable; dependencias desde un fichero de bloqueo con hashes (`requirements/*.lock`, `--require-hashes`) y el paquete con `--no-deps`.
- Registro único y saneado (el mismo en disco y en consola), con códigos de error propios; nunca se copia `str(e)` de una excepción ajena. Metadatos de la fuente validados (ETag, host de la URL, fechas) y prueba de PII sobre el manifiesto completo antes de promover.
- Push atómico de `main` y `geo` con `--force-with-lease` sobre el SHA remoto observado (desde D10, con reintentos y rama de rescate); reparación de `geo` si le falta la última captura válida y la fuente es la misma.
- Una fuente que repite una cuarentena sigue en cuarentena; liberación explícita con `liberar-cuarentena`, que deja rastro.
- Mediana de cobertura sobre una observación efectiva por fecha (últimas 7 fechas); la deduplicación incluye la versión de procesamiento.
- Coordenadas con conversión, finitud y rango validados; más del 15 % de nulas manda a cuarentena (ampliado en D7 a todas las no usables).

**No aplicado: seudonimizar `registration_code`.** Decisión razonada:

- El código es público en la propia fuente (es el número de inscripción que el registro publica); seudonimizarlo no protege nada frente a quien tenga acceso a la fuente.
- Solo vive en el repo privado de datos; nunca en registros, en el repo de código ni en lo publicable (hay pruebas que lo comprueban).
- Es la identidad del SCD2 (PLAN §2.1): hace falta en claro para detectar reutilizaciones, contrastarlo con `id` y depurar casos con la fuente. Una seudonimización con clave añadiría un secreto que gestionar sin reducir el riesgo real.
- Se revisará si algún día los datos de bronce salen del repo privado.

## D5. Observación efectiva: la primera aceptada del día (15/12/2026)

- **Contexto:** el plan (§2.1) dice que cuenta la primera revisión aceptada de cada fecha; el código de F2 usaba la última válida para la mediana de cobertura. Dos criterios distintos darían dos historias distintas.
- **Decisión:** un solo criterio, el del plan, en `Almacen.observaciones_efectivas` y en el modelo dbt `observaciones` (un test comprueba que coinciden):
  1. Cuenta la **primera aceptada** del día. Las candidatas son las revisiones válidas con manifiesto y las ejecuciones `sin_cambios`, que equivalen a la captura que citan en `igual_a`. Se ordenan por el momento de aceptación; una cuarentena liberada se acepta cuando se libera, no cuando se descargó.
  2. Una revisión posterior solo la reemplaza con una **sustitución explícita**: una línea en `ops/pipeline_runs.jsonl` con `tipo: supersede`, `estado: ok`, `capture_date`, `rev`, `inicio_utc` y `motivos`. Si hay varias para una fecha, manda la más reciente. Si apunta a una revisión que no es válida, el build falla.
  3. Cuarentena, error o ausencia de ejecución: día **desconocido**. No es presencia ni ausencia, y queda en `dias_captura` con su motivo.
- **Por qué la primera:** relanzar la captura a mano no puede reescribir un día ya modelado (ni sus versiones, claves y eventos). Con «la última», el resultado dependería de cuántas veces se ejecutó. Corregir un día es posible, pero deja rastro.
- **Consecuencias:** la mediana de cobertura de la captura también usa la primera del día. La sustitución se registra con `python -m collacion sustituir-revision` (desde F7).

## D6. Capa plata: SCD2 con dbt-duckdb (15/12/2026)

- **Reconstrucción completa, sin `dbt snapshot`:** las versiones salen de huecos e islas sobre todas las observaciones válidas. Borrar la base y regenerarla da las mismas filas y claves. La salida es un fichero DuckDB privado y desechable; la historia está en el bronce.
- **Claves:** SHA-256 de (`registration_code`, `generacion`, `desde`). No cambian al añadir días. Sí pueden cambiar si se libera una cuarentena antigua o se sustituye una revisión, porque entonces cambia la historia.
- **Bajas inferidas:** `n_ausencias = 3` y `gracia = 2`, variables de dbt. Se exige `n_ausencias = gracia + 1`; con otro valor habría ausencias sin estado definido. `hasta` es la primera ausencia válida, así que una versión abierta se cierra con fecha anterior al confirmarse la baja; los eventos guardan `fecha` y `fecha_deteccion`.
- **Ausencia transitoria con cambio:** si el alojamiento vuelve dentro de la gracia con otros atributos, la versión anterior termina el día en que vuelve, no el día en que faltó. Dentro de una generación los intervalos son contiguos, y las ausencias se cuentan aparte.
- **Atributos versionados:** los del plan, comparados por identificador y no por etiqueta. Se añaden `object_type_id` (lo que el plan llama «modalidad» al hablar de cobertura) y `group_id` (completa o por habitaciones), porque `rental_type_ind` viene vacío en las viviendas de uso turístico de Sevilla.
- **Identidad:** solo una reaparición tras baja inferida con otra fecha de inscripción, provincia o municipio se marca `identidad_ambigua`. Si la fecha de inscripción o el `id` cambian sin baja de por medio, no se abre generación: un test avisa.
- **Barrio:** `barrio_id` y `version_cartografia` salen de la asignación de D8; son nulos si el alojamiento no tiene barrio conocido.
- **Privacidad:** los tests de dbt solo informan de recuentos. No se usan claves primarias en la base, porque el error de DuckDB escribe el valor duplicado en el registro. `dbt show` y `--store-failures` sí mostrarían o guardarían filas: no se usan en CI ni en producción.
- **Dependencias:** dbt Core 1.12 y dbt-duckdb en el extra `modelado`, con su propio fichero de bloqueo (`requirements/modelado.lock`, D10). La captura no instala dbt. Sin paquetes de dbt externos ni telemetría.
- **Frescura** (36 h): la mide la vigilancia sobre el estado publicado (D10), no dbt; en CI los datos sintéticos tienen fechas fijas.

## D7. Arreglos de las pruebas adversariales de F3 (15/12/2026)

Las pruebas con fuentes malas (`tests/adversarial/`) encontraron cuatro fallos. Corregidos en la versión 0.2.0 del paquete; al cambiar `version_proceso`, la fuente vigente se vuelve a evaluar con las reglas nuevas aunque su sha256 no cambie.

- **Redirecciones:** la descarga seguía cualquier redirección y solo descartaba la URL del manifiesto. Ahora cada dirección se comprueba **antes** de conectar: https, sin credenciales, puerto 443 y host exacto de `fuente.hosts_permitidos` (`config/captura.yml`), con un máximo de 5 saltos. Si no cumple, la ejecución termina en error (`E_REDIRECCION`), sin reintentos, sin captura y sin copiar la dirección al registro. Vale también para las consultas de control: que no respondan sigue siendo un aviso, pero que redirijan fuera impide la captura. Si la Junta cambia de host, la captura fallará hasta añadirlo a la lista (y a `redirect_host` del contrato) a propósito.
- **Coordenadas no usables:** el umbral del 15 % solo contaba las nulas. Ahora cuenta cada fila con coordenada nula, no convertible, no finita, fuera del rango de Andalucía o sin el SRID del contrato, una sola vez. Referencia del 14/12/2026: 764 nulas y 24 fuera de rango de 13.701 (5,8 %).
- **SRID nulo:** se sigue admitiendo en el contrato, porque las 764 filas sin SRID son exactamente las 764 sin coordenadas. Una coordenada presente sin SRID es no usable y cuenta para ese umbral.
- **Normalización del código:** una sola expresión (`contrato.expresion_codigo`: mayúsculas, sin espacios, controles ni caracteres invisibles; vacío pasa a nulo) para el Parquet, geo, los duplicados y `stg_openrta`. Una prueba comprueba que la macro de dbt es la misma. Ninguno de los 13.701 códigos del 14/12/2026 cambia. El bronce deja así de guardar el código literal de la fuente si esta introduce minúsculas o invisibles.

## D8. Barrio de cada alojamiento sin guardar su ubicación (F5, 15/12/2026)

- **Cartografía:** capa oficial «Barrios» de IDE.SEVILLA (CC BY 4.0), copiada en `cartografia/barrios/<version>/` con su manifiesto y los metadatos de la ficha que declaran la licencia. Se pide en EPSG:25830, el sistema de las coordenadas de OpenRTA, y se guarda en forma canónica (milímetros, orden fijo). `version_cartografia` son los primeros 16 caracteres del sha256 de ese contenido.
  - `descargar-barrios` la baja y la valida (110 polígonos, geometrías, sistema de referencia, claves y solapes), pero no la activa: la versión vigente se fija a mano en `config/captura.yml`. La captura diaria solo lee la copia.
  - `barrio_id` = distrito + nombre (`06-triana-este`); el `FID` de la capa no es estable. Son 110 polígonos y **109 barrios**: «Villegas» (Macarena) viene en dos piezas separadas por una calle y se trata como un solo barrio. Otro nombre repetido haría fallar la validación hasta revisarlo.
- **Asignación en la ejecución diaria:** al terminar la captura se calcula el barrio de los alojamientos de la capital y se guarda en la rama principal del repo de datos, un Parquet inmutable por captura y cartografía con `codigo`, `barrio_id` y `estado` (`asignado`, `fuera_de_barrios`, `sin_coordenada`, `coordenada_no_usable`). Nunca coordenadas ni distancias.
  - Cada ejecución calcula lo que falte con la cartografía vigente para las capturas que siguen en `geo`. Eso cubre a la vez la captura nueva, la reparación de un fallo y el cambio de cartografía. `asignar-barrios` hace lo mismo sin capturar.
  - Un fallo no cambia el estado ni el código de salida de la captura: queda en `barrios` y en los avisos del registro de ejecución.
- **Punto en polígono:** con shapely (GEOS). El borde cuenta como dentro y, si un punto toca varios barrios, gana el `barrio_id` menor. No hay tolerancia ni «barrio más cercano».
- **Sustituye al HMAC de la ubicación del plan (§2.3):** no hay ningún secreto que custodiar. A cambio, una coordenada que cambia dentro del mismo barrio no crea versión, y si sus coordenadas ya han caducado no hay forma de saber que cambió.
- **Orden de las cartografías:** `orden_activacion`, un entero revisado en el manifiesto de cada una y copiado al de cada asignación. No depende de la hora, no se cambia ni se repite (lo comprueban la carga y un test de dbt). A una captura nunca se le añade una cartografía anterior a las que ya tiene: volver a una antigua solo afecta a las capturas aún sin asignar.
- **Versiones (SCD2):** abre versión un barrio distinto del último conocido **bajo la misma cartografía**. De cada cartografía se recuerda el último barrio conocido, y dos capturas las compara solo la más antigua que compartan, conozca o no el barrio: añadir una cartografía no reescribe la historia. Un recuerdo anterior al último cambio ya contado no se usa, para no contar dos veces la misma mudanza. Sin barrio conocido (sin asignación, sin coordenada o fuera de los polígonos) no hay cambio: la versión conserva el último conocido. El barrio no entra en `hash_atributos`, y las claves siguen siendo el hash de (`registration_code`, `generacion`, `desde`).
- **Límites:**
  - Un fallo que no se repare antes de que caduquen las coordenadas (90 días) deja esa captura sin barrio para siempre.
  - Las capturas de más de 90 días conservan solo la cartografía con la que se asignaron: una serie larga por barrio puede mezclar cartografías, y `version_cartografia` lo indica.
  - Reparar un día puede adelantar la fecha de un cambio de barrio y, con ella, la clave de esa versión (igual que liberar una cuarentena, D6).
  - Si un cambio de barrio coincide con el de cartografía y las dos capturas no comparten ninguna, no se detecta.
  - La versión muestra el barrio según la cartografía más reciente. Si esta une dos barrios antes separados, dos versiones consecutivas pueden mostrar el mismo.
- **Cobertura:** un test exige barrio en ≥ 98 % de las viviendas de uso turístico de la capital en la última observación asignada. Medido con las capturas del 14 y 15/12/2026: 9.417 de 9.494 (99,2 %); del resto, 40 no tienen coordenada, 21 la tienen imposible y 16 caen fuera de los barrios.
- **Recuento de control:** `/count` responde `{"count": {"result": N}}` y antes no se interpretaba. La API va por delante del fichero (179.282 frente a 179.273), así que solo se avisa por encima de `fuente.recuento_tolerancia` (0,1 %); nunca hay cuarentena por esto. Los dos números quedan en el registro.

## D9. Capa oro publicable con supresión estadística (F6, 15/12/2026)

- **Qué se publica:** `mart_barrio_mes` (viviendas de uso turístico de la capital y sus plazas), `mart_ciudad_mes` (stock, plazas, % con barrio, altas observadas, bajas inferidas, ausencias provisionales) y `mart_inscripcion_mes` (serie registral, en una tabla propia para que no se pueda sumar por error a las altas). Altas y bajas no se publican por barrio. Los modelos con recuentos sin suprimir son privados, como el resto de la plata.
- **Calendario:** cada mes es su última observación válida, con su fecha, días observados y desconocidos, `provisional` (mes en curso según los datos, no según el reloj) y `parcial` (la historia empieza el 14/12/2026). Un mes sin observaciones sale `sin_dato`.
- **Barrio del mes:** una sola cartografía por mes, la más reciente de la última captura asignada, y el último barrio conocido de cada vivienda hasta esa fecha. No se usa el barrio de `dim_alojamiento_version`, que puede venir de una cartografía o de un día posteriores.
- **Bajas y revisiones:** una baja se fecha en la primera ausencia y se confirma dos observaciones después, así que puede aumentar las bajas de un mes ya publicado. `bajas_cerradas` indica que las ausencias del mes están resueltas. Aun así, liberar una cuarentena o sustituir una revisión (D5) puede cambiar cualquier mes. Las ausencias sin resolver no están ni en el stock ni en las bajas.
- **Estados:** `publicado`, `suprimido`, `sin_dato` y `no_aplica` (un movimiento que aún no puede existir: un alta necesita dos observaciones desde el inicio de la historia; una baja, además, que su primera ausencia caiga en el mes y otras dos observaciones detrás). `no_aplica` depende del número de observaciones, nunca del recuento. Un valor que no se publica no tiene campo `valor`.

### Regla de supresión

- **Primaria:** menos de 5 viviendas, incluido el cero, con sus plazas. «Sin barrio» es una celda más y, si se suprime, se suprime también el porcentaje con barrio.
- **Complementaria:** no se eligen celdas, se sube un umbral. Se suprimen todas las celdas con viviendas ≤ u, donde u es el menor valor ≥ 5 presente en la tabla tal que quedan al menos 3 celdas suprimidas, sus plazas no son todas iguales y cualquiera podría valer 0 aun sabiendo que es menor que la menor publicada. Es determinista. Al depender solo de los valores, intercambiar los de dos celdas suprimidas da exactamente la misma publicación: quien conoce la regla tampoco sabe cuál es la pequeña. Cuesta suprimir los empates.
- Si ningún umbral sirve, se suprime toda la tabla y el total de ciudad. También si el total es menor que 5.
- La serie registral suma el stock del último mes, así que usa la misma regla, con una celda más para las inscripciones sin fecha o fuera del rango.
- **Movimientos:** la variación del stock, que se publica, es altas + reapariciones + entradas − bajas − salidas − variación de los ausentes (sin resolver y transitorios). Entradas y salidas son cambios de tipo o de municipio. El test `movimientos_cuadran` comprueba esa identidad contra la plata. Reapariciones, entradas, salidas y transitorios no se publican ni se marcan: casi siempre serían menores que 5. Como casi siempre son 0, la regla protege como si el resto cuadrara exactamente. Se suprimen las tres si las altas o la suma de bajas y ausencias son menores que 5; si no, bajas y ausencias juntas si alguna lo es. Nunca una sola. Si los ausentes del mes anterior siguen sin resolver y están suprimidos, se suprimen también todos los del mes.
- La salida no dice si una supresión es primaria o complementaria, ni el umbral.

### Comprobación

`collacion.deduccion` recibe solo los JSON e intenta acotar cada valor suprimido con restas, plazas por vivienda, el porcentaje redondeado, la regla, el calendario de observaciones (qué no puede haber ocurrido todavía) y el cuadre del stock entre meses. En el cuadre, una sola incógnita se da por despejada; con dos o más no se deduce nada, porque los movimientos no publicados pueden tener cualquier signo. Si determina alguno, no se exporta. Las pruebas incluyen casos construidos que sí se despejan y recorren, con el SQL real, todas las tablas pequeñas para comprobar que conocer la regla no determina ninguna celda.

### Qué se garantiza y qué no

**Se garantiza**, para una edición y con lo que esa edición contiene: ninguna celda de barrio suprimida queda determinada por las restas con el total ni por conocer la regla, y ningún movimiento suprimido por el cuadre del stock de ciudad.

**No se garantiza:**

- **Rangos:** solo se impide el valor exacto. Se sabe que una celda suprimida es menor que la menor publicada, y cuánto suman todas las suprimidas.
- **Comparar meses:** si la celda complementaria de un mes se publica al siguiente y apenas ha cambiado, se le puede restar al grupo suprimido. Con una sola celda pequeña, eso la aproxima mucho. Un barrio que pasa de suprimido a publicado con 5 probablemente tenía 4.
- **Comparar ediciones:** por eso la cadencia es mensual (abajo). Con una edición diaria, la diferencia entre dos días muestra movimientos de una sola vivienda: un barrio que sube en 1 vivienda y 6 plazas delata un alta de 6 plazas, y la serie registral, el mes de inscripción de la que desaparece. Ninguna supresión sobre una edición lo evita. Entre dos ediciones mensuales la comparación sigue siendo posible, pero junta los movimientos de todo un mes.
- **Movimientos a partir de los barrios:** la variación de los barrios publicados pone un mínimo a las altas y bajas de ciudad suprimidas. En casos extremos, y suponiendo que nadie cambia de barrio ni de tipo, podría determinarlas.
- **Movimientos no publicados:** cuando altas, bajas y stock están publicados, la diferencia que falta es el saldo de reapariciones, entradas, salidas y transitorios, aunque sea de una sola vivienda. Se conoce el saldo, no sus partes ni el barrio.
- **Datos externos:** el registro es público. Quien descargue la fuente puede contar por sí mismo. La supresión evita que este producto señale viviendas concretas; no oculta lo que la Junta publica.

### Cadencia de publicación (decidida el 15/12/2026)

- Una edición al mes, con el mes cerrado: terminado y con `bajas_cerradas`.
- Una única edición inicial provisional, para el lanzamiento, con el mes en curso marcado como `provisional`.
- Nunca diaria. La captura y la construcción de la plata sí lo son; `exportar-oro` no impone esta cadencia; lo hace `edicion` (D10), que es lo que usa la tubería.

### Exportación

- `python -m collacion exportar-oro --datos <repo> --salida <directorio>` ejecuta `dbt build` en un temporal, compone los JSON solo desde los modelos `mart_*` y los valida contra `contracts/oro/v1/` (cada objeto cierra su lista de campos), la revisión de privacidad y el ataque. Si algo falla, la salida anterior no se toca.
- El directorio se cambia entero con dos cambios de nombre (la salida pasa a `.anterior` y la nueva ocupa su sitio). **Ventana que queda:** si el proceso muere justo entre los dos, la salida no existe hasta la siguiente ejecución de `exportar-oro`, que la devuelve a su sitio antes de construir nada, aunque después falle.
- `meta.json` lleva el sha256 de los otros dos ficheros. Quien despliegue debe ejecutar antes `python -m collacion comprobar-oro --salida <directorio>`, que falla si falta alguno o no son de la misma edición, y en ese caso no tocar lo desplegado.
- Mismos datos y mismo código, mismos bytes: no hay fecha de generación, y `meta.json` lleva la de los datos.
- **Contratos de dbt** obligatorios en toda la carpeta `oro`: cambiar una columna o su tipo rompe el build.
- **`VERSION_REGLAS`:** `version_proceso` ya no usa la versión del paquete, sino la última que cambió las reglas de captura (0.3.0). Subir el paquete por otra capa no crea otra revisión del bronce. Quien cambie lo que la captura acepta o guarda tiene que subirla.

## D10. Producción: publicación, cadencia y vigilancia (F7, 15/12/2026)

- **Dos trabajos en el repo privado.** `capturar` termina subiendo la captura; `modelar` empieza después, en otra máquina y con sus propias dependencias (`requirements/modelado.lock`). Un fallo de dbt no puede perder una captura. Del modelado solo se guarda una línea en `ops/calidad.jsonl`: la base es privada y se borra.
- **Subida sin pérdidas** (`collacion.subida`): los trabajos parten del `main` actual, no del commit del evento. Si el push se rechaza, se rehace el mismo cambio sobre el `main` y la `geo` que haya, hasta 4 intentos. Solo sabe añadir ficheros y líneas de `ops/`; si tuviera que pisar algo, el commit va a una rama `rescate/...` del repo privado, sin coordenadas. A `geo` solo se añade lo que la ejecución aportó: lo que alguien haya borrado no vuelve.
- **Toda ejecución deja rastro:** cada registro lleva `ejecucion` (`<run_id>-<run_attempt>`). El segundo trabajo comprueba, antes de instalar nada, que la de la captura esté en `main`; si no, anota un error. No cubre un fallo al descargar los propios repos: de eso avisa la vigilancia.
- **Tres repos.** Lo publicable va a `collacion-publico`, que solo contiene `estado.json`, los tres JSON del oro y, mantenidos a mano, `README.md` y `LICENSE`. El repo privado escribe en él con una clave de despliegue limitada a ese repo. Se descartó un token personal: alcanza más repos y caduca.
  - Un paso prepara y comprueba el commit (lista blanca de ficheros, esquemas, privacidad, deducción y que el oro sea el de la edición declarada) sin tener la clave. El siguiente tiene la clave y solo hace `git push`, con la huella de host de GitHub fijada.
  - Sin clave, el resto funciona y queda un aviso.
- **`estado.json`** (`contracts/estado/v1/`): se genera a diario, también si la captura o el modelado fallan. No lleva recuentos de alojamientos ni motivos: un total diario mostraría movimientos de una sola vivienda. `calidad` cuenta tests, no filas.
  - `ultimo_exito_utc` es la hora de la última **captura** válida que además pasó el modelado. Repetir el modelado de una captura vieja no la rejuvenece.
  - Con varias ejecuciones el mismo día cuenta la mejor (`ok`, `sin_cambios`, `cuarentena`, `error`). Un día pasado cambia a `ok` si se libera su cuarentena.

### Cadencia de las ediciones

- **Mes cerrado:** tiene `bajas_cerradas`, es decir, hay dos observaciones válidas posteriores a la última del mes (`n_ausencias - 1`), que por definición son de un mes posterior. No hay margen en días: si la fuente no responde, no se sabe si las ausencias del mes eran bajas, y esperar no lo aclara. Lo normal es que diciembre cierre el 2 de enero.
- **La edición mensual termina en su mes.** Las observaciones posteriores solo sirven para cerrar las bajas (variable `oro_hasta_mes` de dbt). Incluir los primeros días del mes siguiente permitiría comparar el 31 con el 2, que es una comparación casi diaria.
- **Si se cierran varios meses a la vez,** sale una edición con el último; los anteriores van dentro.
- **Provisional:** una sola, solo si no hay ninguna edición ni ningún mes cerrado, solo con el primer mes de la historia y solo si faltan al menos 7 días para que acabe. Con menos margen, la diferencia con la definitiva mostraría movimientos de pocos días. Para diciembre de 2026, el último día con margen es el 24; después, la primera edición será la mensual.
- **No se regenera.** Cada edición se guarda en `ediciones/mes=AAAA-MM/rev=NN/` del repo privado y se anota en `ops/ediciones.jsonl` antes de publicarse. Publicar es copiarla, así que cada día se suben los mismos bytes. Rehacer la vigente exige `--rehacer --motivo`, que queda registrado.

### Vigilancia

- Un workflow del repo público de código lee `estado.json` cada 6 h. Si el último éxito supera 36 h, o el fichero falta, no cumple su esquema entero o lleva fechas imposibles o futuras (margen de reloj: 10 min), abre un issue `pipeline-fallo`. No abre otro mientras siga abierto, y lo cierra al recuperarse. Solo cuentan los issues con su marca y escritos por `github-actions[bot]`. Sustituye a la función de Netlify del plan: no necesita ningún secreto, solo el `GITHUB_TOKEN` con `issues: write`.
- Está fuera de la tubería para avisar aunque esta no llegue a arrancar. El issue solo lleva textos propios y fechas validadas, nunca contenido del fichero.
- Mientras `collacion-publico` no exista, no hace nada. Con la variable `VIGILANCIA_ACTIVA` a `true`, que no exista también es un fallo.
- **Límite:** GitHub desactiva los cron de un repo público tras 60 días sin actividad, y nadie vigila al vigilante. Se mitiga con una revisión semanal (`docs/operacion.md`).

### Qué no cubre

- La comparación entre ediciones mensuales y los demás límites de D9 siguen igual.
- Sin edición nueva, el oro publicado puede quedarse atrás con `estado.json` en verde: por ejemplo, si `edicion` falla por deducción. El trabajo termina en rojo y llega un correo, pero no se abre issue.
- El historial de `collacion-publico` conserva todas las ediciones y todos los estados.

## D11. El proyecto pasa a llamarse Collación (15/12/2026)

- Antes se llamaba «Cimiento». Cambian los repos, el paquete de Python, las variables de entorno y la clave `versiones.collacion` de los JSON. Todavía no se había publicado ningún dato, así que los contratos siguen en la v1.
- **Lo archivado no se toca.** Los manifiestos y registros anteriores a la 0.6.0 conservan la clave `versiones.cimiento`; ningún proceso la lee.
- **`version_proceso` conserva el prefijo `cimiento-`.** Identifica las reglas con las que se aceptó cada captura: si cambiara, una fuente ya archivada se volvería a guardar como otra revisión.
