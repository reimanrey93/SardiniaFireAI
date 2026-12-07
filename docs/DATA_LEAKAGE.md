# Prevención de información futura

La etapa 3 separa identidad retrospectiva (`event_id`) de identidad operacional
(`operational_event_id`). Las primeras sirven para evaluación y asociación CFVA;
el replay no consulta esas columnas y reconstruye cada prefijo disponible.

1. Cada observación tiene adquisición UTC. Si existe `available_at`, ese tiempo
   gobierna el replay, incluso cuando una observación antigua llega tarde.
   Ausencias se sustituyen por adquisición y se marca `availability_proxy`.
   Los productos SP pueden haberse publicado mucho después: este proxy **no**
   demuestra capacidad operativa histórica en tiempo real.
2. Las llegadas simultáneas se procesan juntas y se ordenan por ID. Cada observación
   de ruido puede originar una identidad provisional; al confirmarse un cluster,
   sus identidades se reconcilian conservando la más antigua, con desempate por ID.
3. Los horizontes 0/6/12/24/48 h parten de la creación operacional, que coincide
   con la primera detección disponible de esa identidad. Una identidad absorbida
   deja de emitir snapshots; el linaje registra fusión y retiro. No se rellenan
   retrospectivamente snapshots faltantes con identidades finales.
4. Los snapshots guardan miembros exactos. Las características se construyen
   mediante una lista explícita de variables permitidas, comprobando adquisición
   y disponibilidad contra el corte. Etiquetas, perímetros y áreas CFVA no se leen.
5. ROI = envolvente del casco convexo observado + buffer configurable en UTM 32N;
   coordenadas y búsqueda `[corte - search_days, corte]` proceden exclusivamente
   del snapshot. No hay consulta de imágenes en esta etapa. En etapa 4 también
   deberá validarse la disponibilidad histórica de cada imagen y producto derivado.
6. Las asociaciones conservan alternativas y ambigüedad. No se convierten eventos
   sin correspondencia en negativos. Los targets viven en `labels`, separados de
   `features`. La relación con identidades retrospectivas puede reconstruirse
   mediante IDs de detección exclusivamente para evaluación.

Pruebas `test_causal_history.py`: comparación exacta de snapshots y membresías
anteriores al agregar observaciones futuras, llegadas tardías, fusiones y rechazo
de disponibilidad anterior a adquisición. `test_snapshot_features.py`: columnas
de target e identidad retrospectiva no cambian predictores; miembros futuros se
rechazan. `validate_catalog` vuelve a verificar tiempos y relaciones.

Límites: la disponibilidad real no se infiere de la fecha de descarga actual.
Una corrección posterior de una observación fuente exige una nueva ejecución
identificada, no sobrescribir la historia silenciosamente. `--resume` rechaza
cambios de configuración, código o contenidos de entrada/salida. El replay se
recalcula al extender el período y no usa todavía un estado serializado online.
Las pruebas no sustituyen una validación científica con datos históricos reales.

## Landsat: control temporal de etapa 4

`verified` es el criterio predeterminado: adquisicion y disponibilidad demostrada
hasta el corte. `acquisition_proxy` exige adquisicion hasta el corte y marca la
aproximacion; solo permite investigacion retrospectiva causal, no evaluacion
operacional. Se selecciona explicitamente por YAML o `--availability-policy`.
Una disponibilidad verificada posterior al corte se rechaza aun usando proxy.
`mode: retrospective` es otro modo: permite imagenes posteriores y guarda sus
salidas aparte. No es un predictor temprano.

La seleccion se vuelve a comprobar al descargar/preprocesar. Centros y anillos
usan solo miembros FIRMS del snapshot. CFVA/tamano final solo se unen en auditoria.
Comparaciones y composites exigen grilla/sensor/producto compatibles y tiempos
causales. Las pruebas agregan una escena futura y verifican igualdad de features
Parquet y hashes de GeoTIFF historicos; tambien prueban censura por disponibilidad.
Versiones actuales de productos historicos pueden incorporar reprocesamiento:
el proxy de adquisicion no demuestra que esos mismos pixeles existieran al corte.
