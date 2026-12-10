# Etapa 4: validación real Landsat

Fecha: 2026-12-10. **Conexión GEE aprobada; validación satelital de extremo a
extremo bloqueada por ausencia del catálogo real. Etapa 4 no aceptada como
validada con imágenes reales.** No se inició etapa 5.

## Estado recuperado y auditoría

Base `2ad2349`; árbol de código inicialmente limpio. `.github.rar` y
`SardiniaFireAI.zip` eran archivos no versionados y permanecen intactos.
Se leyeron README, ROADMAP, LANDSAT, STAGE4_REPORT, DATA_SOURCES, DATASET_SCHEMA,
DATA_LEAKAGE, TURING_SETUP, research_pre.yaml y el historial reciente.

Se utilizó exclusivamente `.venv/Scripts/python.exe` (Windows/Python 3.12).
`earthengine-api` instalado: 1.7.55. Existe el archivo local de credenciales EE;
no se imprimió ni copió su contenido. GEE_PROJECT y provider.project estaban
ausentes, al igual que variables alternativas de proyecto y configuración
gcloud que identificara uno. El usuario proporcionó el proyecto autorizado.

No existe `data/` en este checkout. No se encontraron snapshots.parquet,
snapshot_detections.parquet ni detections.parquet al buscar en el proyecto y
`C:/Doctorado/MiniProyectos` excluyendo entornos y metadatos Git. Tampoco se
encontraron entradas FIRMS/CFVA/territoriales en esa búsqueda. El índice del ZIP
preexistente no contiene Parquet, CSV, GeoPackage ni shapefile; no se extrajo ni
modificó el archivo. Esto describe el ámbito inspeccionado, no prueba ausencia
en otros discos o Turing. Se solicitó al usuario la ubicación de los datos.

## Conexión remota real

Con el ID facilitado por el usuario se ejecutó:

```python
ee.Initialize(project=project_id)
print(ee.Number(1).getInfo())
```

Resultado real: **1**. Credenciales existentes funcionales; sin reautenticación,
creación de proyectos ni cambios de facturación. El servicio emitió dos veces
una advertencia de cuota de cómputo no comercial excedida y modo restringido.
No se ha medido su efecto sobre consultas Landsat. No se debe interpretar la
conexión exitosa como disponibilidad de cuota suficiente para el piloto.

Esta prueba sí contactó Earth Engine. Las consultas de colecciones, descargas de
imágenes y exportaciones GCS no se ejecutaron. No hay IDs de escenas/eventos
validados, ni píxeles reales procesados. Las consultas a documentación pública
no constituyen adquisición de imágenes.

## Configuración y evidencia preservada

Se reutilizó research_pre.yaml para preparar una copia local ignorada:
`outputs/validation/stage4-real-preflight-20261210T204841Z/pilot.yaml`.
Contiene el proyecto indicado y rutas absolutas, con nuevos destinos de salida y
caché; no sobrescribe experimentos anteriores. La ruta de catálogo heredada
todavía no existe y debe sustituirse por una entrada real verificada.

| Parámetro | Valor preparado |
| --- | --- |
| Eventos / horizonte | 1 / 0 h |
| Ventana / política | 30 días previos / acquisition_proxy |
| Parche | 64 x 64, 30 m, EPSG:32632 |
| Centro | Primera detección FIRMS del snapshot |
| Sensores / productos | Landsat 8/9, L2 y TOA |
| Límites | 20 escenas por consulta, 100 intentos del proveedor |
| Descarga / workers | Directa / 1 |

No hay criterio de selección **aplicado** porque no hay catálogo. El criterio
propuesto, recuperación de entradas y comandos Windows/Linux están en
[STAGE4_REAL_RUNBOOK.md](STAGE4_REAL_RUNBOOK.md). No se usa un perímetro CFVA final
para definir predictores. El proxy temporal permite investigación causal
retrospectiva, no demuestra disponibilidad operacional histórica.

Evidencia local en el directorio anterior: `gee-connection.json`, logs de pruebas,
`results.json` y dry-runs históricos/Landsat. El nombre temporal usa UTC; la fecha
de este informe corresponde a America/Buenos_Aires. Son archivos ignorados, no
datasets ni credenciales versionados.

## Estado por verificación solicitada

