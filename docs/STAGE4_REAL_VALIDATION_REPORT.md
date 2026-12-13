# Etapa 4: validación real Landsat

## Cierre técnico local — 2026-12-12

| Dimensión | Estado |
| --- | --- |
| Validación técnica en Windows | **Completada**: suite completa, regresiones nativas Windows y cinco eventos reales / 21 productos auditados |
| Aceptación científica | **Pendiente**: representatividad, cobertura y disponibilidad histórica operacional no demostradas |
| Ejecución en Turing/Linux | **Pendiente**: procedimiento preparado; no ejecutado |
| Etapa 5 | **No iniciada** |

Se revisaron los cambios pendientes con Git y los informes locales de los cinco
eventos; este cierre no requirió nuevas descargas ni consultas GEE. El inventario
individual de los 21 productos se registra más abajo. README y ROADMAP reflejan
este mismo estado; el diagnóstico del 2026-12-10 se conserva como histórico.

### Pruebas y verificaciones del cierre

Ejecutadas con `.venv/Scripts/python.exe` en Windows/Python 3.12:

| Verificación | Resultado |
| --- | --- |
| `python -m pytest -q -ra --junitxml=outputs/validation/stage4-technical-close-20261212/pytest.xml` | **273 passed, 3 skipped, 0 failed**, 289 warnings; 28.99 s |
| `python -m ruff check src tests scripts` | All checks passed |
| `python -m pip check` | No broken requirements found |
| `git diff --check` y revisión del índice antes de cada commit | Sin errores de whitespace |

Los tres skips son los dos casos CFVA que requieren datos locales y la regresión
ST-DBSCAN de julio de 2024, cuyos archivos específicos no están disponibles.
No se omitieron las pruebas nativas Windows. Las advertencias son las reportadas
por la suite, incluidas deprecaciones NumPy/pandas y operaciones affine.
Log completo y JUnit permanecen ignorados por Git en
`outputs/validation/stage4-technical-close-20261212-pytest.log` y el XML anterior.

### Cobertura de Windows y WinError 32

`tests/test_catalog.py` pasó sus 16 casos, incluidos:

- Cinco combinaciones de reintentos: WinError 32 y 5 transitorios/persistentes,
  y un error de permisos sin código Windows que no se reintenta.
- Conservación de la excepción original y del staging cuando la limpieza falla.
- Cuatro casos con handles nativos `CreateFileW`: bloqueo del directorio y de
  un descendiente, liberación transitoria y bloqueo persistente; todos ejecutados.
- Cuatro casos nuevos de sobrescritura con WinError 5/32: publicación tras un
  bloqueo transitorio o restauración del resultado y manifiesto anteriores tras
  agotar los reintentos, con reanudación posterior y sin backups residuales.

Las correcciones originales están en `e6a7a6d`, `0bbcc96` y `0e26ac8`.
Los nueve casos nuevos de `tests/test_landsat_real_audit.py` comprueban que el
auditor acepta relaciones coherentes y rechaza duplicados, assets no seleccionados,
escenas desconocidas y discrepancias de evento o tiempos antes de leer píxeles.
Son fixtures sintéticas; la evidencia satelital real está registrada por separado.

### Commits y exclusiones

- `88754e4`: controles de identidad del auditor real contra selección y catálogo.
- `026de06`: regresiones de sobrescritura Windows y de identidad del auditor.
- El commit documental de cierre se identifica con
  `git log -1 --format=oneline -- docs/STAGE4_REAL_VALIDATION_REPORT.md`.

Los commits incluyen únicamente código, pruebas y documentación textual.
No se incorporan credenciales, cachés, datos descargados, logs ni temporales.
Los archivos preexistentes `.github.rar`, `SardiniaFireAI.zip` y las tres imágenes
generadas de `docs/figures/` se conservan sin seguimiento y fuera de los commits.
No se hizo push ni se inició la etapa 5.

## Actualizacion 2026-12-12: cinco eventos auditados

La validacion tecnica real se completo para cinco eventos y 21 assets.
Los bloqueos por catalogo ausente y acceso a subdirectorios descritos en el
registro historico inferior ya no representan el estado actual.
La aceptacion cientifica de la etapa 4 sigue pendiente.

Se retomaron los artefactos existentes sobre el commit `269dfee`, con cambios
locales en el auditor para comprobar identidad de evento/snapshot/escena/grilla
y tiempos contra seleccion, metadatos y catalogo. Esa reanudacion no hizo commit
ni push; los commits del cierre tecnico posterior se registran a continuacion.

| Ejecucion | Evento | Assets auditados |
| --- | --- | ---: |
| `28e309f6152f0d07` | `op_d1beec09cca057239a55fc53` | 4 |
| `28f9a63f9d12bc87` | `op_6e40ca47d0db1c4156aac86f` | 4 |
| `9f1bddff67131bc2` | `op_e8e02a527e991374f495f93b` | 4 |
| `cb30b46c8103583d` | `op_3785759b9b37e2387a08ad29` | 5 |
| `ef57f0e79acd6c16` | `op_67b2cb6401f5f4d0caeaa11f` | 4 |

