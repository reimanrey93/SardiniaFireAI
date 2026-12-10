# Validación Landsat real: procedimiento acotado

Preparado el 2026-12-10; los comandos remotos siguientes **no se han ejecutado**.
Reutiliza los pipelines existentes. No inicia entrenamiento ni procesamiento masivo.

## Recuperar el catálogo

Preferir transferir un catálogo real existente junto con `schema.json`, `run.json`,
`manifest.json` y la procedencia de sus entradas. No usar los Parquet temporales de
pytest: son fixtures. No basta con renombrar el catálogo retrospectivo antiguo.

Si hay que reconstruirlo, adaptar una copia de `configs/historical.yaml` con rutas
absolutas a CSV FIRMS diarios (`<producto>_YYYY-MM-DD.csv`), límite territorial con
CRS y GeoParquet CFVA anuales normalizados. Son requisitos distintos. Los productos
son VIIRS_SNPP_SP, VIIRS_NOAA20_SP, VIIRS_NOAA21_SP y MODIS_SP; la disponibilidad
de cada uno se comprueba en NASA. Un archivo mensual del pipeline antiguo no se
convierte en caché diaria simplemente cambiándole el nombre.

Para julio de 2024, desde PowerShell:

```powershell
$historyConfig = 'configs/historical.yaml' # copia adaptada si las entradas están fuera
$historyOutput = 'outputs/history-real-20261210' # destino nuevo
.\.venv\Scripts\python.exe -m sardinia_fire.historical_cli all --config $historyConfig --year 2024 --month 7 --root $historyOutput --dry-run
```

Solo si faltan CSV, con `FIRMS_MAP_KEY` inyectada de forma privada y después de
revisar el plan acotado, el comando de adquisición es:

```powershell
.\.venv\Scripts\python.exe -m sardinia_fire.historical_cli acquire --config $historyConfig --year 2024 --month 7 --root $historyOutput --resume
```

No se ejecutó esa descarga. Con las entradas disponibles, ejecutar en orden,
revisando cada salida y deteniéndose ante cualquier fallo:

```powershell
$stages = 'consolidate-firms','consolidate-cfva','retrospective','incremental','match','features','catalog','audit'
foreach ($stage in $stages) {
    .\.venv\Scripts\python.exe -m sardinia_fire.historical_cli $stage --config $historyConfig --year 2024 --month 7 --root $historyOutput --resume
    if ($LASTEXITCODE -ne 0) { throw "Falló la etapa $stage" }
}
```

Resultado esperado: `<historyOutput>/2024-07-01_2024-07-31/catalog/`. El comando
`catalog` requiere las tablas de las etapas anteriores, incluidas las de CFVA;
no sustituirlas por tablas inventadas. El replay de detecciones es independiente
de los perímetros, pero la publicación del catálogo completo tiene esos requisitos.
El corte mensual puede censurar eventos: elegir un incendio interior al período o
reconstruir con contexto adicional, dejando el intervalo registrado.

Antes de usarlo, revisar claves únicas/no nulas, FKs, tipos UTC, horizonte cero,
geometría/CRS, coordenadas dentro del límite de Cerdeña y hashes de archivos FIRMS
originales. `catalog` ejecuta `validate_catalog`; comprobar además procedencia
real y ubicación, que no quedan demostradas solo por pasar ese validador.
Para cada membresía, adquisición y disponibilidad efectiva deben ser <= corte.
Conservar las marcas de proxy; no usar CFVA para centro, ROI ni predictores.

## Preparar el piloto

Copiar `configs/landsat/research_pre.yaml` a una ubicación local ignorada, por
ejemplo `outputs/validation/pilot.yaml`. Al mover el YAML, convertir sus tres
rutas a absolutas: las rutas relativas se resuelven respecto al archivo YAML.
Usar catálogo real y destinos nuevos de output/cache. Mantener 1 evento, horizonte
0, pre_days=[30], 64 píxeles, 30 m, EPSG:32632, sensores 8/9, L2/TOA,
max_scenes=20, max_requests=100, un worker, direct y acquisition_proxy.

Registrar un `event_id` operacional explícito, su snapshot, coordenadas y corte.
Elegir inicialmente un evento interior al período con detecciones trazables; si
se cambia por falta de cobertura, conservar el caso excluido y el motivo. Nunca
inferir cobertura general a partir del caso seleccionado.

Con proyecto autorizado y credenciales existentes, comprobar la conexión:

```powershell
$env:GEE_PROJECT = 'ID_REAL_DEL_PROYECTO'
.\.venv\Scripts\python.exe -c "import ee, os; ee.Initialize(project=os.environ['GEE_PROJECT']); print(ee.Number(1).getInfo())"
```

Debe imprimir `1`. No autenticar de nuevo salvo que las credenciales fallen.
No copiar credenciales al repositorio ni guardar excepciones remotas sin sanear.

## Ejecución progresiva y presupuesto

`max_requests` es un contador **en memoria por proveedor**, no una cuota persistente
entre procesos. Incluye intentos y reintentos del adaptador; no mide exactamente
todas las peticiones HTTP internas del SDK. La prueba de conexión es independiente.
No afirmar que ocho invocaciones CLI separadas comparten el límite de 100.

Para mantener el mismo contador, abrir Python interactivo con `.venv/Scripts/python.exe`
y ejecutar los bloques uno a uno. El proveedor se reutiliza, sin lanzar `all`:

