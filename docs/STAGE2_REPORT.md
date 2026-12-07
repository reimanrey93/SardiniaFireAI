# Informe de entrega — etapa 2

Fecha: 2026-12-06. Base solicitada y verificada: `41b17bf`.
Estado: **implementada y validada localmente en Windows; validación Linux/Conda,
Python 3.11 y CUDA pendiente**. No se declara completamente validada en Turing
ni se inició la generalización histórica o la integración Landsat.

## Entorno y comportamiento existente

Los 23 errores de colección se clasificaron individualmente en
[ENVIRONMENT.md](ENVIRONMENT.md). Se creó `.venv` aislado con Python 3.12.10 y se
instaló el proyecto editable con sus extras. pandas 2.3.3 carga la DLL que había
fallado. El bloqueo del intérprete global no se reprodujo en el intento inicial
de esta etapa; no se modificaron políticas, antivirus ni archivos del sistema.

No se detectaron fallos funcionales en las pruebas históricas. No hubo cambios en
algoritmos, resultados esperados, scripts experimentales ni los cinco YAML antiguos.
El único cambio en un módulo histórico es delegar la lectura de `FIRMS_MAP_KEY`
en el helper común, conservando recorte de espacios y el mismo error si falta.

## Cambios y decisiones

| Área | Archivos creados/modificados | Decisión |
| --- | --- | --- |
| Dependencias | `pyproject.toml`; nuevos `constraints/python312.txt`, `constraints/cpu-python312.txt` | Core + geospatial/remote-sensing/ml/dl/dev/visualization; requests explícito, GeoPandas >=1.0, HDBSCAN retirado por falta de uso; sin SDK futuros |
| Entorno registrado | Nuevos `docs/ENVIRONMENT.md`, `docs/validation/windows-python312.txt` | Versiones exactas y diagnóstico por módulo; ninguna ruta local o credencial en constraints |
| Configuración | Nuevos `configs/project.yaml`, `utils/settings.py`, `utils/check_config.py`; entrada CLI en `pyproject.toml` | Esquema v1, rutas por YAML/entorno, período/región/sensores/proceso/semilla/dispositivo, CPU por defecto; validación sin efectos de escritura/red |
| Credenciales | Nuevos `.env.example`, `utils/credentials.py`; modificados `.gitignore`, `ingestion/firms.py` | Lectura diferida por entorno, sin auto-carga de .env; convención GEE/ADC preparada, no autenticación ni SDK |
| Pruebas | Nuevos `tests/test_settings.py`, `tests/test_credentials.py` | 46 casos nuevos; no se alteraron tests anteriores |
| CI/portabilidad | Nuevos `.github/workflows/ci.yml`, `environment.yml` | Instalación no editable en CI, CPU, Windows/Linux 3.12 con constraints; Linux 3.11 con resolución compatible separada; Conda sin CUDA fijada |
| Documentación | Nuevos `docs/CONFIGURATION.md`, `docs/ARCHITECTURE.md`, `docs/TURING_SETUP.md` y este informe; modificados README, AUDIT y ROADMAP | Estado implementado/verificado/pendiente explícito, instalación y uso de almacenamiento externo |

Las rutas de módulos abreviadas en la tabla están bajo `src/sardinia_fire/`.
Las carpetas locales `.venv`, `.venv-smoke` y `outputs/validation` no se versionan.

## Verificaciones

| Verificación | Resultado |
| --- | --- |
| Suite histórica sin modificaciones | 139 casos recogidos; **136 pasan, 0 fallan, 3 omitidos** |
| Nuevos tests de configuración/credenciales | **46 pasan**, sin GPU o credenciales reales |
| Suite integrada después de configuración | 185 casos recogidos; **182 pasan, 0 fallan, 3 omitidos**, 6,38 s |
| Segundo entorno, instalación no editable y wheel CPU del índice PyTorch | **182 pasan, 0 fallan, 3 omitidos**, 27,81 s; Ruff limpio y pip check correcto; verifica localmente la secuencia de instalación usada en CI |
| Advertencias | 51 deprecaciones pandas/NumPy ya presentes; no se ocultan |
| Ruff | `python -m ruff check src tests scripts`: **All checks passed** |
| Dependencias | `python -m pip check`: **No broken requirements found** |
| Empaquetado | Wheel universal Python construida; instalada en segundo venv con solo core; CLI funciona desde otro directorio, sin Torch ni GeoPandas |
| Configuración | CLI instalada `sardinia-config --config configs/project.yaml --check-device`: CPU; YAML anteriores preservados |
| Credenciales/archivos | Tests de precedencia, ausencia de secretos en configuración resuelta y `git check-ignore` para datos/credenciales/checkpoints/caché/logs/temporales |
| CI/Conda | YAML parseado, matriz y permisos de lectura comprobados localmente; **jobs remotos no ejecutados** |
| Documentos | Enlaces locales y TOML comprobados; diff revisado |

Las tres omisiones son las originales: integridad CFVA, calidad temporal CFVA y
regresión del catálogo julio 2024. Requieren datos reales ausentes, no son tests
desactivados en esta etapa. Los JUnit locales están en
`outputs/validation/stage2.xml` y `outputs/validation/stage2-installed.xml`.

Se detectó y corrigió un problema del comando de instalación CPU: el índice
PyTorch no publica todas las versiones de dependencias generales fijadas. El flujo
final instala solo la wheel Torch desde ese índice (`--no-deps`) y resuelve luego
sus dependencias desde PyPI mediante el extra `dl`; exige `pip check` después.
No se usa `--no-deps` para ocultar un entorno final incompleto.

## Commits

- `ab22144`: separación de dependencias, constraints, diagnóstico y registro de entorno.
- `ef5f0e8`: normalización LF de los registros generados para corregir el whitespace
  detectado por Git. Commit separado, sin reescribir historia.
- `d8bd934`: configuración validada, CLI, credenciales, tests y documentación.
- El commit de CI/Turing y cierre contiene este informe; su hash se informa en la
  entrega y se puede consultar con `git log -1` tras el cierre.

No se hizo push. Ningún secreto, dataset completo, checkpoint o entorno virtual se
incluye en los commits.

## Pendientes y límites de aceptación

1. Ejecutar CI Windows/Linux y compatibilidad Python 3.11 cuando se publique el
   cambio de forma autorizada. WSL local falla con `REGDB_E_CLASSNOTREG`; no se
   instaló ni reparó como parte del trabajo.
2. Ejecutar Conda, comprobar driver/GPU en Turing y seleccionar su build Torch/CUDA.
   El entorno local probado es CPU. No se fijó una versión CUDA ficticia.
3. Reejecutar las tres regresiones con datasets reales cuando estén disponibles.
   Los resultados históricos del README no se recalcularon científicamente.
4. Revisar las deprecaciones al actualizar pandas/NumPy. No hay fallos de tests
   que justifiquen alterar ahora la semántica de los experimentos.
5. Los scripts antiguos mantienen sus rutas propias: el contrato central está
   implementado y probado, pero su migración generalizada corresponde a etapa 3.
   Configurar `SARDINIA_DATA_ROOT` no cambia mágicamente esos scripts.

Los criterios locales de instalación, colección, pruebas, Ruff, configuración y
gestión de credenciales están satisfechos. La garantía de ejecución multiplataforma
y GPU permanece pendiente de las comprobaciones externas indicadas.