La recuperacion offline del segundo evento verifico 63 archivos por checksum,
sin solicitudes remotas. Los cuatro eventos existentes aprobaron nuevamente
la auditoria independiente. El quinto completo inventory, select, audit,
download, preprocess, features, visualize y validate; esta ultima etapa verifico
63 archivos, y la auditoria independiente posterior aprobo sus cuatro assets.

La ampliacion uso el plan guardado `expansion-plan.json`: primer, mediano y
ultimo evento cronologico de horizonte cero, excluidos los dos pilotos, sin
seleccionar por disponibilidad Landsat ni geometria CFVA. El contador persistente
de ampliacion paso de 56 a 88 de 100 intentos (32 nuevos en esta continuacion).
El contador separado del piloto permanece en 66; no deben confundirse ambos
presupuestos ni interpretarse como un conteo de paquetes HTTP. Earth Engine
advirtio que el proyecto sigue en modo restringido por cuota no comercial.

Evidencia local (ignorada por Git):

- `outputs/validation/resume-20261212-event2/recovery.json`.
- `outputs/validation/resume-20261212-audits/summary.json` y, por ejecucion,
  `independent-validation.json`, overviews, histogramas y cronologia.
- `outputs/validation/recovery-20261211/expansion-stages.jsonl` y
  `expansion-budget.json`, incluidos los registros nuevos del quinto evento.

La auditoria contrasta procedencia real, hashes, relaciones e identidad temporal,
mascaras QA, conversiones e indices contra los arrays descargados, y alineacion
espacial. No demuestra disponibilidad historica operacional: se mantiene
`acquisition_proxy`. El contraste parte de entradas ya remuestreadas; los pixeles
termicos a 30 m no son observaciones independientes a esa resolucion. Cinco
eventos no establecen representatividad anual ni validacion cientifica completa.
Un histograma sin muestras termicas genero una advertencia de leyenda vacia;
la auditoria termino correctamente y no se interpreto esa ausencia como temperatura cero.

Verificacion de esta continuacion: **48 pruebas Landsat aprobadas**, 215 casos
no seleccionados, 90 advertencias; Ruff completo aprobado. Turing/Linux,
procesamiento masivo, entrenamiento y etapa 5 siguen pendientes.
El procedimiento futuro esta en [STAGE4_TURING_RUNBOOK.md](STAGE4_TURING_RUNBOOK.md).

### Inventario de los 21 productos auditados

Identificadores de procedencia; los arrays, GeoTIFF y caches permanecen fuera de Git.
Una escena puede repetirse entre eventos; se cuentan assets por evento, no escenas unicas.

| Ejecucion | Sensor | Producto | Escena |
| --- | --- | --- | --- |
| `28e309f6152f0d07` | L8 | L2 | `LANDSAT/LC08/C02/T1_L2/LC08_192033_20240716` |
| `28e309f6152f0d07` | L8 | TOA | `LANDSAT/LC08/C02/T1_TOA/LC08_192033_20240716` |
| `28e309f6152f0d07` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_193032_20240715` |
| `28e309f6152f0d07` | L9 | TOA | `LANDSAT/LC09/C02/T1_TOA/LC09_193032_20240715` |
| `28f9a63f9d12bc87` | L8 | L2 | `LANDSAT/LC08/C02/T1_L2/LC08_192032_20240716` |
| `28f9a63f9d12bc87` | L8 | TOA | `LANDSAT/LC08/C02/T1_TOA/LC08_192032_20240716` |
| `28f9a63f9d12bc87` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_193032_20240715` |
| `28f9a63f9d12bc87` | L9 | TOA | `LANDSAT/LC09/C02/T1_TOA/LC09_193032_20240715` |
| `9f1bddff67131bc2` | L8 | L2 | `LANDSAT/LC08/C02/T1_L2/LC08_193033_20240723` |
| `9f1bddff67131bc2` | L8 | TOA | `LANDSAT/LC08/C02/T1_TOA/LC08_193033_20240723` |
| `9f1bddff67131bc2` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_193033_20240731` |
| `9f1bddff67131bc2` | L9 | TOA | `LANDSAT/LC09/C02/T1_TOA/LC09_193033_20240731` |
| `cb30b46c8103583d` | L8 | L2 | `LANDSAT/LC08/C02/T1_L2/LC08_193032_20240621` |
| `cb30b46c8103583d` | L8 | TOA | `LANDSAT/LC08/C02/T1_TOA/LC08_193032_20240621` |
| `cb30b46c8103583d` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_193032_20240613` |
| `cb30b46c8103583d` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_193032_20240629` |
| `cb30b46c8103583d` | L9 | TOA | `LANDSAT/LC09/C02/T1_TOA/LC09_193032_20240629` |
| `ef57f0e79acd6c16` | L8 | L2 | `LANDSAT/LC08/C02/T1_L2/LC08_193033_20240707` |
| `ef57f0e79acd6c16` | L8 | TOA | `LANDSAT/LC08/C02/T1_TOA/LC08_193033_20240707` |
| `ef57f0e79acd6c16` | L9 | L2 | `LANDSAT/LC09/C02/T1_L2/LC09_192033_20240622` |
| `ef57f0e79acd6c16` | L9 | TOA | `LANDSAT/LC09/C02/T1_TOA/LC09_192033_20240622` |

## Registro historico del 2026-12-10 (estado superado)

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
