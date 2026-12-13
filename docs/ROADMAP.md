# Roadmap técnico SardiniaFireAI 2.0

Plan elaborado el 2026-12-06 sobre `8b504b1`. Etapa 1 completada. Etapa 2
implementada y validada localmente en Windows; CI Linux/Python 3.11, Conda y CUDA
pendientes de ejecución en sus entornos. No se declara validación multiplataforma
completa. Véanse [entorno](ENVIRONMENT.md), [configuración](CONFIGURATION.md) y
[preparación Turing](TURING_SETUP.md). Etapa 3 implementada con validación
sintética local; ver [STAGE3_REPORT.md](STAGE3_REPORT.md). Etapa 4: validación técnica
completada en Windows con cinco eventos reales y 21 productos auditados.
La aceptación científica y la ejecución en Turing/Linux siguen pendientes.
Ver [implementación](STAGE4_REPORT.md), [validación real y cierre técnico](STAGE4_REAL_VALIDATION_REPORT.md)
y [procedimiento Turing](STAGE4_TURING_RUNBOOK.md). Etapa 5 no iniciada.

Actualización 2026-12-12: catálogo y artefactos reales accesibles; los bloqueos
anteriores por ausencia de catálogo y acceso en Windows fueron superados.
Se mantiene `acquisition_proxy`: no acredita disponibilidad histórica operacional.
La advertencia de cuota no comercial/modo restringido de GEE sigue vigente.
Las propuestas posteriores siguen pendientes; los módulos de etapa 3 ya existen.
Consultar [AUDIT.md](AUDIT.md) para evidencia, riesgos y estado de pruebas.

## Arquitectura de evolución

Mantener `src/sardinia_fire` y los scripts históricos. Extraer lógica reutilizable
con adaptadores compatibles; agregar CLI configurables sin cambiar silenciosamente
la semántica de experimentos anteriores. Separar preparación de datos, entrenamiento
y demostrador. Cada ejecución tendrá configuración resuelta, commit, versiones,
semillas, manifiesto de entradas y hashes, salidas y política de overwrite.

Flujo propuesto:

```text
FIRMS + CFVA -> catálogo retrospectivo + candidatos/etiquetas
FIRMS disponible hasta t -> replay -> snapshots causales + linaje
proveedores -> assets con tiempo de adquisición y disponibilidad + QA
snapshot + assets elegibles -> dataset predictivo
catálogo final + assets antes/después -> dataset retrospectivo separado
dataset -> auditoría -> splits -> normalización train -> modelos -> evaluación
artefactos exportados -> API/demo (sin dependencia del entrenamiento)
```

Conviene agregar `datasets/`, `training/`, `cli/` y módulos de proveedores a la
estructura existente, sin crear otro paquete paralelo para todo el proyecto.
`apps/demo/` contendrá el demostrador. Los archivos grandes vivirán bajo
`SARDINIA_DATA_ROOT`; metadatos usarán rutas relativas portables.

Contratos a definir antes de adquirir imágenes:

- Evento: `event_id` global, `run_id`, membresías y linaje de fusión/división;
  referencias CFVA y política de área en tabla separada de predictores.
- Snapshot: `snapshot_id`, evento operacional, corte UTC, horizonte desde primera
  detección disponible, IDs de observaciones y centro derivado solo de ellas.
- Asset: modalidad, producto, adquisición, `available_at`, procedencia de ese tiempo,
  CRS/transform/shape, bandas, unidades, resolución nativa y de exportación,
  remuestreo, nodata/QA, versión y checksum. Desconocido no implica disponible.
- Muestra: snapshot, assets elegibles y desfases temporales, máscaras por modalidad
  y por píxel/paso, target separado, grupo de split. Identificar datos simulados.

El año final se reserva antes de seleccionar hiperparámetros, tras comprobar
integridad y cobertura sin inspeccionar rendimiento. No fijar automáticamente 2025
si su referencia o modalidades no son aptas. Documentar la elección y no reciclarlo
como validación. Cada snapshot/patch del mismo incendio comparte grupo.

## Etapas, dependencias y criterios de aceptación

Cada fila se cierra con pruebas pertinentes y un commit propio, sin push automático.
Las etapas de modelos complejos dependen de la auditoría de viabilidad (8), no solo
de que sea posible instanciar una arquitectura.

