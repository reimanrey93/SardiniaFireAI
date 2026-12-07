# Landsat: etapa 4

Implementación en `src/sardinia_fire/landsat/`, reutilizando el catálogo y las
etapas atómicas existentes. No requiere entrenamiento. Las pruebas locales usan
fixtures explícitamente simuladas; el proveedor remoto todavía no está validado.

## Productos y metodología

| Producto | Bandas originales | Conversión y unidades |
| --- | --- | --- |
| LC08/LC09 Collection 2 Tier 1 L2 | SR_B2-SR_B7 | DN * 0.0000275 - 0.2, reflectancia superficial |
| L2SP | ST_B10 | DN * 0.00341802 + 149, kelvin |
| L2 auxiliar | ST_QA / ST_CDIST | * 0.01 K / * 0.01 km |
| L2 auxiliar | ST_EMIS / ST_EMSD | * 0.0001, adimensional |
| C2 Tier 1 TOA calibrado | B2-B7, B10/B11 | reflectancia TOA y temperatura de brillo en K, sin volver a escalar |

Fuentes oficiales y limitaciones en [DATA_SOURCES.md](DATA_SOURCES.md).
L2SR no contiene LST utilizable. LST, temperatura de brillo, FRP y temperatura
de llama son magnitudes diferentes. No se calcula FRP ni temperatura de llama.
Los píxeles térmicos de 100 m remuestreados a 30 m no son observaciones independientes.

QA_PIXEL excluye fill, nube dilatada, cirrus, nube, sombra y nieve; agua es opcional.
QA_RADSAT excluye oclusión de terreno y, por banda óptica, saturación cuando así se
configura. No contiene bits explícitos de saturación térmica B10/B11: esa condición
se registra como desconocida. Aerosol y ST_QA/CDIST/EMIS/EMSD se filtran con los
umbrales de `quality`. No se recortan reflectancias extremas a [0, 1].

GEE calcula máscaras por banda antes del remuestreo bilineal. QA y evidencia sin
filtrar usan vecino más cercano. El inventario evalúa calidad sobre la grilla de
descarga usando las mismas reglas locales. `evidence.tif` conserva extremos escalados
sin incorporarlos a índices ni predictores. `quality.tif` conserva las máscaras.
Las pruebas de expresiones GEE no sustituyen una comprobación contra el servicio.

Grillas métricas deterministas: EPSG:32632 por defecto, 30/100 m, 64/128/256 píxeles.
El centro procede de detecciones FIRMS del snapshot, nunca del perímetro CFVA final.
La selección óptica/térmica es independiente, con cobertura positiva incluso cuando
el umbral vale cero. Después de seleccionar se recalcula la cobertura exportada;
un parche sin ninguna modalidad válida se descarta.

índices: NDVI, NDMI, NBR, NBR2, EVI, SAVI, BSI y MNDWI. Estadísticas térmicas,
percentiles, gradientes K/m, diferencias B10-B11, anomalías respecto al anillo local,
contrastes SWIR y puntuaciones robustas son descriptores experimentales, no un
clasificador validado de fuego activo. Referencias insuficientes producen NaN.
Diferencias temporales y medianas requieren mismo sensor, producto, grilla y snapshot.
La climatología exige al menos tres años y soporte por píxel; se configura con
`mode: pre`, `strategy: climatology`. No se mezclan reflectancias SR y TOA.

## Tiempo: dos escenarios predictivos y un modo posterior separado

| Configuración | Regla | Interpretación |
| --- | --- | --- |
| `mode: pre/early`, `availability_policy: verified` | adquisición y disponibilidad verificada <= corte | predeterminado estricto; no garantiza disponibilidad de FIRMS si este usa proxy |
| `mode: pre/early`, `availability_policy: acquisition_proxy` | adquisición <= corte; se respeta disponibilidad verificada si existe | investigación retrospectiva causal, no evaluación operacional |
| `mode: retrospective` | ventanas posteriores al evento | análisis posterior separado; no predictivo |

GEE entrega `available_at: null` y `availability_verified: false` porque la fecha de
generación no demuestra cuóndo estuvo accesible el producto. Por eso el criterio
estricto normalmente no selecciona escenas GEE. No se reemplaza silenciosamente
por fecha de adquisición. `configs/landsat/research_pre.yaml` habilita el proxy
explícitamente; `retrospective.yaml` describe otro escenario, que sí permite futuro.

