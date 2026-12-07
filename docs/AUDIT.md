# Auditoría del repositorio — etapa 1

Fecha: 2026-12-06 (America/Buenos_Aires). Base inspeccionada: `8b504b1`.
Este informe conserva el estado inicial. La resolución posterior de los errores
de entorno se documenta en [ENVIRONMENT.md](ENVIRONMENT.md); no reemplaza los
hallazgos científicos ni convierte las capacidades planificadas en implementadas.
Estado inicial de Git: limpio. Alcance: inspección, pruebas disponibles y planificación;
sin descargas de datasets, entrenamiento, cambios funcionales ni push.

## Dictamen

Existe una base reutilizable de reconstrucción y evaluación retrospectiva FIRMS/CFVA.
La ampliación no requiere reescribirla, pero sí separar sus funciones de los scripts
de experimentos de 2024 y formalizar la identidad y disponibilidad temporal de los datos.
No existe todavía una plataforma multimodal ni un pipeline de predicción temprana
validado de extremo a extremo. Los resultados científicos del README no se pudieron
recalcular en este checkout.

## Evidencia y estado inicial de ejecución

Se inspeccionaron la estructura completa, los cinco YAML, dependencias, módulos,
scripts de preparación/evaluación/ML, pruebas, README actual y anterior, y notebook.
Se analizaron sintácticamente los 98 archivos Python de `src`, `scripts` y `tests`
con `ast.parse`: todos válidos. Esto no comprueba imports ni comportamiento.

| Comprobación | Resultado observado |
| --- | --- |
| `python --version` / `python -m pytest -q` | El alias de Windows no encuentra Python; no inicia pytest |
| `py -0p` | Intérprete disponible: Python 3.12 |
| `py -3.12 -m pytest -q -ra` | **23 errores durante colección**, 7,58 s; no se ejecutaron tests |
| `py -3.12 -m ruff check src tests scripts` | No ejecutado por ausencia del módulo `ruff` |
| Inventario de entorno | Python 3.12.10, pytest 9.2.0; pandas 3.1.2 instalado, fuera de `pandas>=2.1,<3` |
| Imports durante pytest | Faltan `geopandas`, `torch` y la instalación de `sardinia_fire`; Windows bloquea la DLL `pandas._libs.window.aggregations` mediante Control de aplicaciones |
| Datos y salidas locales | No existen directorios `data/` ni `outputs/` al comenzar |

El fallo de colección caracteriza este entorno, no demuestra 23 defectos del código.
No se modificó el Python global ni la política de Control de aplicaciones. La próxima
etapa debe preparar un entorno aislado autorizado y compatible; si persiste el bloqueo
de binarios, resolverlo con la administración del equipo o usar Turing. No eludirlo.
No se afirma que la suite pase ni que Ruff esté limpio.

Los **139 tests passed** del README son un registro anterior no reproducido aquí.
Hay 23 módulos de pruebas; dos tests CFVA y uno de regresión de julio tienen `skip`
cuando faltan sus archivos reales. No deben confundirse esos skips previstos con
el resultado de esta ejecución, que se detuvo durante colección.

## Inventario y reutilización

