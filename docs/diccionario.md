# Diccionario de datos: OpenRTA

Fuente: Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía. Licencia CC BY 4.0 (ficha `openrta` del catálogo de datos abiertos de la Junta). Perfilado en F0 el 2026-12-14 sobre la descarga completa (179.273 registros, toda Andalucía). Contrato asociado: `contracts/openrta.yml` v1.

## La fuente

| Aspecto | Valor observado |
|---|---|
| Endpoint usado | `https://datos.juntadeandalucia.es/api/v0/openrta/all?format=json` (302 a `www.juntadeandalucia.es/ssdigitales/festa/download-pro/dataset-openrta.json`) |
| Formato | JSON: lista de objetos, UTF-8, ~333 MB. Cada objeto trae sus claves; los nulos son `null` |
| Variante CSV | `?format=csv`, ~70 MB, separador `\|`. **No se usa**: ver «Por qué JSON y no CSV» |
| Cabeceras HTTP | `Last-Modified`, `ETag` (MD5 del objeto, estilo S3) y `Content-Length`; sin compresión |
| Fecha de la fuente | Endpoint `/api/v0/openrta/search/lastUpdateData` devuelve `{"date": ...}` (hora de actualización de los datos, de madrugada), distinta del `Last-Modified` del fichero (generado a mediodía) |
| Recuento de control | Endpoint `/api/v0/openrta/count` responde `{"count": {"result": N}}`; coincidió con la descarga el 14/12/2026 y el 15/12 iba 9 registros por delante |
| Coordenadas | ETRS89 / UTM 30N (`srid` = 25830 en todas las filas con coordenadas). Se publican como texto y **mezclan separador decimal** («,» en ~93 %, «.» en ~6 %, enteros en ~1 %) |
| Valores «vacíos» | `null`, cadena vacía o `-` (la fuente usa `-` para «no publicado», p. ej. en email y teléfonos) |

### Por qué JSON y no CSV
1. El CSV cambia de esquema a mitad del fichero sin repetir la cabecera: la cabecera y las primeras ~30.000 filas tienen 72 columnas; desde ahí las filas tienen 92 (se intercalan 20 columnas `guide_*` en la posición 19). Leído con la cabecera, todo lo posterior queda desalineado.
2. Unas 57 filas tienen el carácter `|` dentro de textos libres (`name`, `domicile_complement`, `establishment_address`, `door`) sin comillas, lo que produce filas de 73-94 campos.
3. El JSON tiene los mismos registros (mismo recuento, mismos `id` y códigos), tipos nativos y claves explícitas por registro.

## Columnas

Uso: **B** = bronce (lista blanca), **G** = bronce-geo privado (retención 90 días), **—** = se descarta en la ingesta.
PII: **sí** = dato personal o de contacto; **potencial** = puede señalar a una persona física (se guarda solo en almacén privado y nunca se publica); **no**.
«% vacío» sobre toda Andalucía (null, `''` o `-`). Los significados marcados *(inferido)* no tienen documentación oficial y se deducen de los valores.

### Identidad y fechas
| Columna | Tipo | Significado | % vacío | Uso | PII |
|---|---|---|---|---|---|
| `registration_code` | texto | Código de inscripción en el RTA, p. ej. `VUT/SE/NNNNN`: prefijo de tipo, provincia y número correlativo | 0 | B, G | potencial |
| `id` | entero | Identificador interno del registro | 0 | B, G | potencial |
| `registration_date` | texto `AAAAMMDD` → fecha | Fecha de inscripción | 0 | B | no |
| `activity_start_date` | texto `AAAAMMDD` → fecha | Fecha de inicio de actividad | ~0 | B | no |
| `father_id` | entero | `id` del establecimiento del que depende *(inferido)* | ~100 | B | no |

### Tipo de servicio
| Columna | Tipo | Significado | % vacío | Uso | PII |
|---|---|---|---|---|---|
| `object_type_id` | entero | Tipo de servicio (46 = Vivienda de uso turístico) | 0 | B | no |
| `objects_type_id` | texto | **Etiqueta** del tipo, pese al nombre (25 valores) | 0 | B | no |
| `group_id`, `group` | entero, texto | Grupo dentro del tipo (en viviendas: Completa / Por habitaciones; en hoteles: Hotel, Hostal…) | 11 | B | no |
| `category_id`, `categories` | entero, texto | Categoría (estrellas, llaves, Básica, Única…) | 96 | B | no |
| `modality_id`, `modalities` | entero, texto | Modalidad (Ciudad, Playa, Rural, Carretera, On line, Presencial) | 96 | B | no |
| `rental_type_ind` | texto | Indicador de tipo de alquiler (`C`, `H`) *(inferido: completa / por habitaciones)* | 100 | B | no |
| `shared_ind` | texto | Indicador de uso compartido (`S`/`N`) *(inferido)* | 89 | B | no |
| `private_use_ind` | texto | Indicador de uso privado (`S`/`N`) *(inferido)* | 69 | B | no |
| `ind_pub_open_rta` | texto | Publicado en OpenRTA (`S` en todos salvo 1) | 0 | B | no |