## Instalación y CLI

Desde la raíz del repositorio, Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[landsat,geospatial,remote-sensing,ml,visualization,dev]"
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli all --config configs/landsat/early.yaml --dry-run
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli all --config configs/landsat/research_pre.yaml --availability-policy acquisition_proxy --limit-events 1 --dry-run
```

Tras instalar, `sardinia-landsat` equivale a `python -m sardinia_fire.landsat.cli`.
Orden: `inventory`, `select`, `audit`, `download`, `preprocess`, `features`,
`visualize`, `validate`; `all` los ejecuta en secuencia. `--year` o `--start/--end`
filtran snapshots, no sustituyen las ventanas de búsqueda. Otros filtros:
`--event-id`, `--horizon`, `--sensor 8 9`, `--product L2 TOA`, `--patch-size`,
`--workers`, `--limit-events`, `--download-mode`, `--availability-policy`.
Las estrategias `latest/series/median/climatology` y el modo se eligen en YAML.
Las rutas YAML son relativas al archivo, no al directorio de ejecución.

## Prueba real limitada pendiente

En este checkout se detectó un archivo de credenciales, pero no `GEE_PROJECT`,
`provider.project` ni un catálogo real de snapshots. No se intentó autenticar
interactivamente ni se descargaron datos. Completar estos requisitos:

1. Usar un proyecto habilitado para Earth Engine y una cuenta autorizada.
2. En `configs/landsat/research_pre.yaml`, establecer `paths.catalog` en la ruta
   del catálogo real de etapa 3 (`snapshots.parquet`, `snapshot_detections.parquet`,
   `detections.parquet`). Los eventos deben corresponder a Cerdeña.
3. Ejecutar los comandos siguientes. El YAML limita un evento, horizonte cero,
   ventana previa de 30 días, parches de 64 píxeles, 20 escenas por consulta y
   100 llamadas. Cambiar a dos eventos solo después de inspeccionar el primero.

```powershell
$env:GEE_PROJECT = "ID_DEL_PROYECTO_HABILITADO"
# Solo si las credenciales existentes no funcionan:
.\.venv\Scripts\earthengine.exe authenticate
.\.venv\Scripts\python.exe -c "import ee, os; ee.Initialize(project=os.environ['GEE_PROJECT']); print(ee.Number(1).getInfo())"
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli inventory --config configs/landsat/research_pre.yaml
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli select --config configs/landsat/research_pre.yaml
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli audit --config configs/landsat/research_pre.yaml
# Revisar audit/summary.json y selection.parquet antes de descargar.
.\.venv\Scripts\python.exe -m sardinia_fire.landsat.cli all --config configs/landsat/research_pre.yaml --resume
```

El comando de conexión debe devolver 1. Revisar en la carpeta indicada por
`--dry-run`: inventario L2/TOA y LC08/LC09, fechas y cobertura, `metadata.json`,
etiquetas de bandas/unidades, CRS EPSG:32632, dimensiones 64x64, máscaras y PNG.
`validate` comprueba hashes y lectura GeoTIFF; contrastar además píxeles y escalas
con el catálogo oficial. Una ejecución con cero assets valida ausencia/censura,
no la descarga real. Registrar IDs reales y resultados antes de afirmar validación.

## Reanudación, exportaciones y límites

Salidas: `<output>/<mode>/<hash-config>/`, con manifiestos y configuración resuelta.
GeoTIFF float32, NaN nodata, compresión deflate; tablas Parquet; auditoría CSV/JSON/MD;
figuras PNG y secuencia CSV. Identificadores de assets estables y versión de proceso
`landsat-stage4-v2`. Caché NPZ con checksum, grilla, escena, generación, reglas de
calidad y versión. `--resume` verifica integridad; no acepta una caché corrupta ni
entradas alteradas. Descargas ya completadas sobreviven a una interrupción.
`--overwrite` reemplaza solo la etapa solicitada; no repara una caché corrupta.

Descarga directa NPY acotada; errores remotos sanitizados, reintentos y presupuesto.
`download_mode: batch` requiere `provider.export_bucket`, permisos GCS y
`google-cloud-storage` (`python -m pip install google-cloud-storage`). Reutiliza tareas
por nombre determinista; una tarea pendiente interrumpe con indicación de reanudar.
No se hizo una exportación GCS real. Linux/Turing y cobertura científica real
siguen pendientes. No se inició Sentinel-2 ni entrenamiento.