| Componente real | Estado por inspección | Acción para 2.0 |
| --- | --- | --- |
| `ingestion/firms.py`, `history.py`, `historical_download.py` | Cuatro productos, clave por entorno, ventanas de hasta cinco días, descarga mensual por año/mes, caché CSV, deduplicación y Parquet | Reutilizar; agregar manifiestos, disponibilidad por producto/fecha, reintentos y orquestación multianual |
| `preprocessing/firms.py` | UTC, coordenadas, producto/satélite, FRP, atributos originales, hash de detección | Reutilizar; contrato explícito de resolución/unidades y validación de fuente |
| `ingestion/cfva.py`, `cfva_catalog.py` | WFS paginado; esquemas 2019–2025; ID `año:source_id`; reparación geométrica y calidad temporal | Reutilizar; probar red con fixtures, versionar fuente/correcciones y parametrizar ejecución |
| Scripts CFVA 04–09 | Descarga histórica, consolidación, inventario anual CFVA y referencia de áreas | Extraer funciones reutilizables; el inventario combinado FIRMS/eventos/etiquetas todavía falta |
| `preprocessing/territory.py` | Clasificación interior/costa con CRS y tolerancia | Reutilizar e integrar explícitamente en el constructor histórico |
| `clustering/st_dbscan.py`, `st_dbscan_sparse.py` | Vecindad conjunta espacial/temporal; dense y sparse; EPSG:32632 fijo | Mantener dense como referencia, sparse para producción; probar escalabilidad y límites temporales |
| `clustering/incremental.py` | Reagrupa todas las observaciones recibidas; IDs persistentes durante una ejecución; creación/fusión/división | Reutilizar lógica; persistir snapshots/linaje y agregar namespace de ejecución |
| `evaluation/event_matching.py` | Candidatos por intersección espacial y diferencia de fechas | Reutilizar; orquestar ventanas de borde y políticas de asociación versionadas |
| `reference_labels.py`, `label_quality.py`, `spatial_audit.py` | Etiquetas provisionales 1:1, exclusión de ambiguos, calidad A/B/C, eventos sin etiqueta preservados | Reutilizar; registrar motivos de exclusión y procedencia exacta del área |
| `features/*.py` | Estadísticas de FRP, espacio, tiempo y familias de sensor | Reutilizar sobre entradas causales; no contienen temperatura superficial Landsat |
| `features/early_features.py` | Recorte por horizonte desde primera detección dentro de cada `cluster_id` | Refactorizar para consumir snapshots causales; el recorte por sí solo no elimina leakage de identidad |
| `ranking/*.py` | Ranking FRP, selección de alertas y seguimiento de estados por detección | Mantener como experimentales; calibración y evaluación prospectiva separadas |
| Scripts `run_ml_*` | Ridge, RF, HGB, MLP; log1p; GroupKFold por referencia; imputación/escalado dentro del fold | Extraer registro de modelos, predicciones OOF, métricas y configuración comunes |
| `models/spatial_raster.py`, `spatial_cnn.py`, `hybrid_fire.py` | Raster FIRMS de tres canales; CNN, MLP y concatenación CNN+MLP | Conservar baseline; generalizar encoders, canales y máscaras |
| `scripts/visualization/*` | Caracterización y exportación para QGIS | Mantener; no son una API ni un dashboard |
| `utils/config.py` | YAML seguro, verifica archivo y mapping | Extender con esquemas, tipos, rangos y rutas centrales |
| `tracking/`, `visualization/` en `src` | Solo `__init__.py` | No atribuir implementación a estos namespaces |

Inventario estructural: 37 archivos Python bajo `src`, 38 scripts y 23 módulos de
tests; cinco YAML; un notebook de informe de 16 celdas. No hay CI en `.github`, CLI
instalable, paquete de dataset multimodal, servicio FastAPI ni configuración Turing.

## Brechas de reproducibilidad y riesgos prioritarios

### P0: causalidad y definición de la etiqueta

1. `early_features.py` agrupa por `cluster_id` ya suministrado. Los tests excluyen
   observaciones futuras, pero no prueban que la pertenencia al evento sea causal.
   `run_incremental.py` guarda estado final y transiciones, no todos los snapshots.
   Deben conservarse detecciones aisladas para evaluar horizonte cero sin exigir
   retrospectivamente que ya exista un cluster de tres observaciones.
2. `run_alert_lifecycle.py` calcula P50 por producto usando ruido del catálogo final.
   Es calibración retrospectiva. El replay usa adquisición como llegada, sin latencia
   de publicación; no demuestra disponibilidad operativa real.
3. `spatial_raster.py` centra en la mediana de las detecciones recibidas. Los scripts
   DL le pasan el cluster completo: válido para retrospectiva, no para predicción
   temprana sin recortar y reconstruir primero el snapshot causal.
4. `09_build_cfva_reference.py` asigna `benchmark_area_ha = calculated_area_ha`;
   `reference_labels.py` la copia a `reference_area_ha`. Se conserva `official_area_ha`,
   pero el target actual es área geométrica del perímetro oficial, no necesariamente
   el área tabular declarada. La política 2.0 debe distinguirlas y versionarse.
5. Los modelos usan GroupKFold por incendio oficial, pero no existe reserva de año
   independiente ni split temporal común. Todos los horizontes, parches y escenas
   de un mismo incendio deben pertenecer al mismo split. Fusiones/divisiones necesitan
   grupos conservadores para evitar que referencias relacionadas crucen particiones.

### P1: ejecución y generalización

6. `pyproject.toml` declara SciPy y Torch (este último en `dev`), contradiciendo la nota
   del README. `requests` se importa directamente y no se declara. `hdbscan` está
   declarado pero no aparece en los imports de los 98 archivos Python inspeccionados.
   No hay lock/constraints de entorno. Evaluar también el mínimo de GeoPandas:
   `territory.py` usa `GeoSeries.union_all()`, cuya compatibilidad con el mínimo
   declarado debe comprobarse antes de prometer instalación con cualquier versión.
7. `load_yaml` no valida esquemas. La mayoría de scripts usa rutas relativas al CWD,
   periodos fijos y constantes; varios exigen `len(df) == 56` o 121 eventos. Falta
   `SARDINIA_DATA_ROOT`. La descarga mensual sí tiene CLI año/mes y overwrite.
