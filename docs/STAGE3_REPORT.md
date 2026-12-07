# Etapa 3 — generalización histórica FIRMS/CFVA

Fecha: 2026-12-07. Base: `4099599`. Desarrollo local Windows/Python 3.12;
sin push, entrenamientos ni adquisiciones históricas masivas. Etapa 4 no iniciada.

## Implementación y decisiones

- FIRMS: intervalos inclusivos, año/mes CLI, productos seleccionables, consulta
  de disponibilidad, caché diaria validada, reintentos, control de cuota compartida,
  UTC, deduplicación por fingerprint, procedencia y filtro territorial explícito.
- CFVA: consolidación multianual reutilizando el formato existente, geometría
  original/reparada, áreas oficiales y geométricas separadas, unidades verificadas,
  IDs duplicados, fechas inconsistentes, faltantes y superposiciones sin descartes
  silenciosos. Fechas desconocidas o inconsistentes de los años pedidos se
  conservan para auditoría; fechas verificadas fuera del subperíodo se filtran.
- ST-DBSCAN: mismos parámetros baseline (1500 m, 24 h, min_samples=3), dense/sparse,
  orden determinista y hash de miembros. Las particiones se separan únicamente
  por huecos temporales estrictamente mayores que epsilon. No hay corte mensual
  ni anual, por lo que no hacen falta halos ni fusiones heurísticas entre meses:
  cualquier evento que atraviese esos límites se procesa íntegramente en su tramo.
  No se unen resultados de ejecuciones independientes que hayan recortado el evento;
  para ello se debe ejecutar el período conjunto.
- Replay prioritario: llegada según disponibilidad, identidades provisionales,
  confirmación, fusiones, retiros y cambios de estado, snapshots 0/6/12/24/48 h,
  miembros exactos, ROI observada y metadatos para futuras consultas.
- Matching: grafo completo de candidatas, relaciones uno/uno, uno/muchos,
  muchos/uno y muchos/muchos; etiqueta oficial solo para asociación mutua única
  con fracción mínima y referencia sin alertas de calidad. El resto queda para
  revisión. Ausencia de correspondencia no significa negativo.
- Características: FRP y evolución, tiempos, dispersión y extensión observada,
  vecinos próximos, densidad, plataformas, distribución y brillo separado por
  producto/banda. No se confunde suma de FRP en MW con energía.
- Catálogo: tablas independientes, claves/FKs verificadas, controles temporales,
  GeoParquet/Parquet, inventario QA y contratos para nuevas modalidades.
- CLI: nueve etapas independientes y orquestación `all`, dry-run sin red,
  protección por defecto, directorios atómicos y resume verificado por hashes.
- Auditoría: CSV/Markdown y figura temporal/espacial/superficie; inventarios por
  año/sensor/evento/horizonte, candidatos, etiquetas, cobertura por tamaño,
  faltantes, bytes y tiempos reales de procesamiento.

## Comandos

Todos comparten `--config configs/historical.yaml`, fechas inclusivas UTC,
`--year [--month]`, `--root`, `--dry-run`, `--resume` y `--overwrite`.

| Comando `sardinia-history` | Entradas |
| --- | --- |
| acquire | Disponibilidad NASA, productos, clave de entorno |
| consolidate-firms | CSV diarios y límite de Cerdeña |
| consolidate-cfva | GeoParquet CFVA normalizados anuales |
| retrospective | Detecciones normalizadas |
| incremental | Detecciones y parámetros causales |
| match | Eventos retrospectivos y CFVA |
| features | Snapshots, miembros y detecciones |
| catalog | Tablas de todas las etapas anteriores |
| audit | Catálogo maestro y tiempos |
| all | Ejecuta las nueve etapas en orden |

Alternativa sin reinstalar el entry point:
`python -m sardinia_fire.historical_cli <comando> ...`.
No hay dependencias adicionales: se usan los extras geospatial, remote-sensing,
ml y visualization ya definidos, además de dev para pruebas.

## Validación

Línea base ejecutada antes de editar: **182 passed, 3 skipped**. Las omisiones
corresponden a dos verificaciones CFVA y una regresión julio 2024 sin datos locales.
Se agregaron pruebas pequeñas de disponibilidad, cuota, caché/reintento, multiaño,
UTC, deduplicación, áreas/geometrías, límites mensuales/anuales, identidad,
fusiones, causalidad y llegadas tardías, matching ambiguo, características,
integridad, interrupción y pipeline completo, incluidos datasets vacíos.