| Etapa | Implementación prevista sobre la estructura real | Verificación y condición de cierre |
| --- | --- | --- |
| **1. Auditoría** | `docs/AUDIT.md`, este roadmap y correcciones de estado en README | Inspección, intentos de pytest/Ruff y análisis sintáctico registrados; bloqueo de entorno explícito |
| **2. Dependencias/configuración** | Corregir dependencia directa `requests`; separar extras ML/DL/GEE/demo/dev; `utils/config.py`, esquemas, rutas por entorno; preparar CI Windows/Linux | Instalación aislada reproducible, imports y suite existente; Ruff con hallazgos resueltos o registrados; configuración inválida falla claramente. Resolver primero bloqueo de entorno |
| **3. FIRMS/CFVA histórico** | Reutilizar ingestion/preprocessing/clustering/evaluation; CLI años/meses/productos; catálogo anual/multianual, territorio, manifiestos, IDs globales y snapshots | Fixtures pequeñas de dos años, meses vacíos, duplicados, fallos/reanudación, productos ausentes, borde de año y asociaciones ambiguas; conservar no asociados sin etiqueta; equivalencia dense/sparse y corte causal |
| **4. Landsat** | `ingestion/landsat.py`, proveedor GEE, `preprocessing/landsat.py`; LC08/LC09 C2 T1 L2, SR_B2–B7, ST_B10/ST_QA/ST_CDIST; L1 B10/B11 opcional | Contrastar escalas/offset/unidades con documentación oficial y registrar fuentes; fixtures QA_PIXEL/QA_RADSAT, nodata y térmico ausente; índices NDVI/NDMI/NBR/NBR2/EVI/BSI, GeoTIFF alineado y round-trip geoespacial |
| **5. Sentinel-2** | Módulo independiente SR Harmonized; B2/B3/B4/B5/B8/B8A/B11/B12, SCL y probabilidad de nubes opcional; NDVI/NDMI/NBR/NBR2/NDRE/EVI | Pruebas de máscara, bandas de distinta resolución, índices/división por cero; tiempos independientes de Landsat; selección causal de escenas |
| **6. Ambiente** | ERA5-Land, DEM, AlphaEarth opcional; interfaces de cobertura/combustible | Verificar unidades/acumulaciones meteorológicas; ventanas anteriores, viento y RH derivados; DEM sintético de pendiente conocida; embeddings de 64 canales con año previo y disponibilidad efectiva; rechazar fuentes futuras |
| **7. Dataset multimodal** | `datasets/`: manifiestos Parquet, GeoTIFF, Dataset/DataLoader/collate, caché, estadísticas train; grilla inicial 30 m y patches 64/128/256 | Shapes, CRS/transform y máscaras; secuencias vacías/irregulares, padding, modalidad ausente; solo datos disponibles al corte; normalización y caché no cruzan splits; fixtures de integración completas |
| **8. Viabilidad** | Auditor CLI reutilizando inventario CFVA, calidad de etiquetas y manifiestos de assets | Informe por año/horizonte/modalidad: referencias, eventos, etiquetas, áreas, cobertura, desfases, píxeles válidos, intersecciones E00–E10 y volumen estimado; distinguir ausente/no consultado/error; decisión documentada de modelos viables |
| **9. Tabulares** | Extraer factories de `run_ml_*` a `models/tabular.py`; Ridge/RF/HGB/MLP; XGBoost/LightGBM opcionales | Smoke tests sintéticos, transformaciones por fold, log1p/inversa, política de clipping explícita, baseline FRP conservado; ningún entrenamiento extensivo local |
| **10. Espaciales** | Reutilizar CNN; entrada configurable y encoder común; ResNet18/34 y ViT pequeño solo después del baseline | Forward/backward de canales y tamaños configurables; política explícita de pesos preentrenados; máscara/nodata no se confunden con cero válido; preservar raster FIRMS histórico |
| **11. Temporales** | GRU inicial, luego LSTM/TCN/Transformer en módulos independientes; delta temporal y padding | Invariancia a valores del padding, secuencias de longitudes distintas y vacías; causalidad y orden; sin referencias posteriores al corte |
| **12. Multimodales** | Generalizar `hybrid_fire.py`: CNN+MLP primero; CNN+GRU+MLP después; encoders espacial/térmico/FIRMS/tabular/ambiental/AlphaEarth | Concatenación con máscaras primero; pruebas de modalidad ausente y gradientes; atención/gating y ResNet+Transformer+MLP se habilitan posteriormente si etapa 8 lo justifica |
| **13. Entrenamiento/evaluación** | `training/` y `evaluation/`: YAML/CLI, CPU/CUDA/AMP, early stopping, scheduler, clipping, checkpoints/resume, TensorBoard y registro | Smoke train sintético corto; reanudación incluye optimizador/scheduler/scaler/RNG/normalizador/split; métricas y bootstrap agrupado deterministas; tests CUDA condicionales, evaluación final separada |
| **14. Ablaciones** | `configs/experiments/E00`–`E10`, runner y cohortes versionadas | Validación de configuración y comparación sobre mismos eventos/splits/horizontes; cobertura total y cohorte común, semillas y presupuesto comparables; atención no habilitada por defecto |
| **15. Turing** | Perfiles CPU/GPU, entorno reproducible y CLI de descarga, catálogo, imágenes, preproceso, dataset, auditoría, train, experimentos y evaluación | Comandos documentados Windows/Linux; dry-run, rutas por entorno, selección GPU, nohup, logs independientes y resume; prueba GPU real queda pendiente hasta acceso a Turing |
| **16. Demo** | FastAPI y mapa ligero en `apps/demo`, fixtures inequívocamente demostrativas | Endpoints de eventos/detecciones/clusters/imágenes/cronología/predicciones/ranking/métricas; pruebas API; no presentar cifras sintéticas como ciencia ni acoplar entrenamiento al servidor |
| **17. Revisión** | Completar documentación, revisar compatibilidad y CI; preservar experimentos originales | Suite sintética integrada, Ruff, validación de configuraciones/documentación; informe de implementado/verificado/experimental/pendiente y trazabilidad de commits |