```python
from sardinia_fire.landsat.config import load_config
from sardinia_fire.landsat.cli import execute, make_provider, run_root
config = load_config('outputs/validation/pilot.yaml')
provider = make_provider(config)
root = run_root(config)
print(root)
execute('inventory', config, provider=provider, resume=True)
print('Intentos acumulados:', provider.budget.count)
```

Inspeccionar `inventory/scenes.parquet` y `coverage.parquet`: IDs, fechas, sensores,
productos, L2SP/L2SR y fracciones válidas. No confundir inventario vacío con descarga
validada. Luego ejecutar separadamente:

```python
execute('select', config, provider=provider, resume=True)
```

Revisar `select/selection.parquet`: candidatos, elegibilidad por modalidad, motivos
de rechazo, adquisiciones <= corte y proxy explícito. Después:

```python
execute('audit', config, provider=provider, resume=True)
```

Leer `audit/summary.json` y tablas de auditoría. Solo tras esa revisión:

```python
execute('download', config, provider=provider, resume=True)
print('Intentos acumulados:', provider.budget.count)
```

Inspeccionar descargas/caché antes de `preprocess`; ejecutar después, uno por uno,
`execute('preprocess', ...)`, `execute('features', ...)`, `execute('visualize', ...)`
y `execute('validate', ...)` con los mismos argumentos. Revisar cada resultado.
Registrar tiempo por etapa (`run.json`), contador tras cada operación remota y
bytes de salida y caché. Guardar esos contadores fuera de los directorios con
manifiesto para no modificar evidencia publicada.

Al reiniciar el intérprete se pierde el contador: registrar el consumo previo y
asignar el remanente a `provider.budget.maximum` antes de otra operación remota.
Si se perdió el consumo tras una interrupción, no asumir cero ni afirmar que se
conservó el presupuesto. No editar `config` entre etapas: cambia la firma/ruta.
Los hashes permiten reusar etapas completas y caché válida; no ejecutar jobs
concurrentes sobre la misma salida ni usar `--overwrite` para ocultar divergencias.

## Contraste científico pendiente sobre píxeles reales

Consultar [LC08 L2](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2),
[LC09 TOA](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_TOA)
y [remuestreo GEE](https://developers.google.com/earth-engine/guides/resample)
(revisados el 2026-12-10). SR usa DN*0.0000275-0.2; ST usa DN*0.00341802+149 K;
TOA B10/B11 ya está calibrada en K. L2SR tiene bandas ST vacías.
El remuestreo predeterminado GEE es vecino más cercano; bilinear debe solicitarse
para continuas después de aplicar las máscaras. Eso es una especificación,
todavía no una verificación de los GeoTIFF reales de este proyecto.

Registrar muestras de píxeles válidos, enmascarados, extremos y bordes. Contrastar
datos de entrada/salida compatibles espacialmente; no comparar un DN vecino más
cercano con una salida bilineal como si fueran el mismo píxel. Examinar máscaras
QA_PIXEL, QA_RADSAT y aerosol por banda, ST_QA/CDIST/EMIS/EMSD, nodata y cobertura.
Comparar CRS, affine, resolución, dimensiones y alineación de todos los rasters.

Calcular independientemente, sin llamar a `spectral_indices`, usando reflectancias
b=blue, g=green, r=red, n=nir, s1=swir1, s2=swir2:

| Índice | Fórmula |
| --- | --- |
| NDVI | (n-r)/(n+r) |
| NDMI | (n-s1)/(n+s1) |
| NBR | (n-s2)/(n+s2) |
| NBR2 | (s1-s2)/(s1+s2) |
| EVI | 2.5*(n-r)/(n+6*r-7.5*b+1) |
| SAVI | 1.5*(n-r)/(n+r+0.5) |
| BSI | (s1+r-n-b)/(s1+r+n+b) |
| MNDWI | (g-s1)/(g+s1) |

Exigir NaN si faltan operandos o |denominador| <= 1e-12. Registrar diferencias
numéricas y tolerancia justificada por float32; no recortar extremos para pasar.
Validar anomalías contra la mediana/MAD del anillo observado y su soporte real.
Con 64x64 a 30 m, el anillo de 1500 m puede quedar truncado por el parche:
documentar su soporte, sin afirmar que representa un círculo completo.

Generar RGB/SWIR, LST/BT disponibles, NDVI/NBR/NDMI, QA, FIRMS y cobertura, con
unidades, fecha, sensor, producto y evento. El visualizador existente produce
paneles y `sequence.csv`; faltan comprobar/completar histograma térmico, cronología
gráfica y rótulo explícito del evento para esta entrega. No publicar gráficos
sintéticos en su lugar. LST, BT, FRP y temperatura de llama son magnitudes distintas.

## Ampliación y aceptación

Solo después de aprobar el piloto, elegir hasta cinco eventos en total, conservando
casos nubosos/sin cobertura y diversidad espacial. Registrar por evento escenas
disponibles/seleccionadas, cobertura óptica/térmica, válidos por banda, exclusiones,
segundos, intentos remotos y bytes. No renovar automáticamente el presupuesto al
ampliar. Cero observaciones utilizables es un resultado posible, no evidencia de
que la descarga/preprocesamiento funcionan. Turing se prepara en
[TURING_SETUP.md](TURING_SETUP.md); los resultados viven en
[STAGE4_REAL_VALIDATION_REPORT.md](STAGE4_REAL_VALIDATION_REPORT.md).
