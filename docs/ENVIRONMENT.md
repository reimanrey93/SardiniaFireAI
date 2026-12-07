# Entorno de desarrollo — etapa 2

Base: `41b17bf`. Validación local: Windows, Python 3.12.10, 2026-12-06.
No se modificaron la instalación global de Python, las políticas de Windows ni
las pruebas históricas. La instalación aislada editable terminó correctamente;
`pip check` no detectó dependencias incompatibles.

## Diagnóstico individual de los errores iniciales

En la auditoría hubo 23 errores de colección. La nueva ejecución del intérprete
global también produjo 23; el bloqueo de la DLL de pandas **no se reprodujo** en
ese segundo intento. No se atribuye a una intervención del agente su desaparición.
La siguiente tabla distingue el primer fallo visible de cada módulo: otros imports
faltantes pueden quedar ocultos detrás de él.

| Módulo de tests | Error de colección observado | Clasificación y resolución |
| --- | --- | --- |
| test_alert_lifecycle | Auditoría: DLL de pandas; repetición: sardinia_fire ausente | Windows/binario e instalación; pandas 2.3.3 en venv e instalación editable |
| test_cfva | geopandas ausente | Dependencia geospatial |
| test_early_features | geopandas ausente | Dependencia geospatial |
| test_event_features | geopandas ausente | Dependencia geospatial |
| test_event_matching | geopandas ausente | Dependencia geospatial |
| test_firms | sardinia_fire ausente | Instalar proyecto con pip, sin parches a sys.path |
| test_firms_history | sardinia_fire ausente | Instalación del paquete |
| test_frp_baseline | sardinia_fire ausente | Instalación del paquete |
| test_hybrid_fire | torch ausente | Dependencia dl, build CPU local |
| test_incremental | geopandas ausente | Dependencia geospatial |
| test_label_quality | sardinia_fire ausente | Instalación del paquete |
| test_preliminary_alerts | sardinia_fire ausente | Instalación del paquete |
| test_project | sardinia_fire ausente | Instalación y metadatos del paquete |
| test_reference_labels | sardinia_fire ausente | Instalación del paquete |
| test_sensor_thermal | sardinia_fire ausente | Instalación del paquete |
| test_spatial_audit | geopandas ausente | Dependencia geospatial |
| test_spatial_cnn | geopandas ausente; también requiere torch | Dependencias geospatial + dl |
| test_st_dbscan | geopandas ausente | Dependencia geospatial; clustering también requiere ml |
| test_st_dbscan_regression | geopandas ausente | Dependencia geospatial; datos reales opcionales |
| test_st_dbscan_sparse | geopandas ausente | Dependencias geospatial + ml |
| test_temporal | sardinia_fire ausente | Instalación del paquete |
| test_territory | geopandas ausente | Dependencia geospatial |
| test_thermal | geopandas ausente | Dependencia geospatial |

Además, el pandas global 3.1.2 incumplía `pandas<3`; Ruff no estaba instalado y
`python` resolvía al alias de Microsoft Store. Se usó `py -3.12` para crear `.venv`
con `include-system-site-packages = false` y después su ejecutable explícito.
La DLL `pandas._libs.window.aggregations` se importa correctamente en este entorno.
No se deshabilitó Control de aplicaciones, no se desbloquearon archivos ni se
alteró el antivirus. Esto valida la solución aislada, no la reparación del Python global.

## Grupos de dependencias

| Grupo | Instalación / contenido | Justificación |
| --- | --- | --- |
| Core | Instalación base: numpy, pandas, pyarrow, pyyaml | Tablas, Parquet y configuración |
| Geospatial | `[geospatial]`: geopandas, shapely, pyproj | Geometrías, CRS y territorio |
| Remote sensing | `[remote-sensing]`: requests | Clientes FIRMS/CFVA existentes |
| Machine learning | `[ml]`: scikit-learn, scipy | ST-DBSCAN y modelos tabulares |
| Deep learning | `[dl]`: torch | CNN/MLP existentes; CPU o CUDA según build |
| Development | `[dev]`: pytest, pytest-cov, ruff | Pruebas y análisis estático |
| Visualization | `[visualization]`: matplotlib | Gráficos del informe |

GeoPandas requiere al menos 1.0 por el uso existente de `union_all`; véase el
[changelog oficial](https://geopandas.org/en/stable/docs/changelog.html).
Se retiró HDBSCAN, sin imports en el código actual. No se agregaron GEE, rasterio,
XGBoost, LightGBM, torchvision, FastAPI ni SDK futuros. El extra `dev` contiene
herramientas: para ejecutar toda la suite también se instalan los extras funcionales.
La versión del proyecto se mantiene en 0.1.0 para preservar el contrato existente.

## Instalación Windows

Desde la raíz del checkout:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints/cpu-python312.txt -e ".[geospatial,remote-sensing,ml,dl,dev,visualization]"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\python.exe -m ruff check src tests scripts
```

No hace falta activar PowerShell ni cambiar ExecutionPolicy. El pip inicial fue
25.0.1; no se actualizó globalmente. Las versiones completas están en
[validation/windows-python312.txt](validation/windows-python312.txt).
`constraints/python312.txt` fija dependencias resueltas, sin instalar paquetes;
`constraints/cpu-python312.txt` agrega la versión CPU de PyTorch. Las restricciones
son para Python 3.12. No son un lock universal para otras versiones o plataformas,
ni contienen hashes de ruedas. La disponibilidad Linux se comprueba en CI.

## Resultado de la suite histórica

Comando: `.venv/Scripts/python.exe -m pytest -q -ra` antes de añadir tests de etapa 2.
Colección: **139 casos; 136 ejecutados y exitosos; 0 fallidos; 3 omitidos**, 53,41 s.
Las omisiones son las ya definidas por el repositorio:

- `test_cfva_reference_integrity`: falta el Parquet de referencia CFVA.
- `test_temporal_quality_flags`: falta el mismo Parquet CFVA.
- `test_july_2024_reference_partition`: falta el catálogo de julio de 2024.

No se descargaron esos datasets ni se modificaron los resultados esperados.
Se observaron 51 `DeprecationWarning` de operaciones temporales pandas/NumPy;
no se filtraron ni convirtieron en skips. Ruff sobre `src tests scripts`: **All checks
passed**. No se detectaron fallos funcionales en la suite histórica que requirieran
un commit de corrección del algoritmo.

Versiones principales: numpy 2.5.5, pandas 2.3.3, GeoPandas 1.2.1, Shapely 2.2.0,
pyproj 3.8.0, pyarrow 26.0.1, scikit-learn 1.9.1, SciPy 1.18.1, requests 2.34.2,
PyYAML 6.0.4, pytest 9.2.0, Ruff 0.17.6, PyTorch 2.15.0 (runtime `2.15.0+cpu`).
`torch.cuda.is_available()` devuelve False.

## Límites de la validación

Linux y Turing no se ejecutaron localmente: WSL devuelve
`REGDB_E_CLASSNOTREG`. No se instaló ni reparó WSL. La matriz GitHub Actions
preparada posteriormente verificará Windows/Linux sin GPU ni credenciales; no se
puede declarar verde antes de una ejecución remota. La validación científica con
datasets reales y CUDA queda pendiente. Véanse [TURING_SETUP.md](TURING_SETUP.md)
y el [informe final de etapa 2](STAGE2_REPORT.md) para instalación CI y resultados
integrados de configuración/credenciales.