## Decisiones científicas que deben quedar en los contratos

- Predicción temprana: horizontes 0/6/12/24/48 h desde primera detección disponible,
  con identidad causal. Nunca seleccionar o centrar usando perímetro final. Las
  etiquetas finales solo participan como objetivos/evaluación, no como features.
- Retrospectiva: permite escenas posteriores, con manifiesto y resultados separados.
  No llamar predicción temprana a un recorte de un cluster final.
- Landsat: distinguir reflectancia, temperatura superficial, temperatura de brillo y
  FRP. Registrar resolución térmica nativa y remuestreo a la grilla; no considerar
  cada píxel remuestreado una observación térmica independiente. No inferir llama.
- Estadísticas térmicas: media/máximo/percentiles/desviación, gradientes y anomalías
  respecto a entorno o referencia temporal documentados; umbrales calibrados sin
  test, y referencia espacial/temporal registrada. Evaluar productos de fuego activo
  Landsat y SWIR con fuentes oficiales en etapa 4, sin prometer detección validada.
- ERA5-Land: temperatura, suelo, precipitación, U/V, velocidad/dirección y RH cuando
  proceda; conservar resolución/unidades y semántica de acumulaciones. Un reanálisis
  histórico no acredita por sí solo disponibilidad operativa al instante t.
- DEM: elevación, pendiente, orientación y rugosidad; AlphaEarth: 64 canales, año
  anterior y disponibilidad verificable. Año previo es necesario, no suficiente.
- Cobertura: adaptadores para Dynamic World, WorldCover, vegetación oficial y mapas
  externos de combustible; no entrenar clasificador de combustible en esta fase.
- Métricas: MAE/RMSE/R²/Pearson/Spearman, NDCG@5/@10/@20; definir relevancia, empates,
  cohortes y casos degenerados. Bootstrap por incendio con todos sus snapshots juntos.
- Incertidumbre: separar intervalos de métricas de intervalos predictivos; comenzar
  con método calibrado sobre validación independiente por grupos (p. ej., conformal),
  reportando cobertura. Clases por intervalos de área solo con etiquetas apropiadas.
- Segmentación, severidad y propagación: interfaces futuras; no entrenar propagación
  sin referencias espaciales temporales. No convertir eventos sin CFVA en negativos.

## Matriz de ablaciones prevista

| ID | Fuentes/estrategia |
| --- | --- |
| E00 | FIRMS original |
| E01 | FIRMS + meteorología |
| E02 | FIRMS + topografía |
| E03 | FIRMS + Landsat térmico |
| E04 | FIRMS + Landsat multiespectral |
| E05 | FIRMS + Landsat multiespectral y térmico |
| E06 | FIRMS + Sentinel-2 |
| E07 | FIRMS + AlphaEarth |
| E08 | Fusión completa por concatenación |
| E09 | Fusión con atención, condicionada a viabilidad |
| E10 | Fusión con modalidades faltantes y máscaras/gating |

No renombrar ni sobrescribir E1/E2/E3 de la ablación histórica de FRP. Publicar
resultados por cohorte comparable y cobertura real; una modalidad escasa puede
seleccionar incendios diferentes. No presuponer ventaja de DL.

## Documentación y disciplina de entrega

Crear progresivamente `ARCHITECTURE.md` y `DATA_LEAKAGE.md` con etapas 2–3,
`DATA_SOURCES.md` con 3–6, `DATASET_SCHEMA.md` con 7, `EXPERIMENTS.md` con 8–14 y
`TURING_SETUP.md` con 15. Actualizar este roadmap y README en cada cierre.
No crear ahora documentos que aparenten describir capacidades ya implementadas.

Por etapa registrar: archivos creados/modificados, decisiones, comandos y resultados
de pruebas, limitaciones, hash del commit y estado de Git. Usar datos sintéticos
pequeños para CI; las pruebas de proveedor real y GPU deben identificarse por separado.
No descargar datasets completos ni entrenar extensivamente en el equipo local.
Antes de cerrar la validación multiplataforma de la etapa 2 deben ejecutarse la
matriz CI y las comprobaciones de Turing en sus entornos. Este cierre se limita
a la etapa 4. La etapa 5 no está iniciada ni forma parte de esta entrega.
