# Operación

Guía para quien mantiene la tubería. El porqué de cada decisión está en [`decisiones.md`](decisiones.md) (D10).

## Qué se ejecuta y dónde

| Dónde | Workflow | Cuándo | Qué hace |
|---|---|---|---|
| `collacion-datos` (privado) | `captura-diaria`, trabajo `capturar` | 14:37 UTC | Descarga, valida, archiva y **sube** la captura |
| `collacion-datos` (privado) | `captura-diaria`, trabajo `modelar` | después | `dbt build`, edición del oro si toca, `estado.json` y publicación |
| `collacion` (público) | `vigilancia` | cada 6 h | Lee `estado.json` publicado; abre o cierra el issue `pipeline-fallo` |

Lo publicado está en `maarcoopg/collacion-publico`: `estado.json` (diario) y `oro/{ciudad,barrios,meta}.json` (mensual). Además admite `README.md` y `LICENSE`, que se mantienen a mano y la tubería no toca. Cualquier otro fichero detiene la publicación.

Registros, en `ops/` del repo privado: `pipeline_runs.jsonl` (ejecuciones), `calidad.jsonl` (un resumen por `dbt build`, con los nombres de los tests que fallan) y `ediciones.jsonl` (ediciones del oro).

Las órdenes de esta guía se lanzan desde el repo de código, en el commit de `codigo.ref` y con el entorno instalado ([`desarrollo.md`](desarrollo.md)), sobre un clon **actualizado** del repo de datos. Si el workflow está en marcha no pasa nada grave: al subir, combina su cambio con el `main` que encuentre. Solo si ambos tocan lo mismo acaba en una rama de rescate (ver abajo).

## Revisión semanal (2 minutos)

1. En `collacion`, *Actions > vigilancia*: que siga activa y con ejecuciones recientes. **GitHub desactiva las tareas programadas de un repo público tras 60 días sin actividad en él**, y entonces nadie vigila. Se reactiva con el botón *Enable workflow* o con `gh workflow enable vigilancia -R maarcoopg/collacion`. El repo privado no tiene ese límite.
2. Issues abiertos con la etiqueta `pipeline-fallo`.

## Ha fallado algo

El aviso llega por el correo de GitHub (trabajo en rojo en `collacion-datos`) o por el issue `pipeline-fallo`.

| Síntoma | Qué mirar | Qué hacer |
|---|---|---|
| `capturar` en rojo, `E_DESCARGA` o tiempo agotado | La fuente | Suele ser pasajero: *Run workflow* pasadas unas horas. Un día perdido queda como desconocido; no se rellena |
| `E_REDIRECCION` | La Junta puede haber cambiado de servidor | Comprobar el destino y añadirlo a `fuente.hosts_permitidos` (D7) |
| Salida 3 | Cuarentena | Ver abajo |
| `E_SIN_REGISTRO` | La ejecución no dejó registro en `main`: falló la instalación o la rama `geo`, se agotó el tiempo o hubo rescate | Ver el registro del trabajo; relanzar |
| «los datos están en la rama rescate/...» | `main` cambió durante la ejecución y chocaban | Ver «Rama de rescate» |
| `modelar` en rojo en «dbt build» | `con_fallo` en la última línea de `ops/calidad.jsonl` | La captura **ya está guardada**. Corregir el modelo, actualizar `codigo.ref` y relanzar |
| En rojo en «Edición», `E_DEDUCCION` | Un valor suprimido se podría despejar | No se publica y sigue la edición anterior. Revisar la regla de D9; no saltarse la comprobación |
| En rojo en «Preparar», `E_LISTA_BLANCA` | Un fichero ajeno en `collacion-publico` | Borrarlo de ese repo |
| En rojo en «Subir» | Clave borrada o sin escritura, o huella de GitHub cambiada | Ver «Clave de publicación» |
| Issue abierto y todo en verde | ¿Se ha ejecutado hoy? ¿Existe la clave? | Los cron de GitHub se retrasan y a veces se omiten: *Run workflow* |

El issue se cierra solo en la siguiente pasada tras recuperarse (máximo 6 h; antes, lanzando `vigilancia` a mano).

`ultimo_exito_utc` exige captura válida **y** modelado correcto. Una cuarentena o un test de dbt en rojo durante más de 36 h abren, por tanto, el issue.

## Cuarentena

Los motivos están en `quarantine/.../manifest.json`. Si el cambio es real (no un fichero parcial ni un error de la fuente):

```bash
python -m collacion liberar-cuarentena --datos ../collacion-datos --fecha AAAA-MM-DD --rev NN --motivo "explicación breve"
git -C ../collacion-datos add -A
git -C ../collacion-datos commit -m "liberar cuarentena AAAA-MM-DD"
git -C ../collacion-datos push --atomic --force-with-lease=geo origin main geo
```

Antes hay que traer la rama de coordenadas (`git -C ../collacion-datos fetch origin +geo:geo`). Si el cambio no es real, no se hace nada: el día queda como desconocido.

## Rama de rescate

Al subir, si `main` ha avanzado, la ejecución rehace su cambio encima (añade ficheros y líneas de `ops/`) y lo reintenta. Si tendría que pisar algo, por ejemplo dos capturas con la misma fecha y `rev`, deja `main` y `geo` como estaban, sube su commit a `rescate/<captura o modelado>-<ejecución>` y termina en rojo.

```bash
git -C ../collacion-datos fetch origin
git -C ../collacion-datos diff --stat origin/main...origin/rescate/captura-NNN-N
```

