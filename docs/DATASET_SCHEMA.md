# Catálogo maestro de etapa 3

Cada ejecución ocupa `<output>/<start>_<end>/`. Etapas publican directorios
atómicos; `catalog/` contiene Parquet y GeoParquet. `schema.json` registra tipos
efectivos y CRS, `run.json` configuración resuelta, commit y versiones, y
`manifest.json` firmas de entradas/código y hashes de salidas. Los CSV crudos
permanecen fuera del catálogo; no se almacenan imágenes.

| Tabla | Clave primaria | Relaciones y contenido |
| --- | --- | --- |
| detections | detection_id string | FIRMS normalizado, geometría Point EPSG:4326, fuente, SHA, filas y archivos originales |
| cfva | fire_id string | ID original, año, día oficial, áreas, geometría EPSG:32632, indicadores QA |
| events | event_id string | Identidad retrospectiva hash de miembros, intervalo observado, cantidad y plataformas, geometría de observaciones EPSG:32632 |
| event_detections | detection_id | FK detections, FK events nullable; cluster_id -1 indica ruido |
| associations | event_id + fire_id | FK events/CFVA, fracción, grados del grafo, ambigüedad, selección y motivo |
| operational_events | operational_event_id | Creación causal UTC; no es FK a events |
| snapshots | snapshot_id string | FK operacional, corte UTC, horizonte, estado, ROI y búsqueda |
| snapshot_detections | snapshot_id + detection_id | Miembros conocidos al corte; FKs a snapshots/detections |
| transitions | registro de log | Hora UTC, ID operacional, created/merged/split/retired/state_*, IDs relacionados JSON |
| features | snapshot_id | FK snapshot, una fila de predictores por snapshot |
| labels | event_id | FK events/CFVA, burned_area_ha oficial, procedencia y uso evaluation_only |
| association_status | event_id | candidate/ambiguous/unmatched_unknown |
| observation_inventory | registro de inventario | Disponibilidad/descarga/caché por producto y día; puede estar vacío si no se adquirió con esta CLI |
| quality | table + field | Cantidad de filas y faltantes por campo; flags detallados viven en sus tablas fuente |

IDs retrospectivos son reproducibles para el mismo conjunto de detecciones;
cambiar miembros puede cambiar su ID. IDs operacionales derivan solo de miembros
conocidos y creación UTC; fusiones se registran. Duplicados CFVA se conservan con
IDs de catálogo distintos, conservando `source_fire_id`/`original_fire_id`.
Los IDs CFVA incluyen hash del archivo fuente: una revisión crea otra identidad.

Tipos y unidades estables: coordenadas float64 grados WGS84; distancias float64
metros; áreas float64 hectáreas; FRP float64 MW; temperaturas float64 K separadas
por producto/banda; duraciones float64 horas; tiempos timestamp UTC; indicadores
booleanos; conteos enteros. Los tipos de columnas originales FIRMS/CFVA se conservan
según fuente. Tablas vacías mantienen columnas y pueden tener tipos Arrow null
en campos sin valores; `schema.json` hace explícita esa diferencia.

`features`: sum/max/mean/p50/p90 FRP, pendiente MW/h por adquisiciones,
conteo válido, resúmenes heredados por familia, brillo JSON por producto/banda,
evolución JSON por adquisición (FRP y conteos), duración, intervalos, frecuencia,
RMS espacial, casco observado, densidad, distancia media al vecino más cercano,
coordenadas, plataformas y distribuciones por producto. Máscaras indican datos
ausentes y cantidades no definidas (densidad con casco de área cero, frecuencia
con duración cero). `frp_sum_mw` suma observaciones: **no es energía acumulada**
ni corrige solapamientos de sensores. El casco no estima superficie final quemada.

Snapshots: `created_at`, `cutoff_utc`, `horizon_h`, `state`, `availability_proxy`,
`longitude`, `latitude`, `search_start_utc`, `search_end_utc`, `roi_crs`, geometry.
`ModalityProvider` define una interfaz de consulta futura por esos metadatos.
No contiene implementaciones Landsat, Sentinel-2, ERA5-Land, DEM ni AlphaEarth.

Integridad: claves únicas/no nulas, FKs, cobertura de membresías y características,
etiqueta respaldada por candidata seleccionada, superficie positiva y ausencia de
miembros futuros. `quality` y los reportes exponen faltantes sin convertirlos a cero.

## Productos Landsat de etapa 4

Directorio `<output>/<mode>/<hash-config>/<stage>`; tablas separadas del catalogo
maestro de etapa 3. `manifest.json` contiene firma y hashes de archivos de cada etapa.

| Tabla/archivo | Contenido |
| --- | --- |
| inventory/scenes.parquet | escena, coleccion, sensor, producto, adquisicion, disponibilidad/verificacion/procedencia, nivel, WRS, nubes, cobertura por modalidad, snapshot, ventana, corte, grilla JSON |
| inventory/coverage.parquet | consultas por snapshot/ventana/sensor/producto, incluso sin candidatos |
| select/selection.parquet | candidatos aceptados y rechazados, elegibilidad y seleccion por modalidad, motivo, edad y proxy |
| download/downloads.parquet | escena + grilla + ruta de cache local |
| preprocess/assets.parquet | asset_id, snapshot/evento, escena, ventana, sensor/producto, tiempos, grid_id y ruta relativa |
| preprocess/<asset>/metadata.json | procedencia, escalas, unidades, version, cobertura recalculada y grilla |
| preprocess/<asset>/*.tif | optical, lst o bt, quality y evidence; float32, NaN nodata, CRS/transform y nombres de banda |
| features/features.parquet | estadisticas, indices, anomalias, flags simulated y availability_proxy |
| features/temporal.parquet | identificadores y estadisticas de diferencias/composites |
| audit/* | disponibilidad por evento, horizonte, sensor, ventana, mes, tamano final y calidad de asociacion |
| visualize/* | PNG con fechas/CRS/QA y sequence.csv |

Las rutas de cache son locales; los assets procesados usan rutas relativas.
La evidencia sin filtrar no entra en predictores. `availability_proxy` y
`thermal_saturation_observable=False` deben preservarse aguas abajo.
Los conteos del inventario son asociaciones y pueden repetir escenas entre ventanas.