8. El flujo de julio tiene scripts de clustering/features/evaluación/ranking, pero no
   encadena el filtro territorial. El flujo junio–septiembre requiere archivos
   preparados previamente sin un constructor integral verificable en este checkout.
   El YAML estacional incluye `reference_start_date`/`reference_end_date`, pero
   `evaluate_events.py` abre el YAML de julio y filtra por `start_date`/`end_date`.
   Cambiar solo el nombre del archivo no implementaría las ventanas extendidas.
9. IDs de cluster e IDs incrementales son enteros locales; colisionan entre ejecuciones
   o años. El hash FIRMS incluye FRP y columnas opcionales, por lo que cambios de
   producto/esquema pueden cambiar identidad. Formalizar versiones y deduplicación.
10. La descarga mensual no consulta automáticamente disponibilidad histórica antes
    de pedir los cuatro productos. Un mes vacío no deja catálogo Parquet vacío;
    `overwrite` recompone desde CSV cacheados, no obliga a refrescar la fuente.
    Documentar estados vacío/no disponible/error y política de invalidación.
11. Dense requiere matrices cuadráticas; incremental recalcula sparse sobre todo el
    histórico en cada actualización. No inferir escalabilidad 2019–2025 desde 2024.
    Ambas implementaciones convierten timestamps a enteros suponiendo nanosegundos:
    añadir casos con distintas resoluciones temporales al probar versiones compatibles.

### P2: calidad, entrenamiento y documentación

12. Los tests cubren validaciones, particiones dense/sparse, transiciones, etiquetas,
    FRP, territorios y forward/backward de CNN/MLP. No hay pruebas de red simulada,
    integración completa desde archivos sintéticos, checkpoint/resume, GPU,
    normalización multimodal ni alineación GeoTIFF.
13. Los bucles DL actuales son CPU, epochs fijas y tensores completos; no hay
    DataLoader multimodal, AMP, early stopping, scheduler, checkpoints o TensorBoard.
    MAE/RMSE/Spearman y NDCG@10 aparecen dispersos; faltan evaluador integral,
    bootstrap agrupado reproducible, Pearson/R² y NDCG@5/@20 comunes.
14. Las listas de features, modelos y métricas se duplican. `run_ml_baselines.py`
    no usa el mismo clipping superior que comparación/ablación: conservar las
    diferencias del experimento histórico y hacer explícita la política futura.
    Los scores por ranking global son relativos a la cohorte, no predicciones en ha.
15. Predominan `print` y type hints parciales. Las políticas de sobrescritura varían
    entre scripts; algunos rechazan salida existente solo después de entrenar.
    `.gitignore` cubre datos/salidas, pero debe extenderse a nuevos directorios de
    caché, logs y checkpoints y permitir pequeñas fixtures intencionales.
16. El notebook genera tablas/gráficos desde cifras incorporadas, no recalcula los
    experimentos. `README.previous.local.md` es un archivo versionado de referencia.
    Los scripts experimentales mencionados como locales sí están en Git en esta base;
    el estado remoto no se consultó. No se verificaron métricas científicas ni servicios.

## Componentes a implementar desde cero

- Proveedor GEE, adquisición/procesamiento Landsat L2 y L1 opcional, Sentinel-2,
  ERA5-Land, DEM, AlphaEarth y adaptadores de cobertura/combustible.
- Catálogo de assets con adquisición/publicación, unidades, resolución nativa,
  transformaciones espaciales, QA, hashes y linaje; exportación GeoTIFF.
- Dataset PyTorch por evento/snapshot, máscaras de validez/disponibilidad, secuencias,
  normalización entrenada solo en train, caché y auditoría de cobertura.
- ResNet/ViT, LSTM/GRU/TCN/Transformer, fusión multimodal con encoders independientes
  y atención/gating posteriores a baselines; incertidumbre y clases por área.
- Entrenador/evaluador común, splits anuales, bootstrap agrupado, E00–E10, entorno
  Turing y demostrador FastAPI separado.

Sentinel-2 en `sources.yaml` es solo una declaración. Landsat y las demás modalidades
no están integradas. No se verificaron aún factores de escala, catálogos remotos ni
disponibilidad efectiva; esa revisión oficial corresponde a las etapas de integración.

## Cierre y limitaciones

Entregables de esta etapa: este informe, [roadmap](ROADMAP.md) y actualización puntual
del README. No se alteraron scripts, tests, experimentos ni dependencias. El roadmap
define las verificaciones necesarias antes de afirmar compatibilidad o rendimiento.
Verificación documental de cierre: 98 archivos Python analizados sin errores de
sintaxis, `pyproject.toml` parseado correctamente, seis enlaces Markdown locales
resueltos y `git diff --check` sin errores de whitespace.
La viabilidad estadística y los conteos 2019–2025 quedan **desconocidos** sin datos:
no equivalen a cero, ni se extrapolan las 56 etiquetas históricas a otros años.
El commit de cierre se identifica mediante `git log -1` y en la entrega de la etapa;
no se incrusta su propio hash en el contenido que lo genera.