- **Captura:** si ese día ya tiene otra captura válida en `main`, la rescatada sobra. Si no, lo más sencillo es relanzar el workflow el mismo día. Si ya no es posible, copiar sus directorios con un `rev` libre (corrigiendo `revision` en el manifiesto) y añadir su línea de `ops/pipeline_runs.jsonl` con esa ruta.
- **Modelado:** no hay nada que recuperar: se regenera relanzando. La edición no llegó a publicarse.

La rama **no lleva coordenadas**, que solo viven en `geo`. Las de esa captura se pierden, aunque su barrio, si se asignó, sí va en la rama. Al terminar, borrarla: `git push origin --delete rescate/...`.

## Corregir un día: sustituir una revisión

Cuenta la primera captura aceptada de cada día (D5). Para que cuente otra revisión **válida** de ese mismo día:

```bash
python -m collacion sustituir-revision --datos ../collacion-datos --fecha AAAA-MM-DD --rev NN --motivo "explicación breve"
```

Añade una línea `supersede` a `ops/pipeline_runs.jsonl`; después, commit y push de `main`. Se deshace con otra sustitución hacia la revisión anterior: manda la más reciente. Si el día pertenece a un mes ya publicado, la edición **no** cambia sola.

## Ediciones del oro

La cadencia la impone `python -m collacion edicion` (D10): una por mes cerrado y, si se llega a tiempo, una provisional del primer mes. Rehacer la vigente es una decisión manual:

```bash
python -m collacion modelar --datos ../collacion-datos
python -m collacion edicion --datos ../collacion-datos --rehacer --motivo "explicación breve"
```

Luego, commit y push de `main`; se publica en la siguiente ejecución. **Solo para corregir un error.** Dos ediciones cercanas se pueden comparar, y la diferencia puede mostrar una sola vivienda.

## Actualizar el código que se ejecuta (`codigo.ref`)

Tras fusionar un cambio revisado en `collacion`:

```bash
git -C ../collacion fetch origin && git -C ../collacion rev-parse origin/main > codigo.ref   # desde collacion-datos
git add codigo.ref && git commit -m "código: fijar <sha corto>" && git push
```

Si ha cambiado `datos-plantilla/.github/workflows/captura.yml`, copiarlo en el **mismo** commit: el workflow y el código que llama van a la par. Comprobar con *Run workflow*. Para volver atrás, revertir ese commit.

## Clave de publicación

Es una clave de despliegue SSH con escritura en `collacion-publico` y en nada más. Sin ella la tubería funciona igual, no genera ediciones y deja un aviso.

### Alta, paso a paso

1. Crear el repo y, si se quiere, subir `publico-plantilla/README.md` como `README.md`. Sin `.gitignore` ni nada más:

   ```bash
   gh repo create maarcoopg/collacion-publico --public --description "Estado y agregados publicados por Collación"
   ```

2. Generar la clave en una carpeta temporal fuera de cualquier repo y de OneDrive. Sin contraseña, porque la usa un proceso automático:

   ```bash
   d="$(mktemp -d)"
   ssh-keygen -t ed25519 -N "" -C "collacion-datos a collacion-publico" -f "$d/clave"
   ```

3. Parte pública en el repo público, con escritura:

   ```bash
   gh repo deploy-key add "$d/clave.pub" -R maarcoopg/collacion-publico --allow-write --title "collacion-datos"
   ```

4. Parte privada como secreto del repo privado:

   ```bash
   gh secret set COLLACION_PUBLICO_CLAVE -R maarcoopg/collacion-datos < "$d/clave"
   ```

5. Borrar las dos: `rm -rf "$d"`. No hace falta copia; si se pierde, se crea otra.
6. Lanzar `captura-diaria` y comprobar que `collacion-publico` tiene `estado.json` y los tres ficheros de `oro/`.
7. Lanzar `vigilancia` en `collacion` y, si va bien, declararla activa para que también avise si el repo público desaparece:

   ```bash
   gh variable set VIGILANCIA_ACTIVA -R maarcoopg/collacion --body true
   ```

Entre los pasos 1 y 6 el repo existe sin `estado.json`: si la vigilancia pasa en ese rato abre el issue, que se cierra solo después.

### Cambiarla o retirarla

Para cambiarla, repetir los pasos 2 a 5 y borrar la anterior (`gh repo deploy-key list` y `delete`). Si se sospecha que se ha filtrado, borrarla **primero** en `collacion-publico` y revisar su historial.

### Huella de GitHub

El workflow solo acepta la clave de host ed25519 de `github.com` que lleva escrita. Si GitHub la cambia, el paso falla sin enviar nada: contrastar la nueva con <https://api.github.com/meta> y con la documentación de GitHub, y actualizar `HOST_GITHUB`. Nunca usar `ssh-keyscan` ni desactivar la comprobación.

## Consumo de Actions

El repo privado gasta de la cuota gratuita (2.000 min/mes); los públicos no. GitHub redondea cada trabajo al minuto.

| | `capturar` | `modelar` | Al mes (30 días) |
|---|---|---|---|
| Habitual | 9-12 min | 2 min (estimado) | 330-420 min |
| Fuente lenta todos los días | 17 min | 3 min (estimado) | 600 min |
| Tope por `timeout-minutes` | 45 min | 20 min | 1.950 min |

Ni agotando el tiempo a diario se pasa de la cuota, siempre que no haya otros repos privados gastando ni muchos relanzamientos a mano. El coste es 0 €.