### Capacidad
| Columna | Tipo | Significado | % vacío | Uso | PII |
|---|---|---|---|---|---|
| `tot_gen_places` | entero | Plazas totales | 2 | B | no |
| `tot_gen_ua` | entero | Unidades de alojamiento (habitaciones/unidades) | 2 | B | no |
| `maximum_capacity_camp`, `total_camp_sites`, `num_camping_plots`, `np_camping_plots`, `num_fixed_installations`, `np_fixed_installations`, `surface_fixed_installations` | enteros | Capacidad de campings | ~100 | — | no |

### Territorio
| Columna | Tipo | Significado | % vacío | Uso | PII |
|---|---|---|---|---|---|
| `province_id`, `provinces` | entero, texto | Provincia. **`province_id` es un id interno, no el código INE** (Sevilla = 11) | ~0 | B | no |
| `municipality_id`, `municipalities` | entero, texto | Municipio (id interno; Sevilla capital = 6372) | ~0 | B | no |
| `core_id` | entero | Núcleo de población *(inferido)* | 1 | B | no |
| `postal_code` | texto | Código postal | 1 | B | no |
| `locality` | texto | Localidad o núcleo (texto libre) | 31 | — | no (minimización) |
| `coord_x`, `coord_y` | texto → real | Coordenadas UTM 30N (EPSG:25830) | 5 | G | potencial |
| `srid` | texto | Sistema de referencia de las coordenadas | 5 | B, G | no |

### Dirección y contacto (descartadas)
| Columna | Significado | % vacío | Uso | PII |
|---|---|---|---|---|
| `holder` | Titular (persona jurídica; en personas físicas aparece `-`) | 80 | — | sí |
| `email`, `phone`, `mobile` | Contacto (hoy todo `-`) | 100 | — | sí |
| `url` | Web del establecimiento | 99 | — | sí |
| `establishment_address` | Dirección completa | 0 | — | sí |
| `catastral_ref` | Referencia catastral (identifica el inmueble) | 6 | — | sí |
| `name` | Nombre comercial (a menudo es una dirección) | 1 | — | sí |
| `description` | Descripción libre | ~100 | — | sí |
| `road_code`, `road_type_id`, `road_name`, `numbering_type`, `km`, `km_num`, `block`, `portal`, `staircase`, `floor`, `door`, `domicile_complement` | Partes de la dirección | variable | — | sí |
| `guide_*` (20 columnas: `guide_email`, `guide_phone`, `guide_mobile`, `guide_fax`, dirección, `guide_ind_consent_broadcast`…) | Contacto de **Guías de turismo** (personas físicas). Solo existen en ~1.460 registros y **traen email y teléfonos en claro** | ~99 | — | sí |

### Otras (descartadas por minimización)
`active_tourism_activities`, `fixed_mobile_ind`, `ind_office_tour_integrated_network`, `languages`, `online_ind`, `rating_num`, `rtadseg_presentation_date`, `rtadseg_verif_result`, `rtadseg_verification_date`, `state_present_rtadseg`, `state_verif_rtadseg`, `spec_list`, `specialties`, `tourism_office_ownership`, `zonal_specific_ind`. Sin uso previsto en el núcleo; ninguna es personal salvo que se demuestre lo contrario.

## Hallazgos de calidad (F0)
- `registration_code` e `id`: únicos en toda la descarga, sin nulos ni espacios; 2 códigos en minúsculas (`vtar/ma/...`).
- Patrón dominante `PREFIJO/PROV/NNNNN`; Guías de turismo sin provincia (`GT/NNNNN`) y Agencias de viajes con otro formato (`X.X.XX-NNNNNN-N`). Algunos VTAR llevan sufijo `-N`.
- El número del código crece con `registration_date` (Spearman ≥ 0,999 por provincia en VUT): coherente con un correlativo asignado al inscribir.
- Unos pocos códigos tienen abreviatura de provincia distinta de la provincia declarada (3 en la provincia de Sevilla).
- Fechas inverosímiles: 19 inscripciones antes de 1950 (mínimo año 0001) y 1 en el futuro (año 2411).
- Coordenadas con separador decimal mixto (ver arriba); 37 de Sevilla capital caen fuera de una caja aproximada del término municipal y 22 de la provincia tienen magnitudes imposibles (separador decimal perdido o coordenada negativa). En viviendas de uso turístico de Sevilla capital: 40 sin coordenadas y 32 fuera de la caja (0,8 %).