| Verificación | Resultado |
| --- | --- |
| Autenticación/conexión EE | Aprobada: 1; advertencia de modo restringido |
| Esquema, FKs, CRS y procedencia del catálogo real | No evaluables: archivos ausentes |
| Inventario, selección y auditoría temporal real | No ejecutados |
| Descarga, preprocess, features, visualize y validate reales | No ejecutados |
| SR/TOA, LST/BT, QA, saturación, cobertura por banda | No evaluados sobre imágenes reales |
| Alineación, affine, interpolación y coincidencia FIRMS | No evaluadas sobre imágenes reales |
| Índices y contraste numérico independiente | Procedimiento preparado; muestra real pendiente |
| Gráficos RGB/SWIR/índices/QA/temperaturas/anomalías | Ninguno generado con datos reales |
| Histograma térmico y cronología gráfica | Pendientes; no cubiertos solo por sequence.csv |
| Multievento (hasta 5) | No iniciado: exige aprobar primero el piloto |
| Turing / Linux | Procedimiento preparado; no ejecutado, sin acceso SSH asumido |

No se informan coberturas, tiempos satelitales, bytes de imágenes ni llamadas
Landsat como si se hubieran medido. Son **no disponibles**, no ceros de cobertura.
El contador del proveedor se reinicia con cada instancia; el runbook conserva
la instancia entre etapas y explica reanudación/remanente. La prueba de conexión
no pasó por ese contador y no se afirma una cifra de peticiones HTTP internas.

## Fuentes científicas consultadas

Se revisaron las páginas oficiales de
[LC08 L2](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2),
[LC09 TOA](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_TOA)
y [remuestreo](https://developers.google.com/earth-engine/guides/resample).
El runbook registra las conversiones y controles para contrastar la muestra
real. No confundir LST, temperatura de brillo, FRP y temperatura de llama;
el remuestreo térmico tampoco crea observaciones independientes a 30 m.

## Software y pruebas ejecutadas

No se identificaron errores de ejecución satelital porque no se llegó a consultar
imágenes. No se modificó código científico ni se añadieron pruebas redundantes
para los cambios documentales. Se corrigió la guía Turing para comenzar con
inventario en lugar de procesamiento completo sin inspección.

| Comando | Resultado real |
| --- | --- |
| `.venv/Scripts/python.exe -m pytest -q tests -k landsat` | 42 passed, 204 deselected, 83 warnings; 45.38 s |
| `.venv/Scripts/python.exe -m pytest -q -ra` | 243 passed, 3 skipped, 281 warnings; 37.13 s |
| `.venv/Scripts/python.exe -m ruff check src tests scripts` | All checks passed |
| `.venv/Scripts/python.exe -m pip check` | No broken requirements found |
| `git diff --check` | Aprobado |
| Landsat research_pre `all --dry-run` | Aprobado; sin operaciones remotas |
| Histórico julio 2024 `all --dry-run` | Aprobado; sin adquisición |

Los skips son dos casos CFVA y la regresión ST-DBSCAN de julio por datos ausentes.
Las advertencias incluyen deprecaciones NumPy/pandas y multiplicación affine.
Las pruebas usan fixtures; no son evidencia satelital real. Todos los comandos
de verificación devolvieron código 0 y los logs anteriores se conservaron.

## Commits, límites y continuación

- `faa4873`: procedimiento acotado Windows/Turing, presupuesto y controles científicos.
- El commit de este informe y los enlaces README/ROADMAP se identifica mediante
  `git log -1 --format=oneline -- docs/STAGE4_REAL_VALIDATION_REPORT.md`.

No se hizo push. No se descargaron datasets masivos, entrenaron modelos,
implementaron otras modalidades ni exportaron datos a GCS.

Bloqueo principal: falta catálogo real y sus entradas originales en el ámbito
local inspeccionado. La clave FIRMS tampoco está en el entorno del proceso, por
lo que no se puede adquirir ese origen mediante la configuración actual.
La restricción de cuota GEE es una limitación adicional, no una justificación
para activar facturación ni afirmar que las consultas fallarían necesariamente.

Al localizar el catálogo, auditar procedencia, relaciones y tiempos; fijar evento
piloto, ejecutar y revisar cada etapa, contrastar píxeles y completar gráficos.
Solo entonces ampliar hasta cinco eventos. La aceptación científica de etapa 4
sigue pendiente y este informe debe actualizarse con evidencia real antes del cierre.