La prueba de configuraciones heredadas excluye ahora el nuevo `historical.yaml`:
sigue exigiendo y leyendo los mismos cinco YAML históricos. No se cambiaron esos
archivos ni las expectativas científicas de los experimentos anteriores.

Validación final: **201 passed, 3 skipped, 0 fallos**, 11.94 s; 198 avisos de
deprecación del entorno. `python -m pytest -q -ra --disable-warnings` (esta opción
abrevia el resumen, no convierte advertencias en omisiones). `python -m ruff check
src tests scripts`: **All checks passed**. `python -m pip check`: **No broken
requirements found**. Dry-run de las nueve etapas con julio de 2024 completado,
sin red ni escritura de resultados. La suite incluye ejecución completa sintética
con datos y vacía, reanudación y generación de gráficos.

## Evaluación computacional reproducible

```powershell
.\.venv\Scripts\python.exe scripts/evaluation/benchmark_historical.py --output docs/validation/stage3-synthetic-compute.json
```

600 detecciones **sintéticas**, semilla 42, 12 tramos de 50 observaciones. Resultado
guardado en [JSON](validation/stage3-synthetic-compute.json): particiones idénticas
global sparse / sparse por tramos / dense por tramos. En esta ejecución, tiempos
aproximados 0.437 / 0.268 / 0.148 s; picos trazados Python 2.90 / 0.47 / 0.41 MB.
`tracemalloc` no es RSS total ni incluye todas las asignaciones nativas. Estas
medidas no son resultados científicos ni justifican extrapolar a siete años.

## Límites pendientes

- No hay validación histórica real, disponibilidad real consultada, descarga de
  CFVA/FIRMS ni estadística científica del período. Deben aportarse datos y límite
  territorial antes de ejecutar las etapas correspondientes.
- Consolidación, catálogo y replay aún cargan tablas/prefijos en memoria. Los
  tramos seguros reducen matrices de vecinos, pero un período continuo puede ser
  grande; dense tiene costo cuadrático. No hay motor out-of-core ni checkpoint
  interno del replay. Resume reusa etapas completas y rehace las interrumpidas.
- El límite externo de un período puede censurar eventos; hay que incluir contexto
  o procesar un período conjunto para estudiar incendios que lo atraviesen.
- Sin tiempo real de publicación, adquisición es un proxy expresamente marcado;
  SP no representa necesariamente disponibilidad operativa histórica.
- Correcciones de fuentes cambian hashes e identidades de catálogo. No se hacen
  migraciones automáticas de resultados. No se admite escritura concurrente al
  mismo directorio de ejecución.
- Los grados del grafo y flags de superposición/reparación hacen conservador el
  etiquetado. Umbrales, tolerancia costera y ROI requieren evaluación científica.
- Hay avisos de deprecación pandas/NumPy del entorno; no se ocultan con filtros
  persistentes. Linux/Turing y datos reales quedan sin ejecución local.

## Archivos y commits

Módulos nuevos: `ingestion/historical.py`, `ingestion/cfva_history.py`,
`clustering/historical.py`, `clustering/causal.py`, `evaluation/historical.py`,
`features/historical.py`, `catalog.py`, `historical_cli.py`, `historical_audit.py`.
Configuración `configs/historical.yaml`; entry point en `pyproject.toml`;
benchmark `scripts/evaluation/benchmark_historical.py` y su JSON.

Pruebas nuevas: `test_historical_acquisition`, `test_cfva_history`,
`test_historical_clustering`, `test_causal_history`, `test_historical_matching`,
`test_snapshot_features`, `test_catalog`, `test_historical_pipeline`.
Adaptación de inventario YAML en `test_settings.py`.
Documentación: README, ROADMAP, DATA_SOURCES, DATASET_SCHEMA, DATA_LEAKAGE,
TURING_SETUP y este informe.

Commits progresivos previos al cierre:
`1cc866f` FIRMS; `f78a2e2` CFVA; `64ab1e1` ST-DBSCAN; `78c05b9` replay causal;
`db3f66c` asociaciones; `a769147` características; `1ffa0d0` catálogo.
El commit de cierre incluye CLI, auditoría, documentación y correcciones de
integración. Su hash se comunica en la entrega (no puede contener su propio hash).
