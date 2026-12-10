# Instalación Linux y Turing

Preparación de etapa 2; **no ejecutada todavía en Turing**. No se presupone versión
de driver, CUDA, GPU, gestor de trabajos ni rutas de almacenamiento. No se inicia
entrenamiento ni descarga de datasets con los comandos siguientes.

## Entorno Conda

Desde el checkout (usar un commit concreto para reproducir una ejecución):

```bash
conda env create -f environment.yml
conda activate sardinia-fire
python --version
python -m pip --version
```

El YAML fija Python 3.12 y pip, sin SDK de teledetección ni PyTorch. Como alternativa:

```bash
conda create -n sardinia-fire python=3.12 pip=25.0.1 -c conda-forge
conda activate sardinia-fire
```

No mezclar instalaciones globales con este entorno. Las dependencias del proyecto
se instalan con pip; Conda aporta el intérprete. El YAML no es un lock binario de
Conda ni promete las mismas builds en Windows y Linux.

## Validación CPU sin GPU

```bash
python -m pip install --no-deps -c constraints/cpu-python312.txt torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -c constraints/cpu-python312.txt -e ".[geospatial,remote-sensing,ml,dl,dev,visualization]"
python -m pip check
python -m ruff check src tests scripts
python -m pytest -q -ra
```

El primer comando instala únicamente la rueda CPU (`--no-deps`); el segundo
resuelve **todas** sus dependencias desde PyPI usando el extra `dl`. No ejecutar
pruebas entre ambos pasos. `pip check` debe pasar al terminar. Esto evita exigir
al índice CPU versiones fijadas de paquetes generales que no publica.
El índice CPU evita instalar librerías CUDA para CI. Las restricciones fijan las
versiones del entorno Windows probado; la matriz CI verifica su resolución y
funcionamiento Linux. Un fallo de disponibilidad de wheels debe investigarse y
registrarse; no ocultarlo desactivando tests o quitando restricciones en silencio.

## Selección de PyTorch CUDA

Usar un entorno separado del CPU para no sustituir inadvertidamente sus binarios.
Primero inspeccionar el servidor:

```bash
nvidia-smi
python --version
# Solo si el servidor tiene un toolkit instalado:
nvcc --version
```

Registrar modelo de GPU, driver y entorno que proporciona la administración de
Turing. La versión CUDA mostrada por `nvidia-smi` no prueba qué build de PyTorch
está instalada. Elegir la rueda compatible siguiendo el
[selector oficial de PyTorch](https://pytorch.org/get-started/locally/), opciones
Linux/Pip/Python y la plataforma compatible con el servidor. Instalar **solo torch**;
torchvision/torchaudio no son necesarios para los modelos actuales.

Después de ejecutar el comando seleccionado, instalar el proyecto:

```bash
python -m pip install -c constraints/python312.txt -e ".[geospatial,remote-sensing,ml,dl,dev,visualization]"
python -m pip check
python -c "import torch; print(torch.__version__, torch.version.cuda); print(torch.cuda.is_available()); print(torch.cuda.device_count())"
```

No usar `constraints/cpu-python312.txt` para CUDA. Las restricciones comunes no fijan
Torch; si la build elegida necesita versiones distintas de sus dependencias,
resolver un archivo de restricciones específico de Turing, verificarlo y conservarlo
con los metadatos del experimento. No actualizarlo silenciosamente ni asumir que
la selección de CUDA está validada sin ejecutar el smoke test:

```bash
python -c "import torch; assert torch.cuda.is_available(); x=torch.randn(8,8,device='cuda',requires_grad=True); x.square().mean().backward(); torch.cuda.synchronize(); print(torch.cuda.get_device_name(0))"
```

Este es un cálculo sintético pequeño, no un entrenamiento. La suite actual prueba
modelos en CPU; el smoke CUDA no sustituye la futura validación de entrenamiento,
AMP o reanudación, que aún no están implementados.

## Almacenamiento externo y credenciales

Definir ubicaciones elegidas por el operador, sin rutas de un equipo particular:

```bash
# Sustituir los valores por ubicaciones existentes/autorizadas del servidor.
export SARDINIA_DATA_ROOT="$PWD/data"
export SARDINIA_OUTPUT_ROOT="$PWD/outputs"
export SARDINIA_CACHE_ROOT="$PWD/cache"
export SARDINIA_DEVICE=cpu
export SARDINIA_SEED=42
sardinia-config --config configs/project.yaml --check-device
```

Los tres valores admiten almacenamiento externo absoluto; checkpoints/logs siguen
al output root salvo overrides YAML. Para GPU: `CUDA_VISIBLE_DEVICES` selecciona
las GPUs visibles y `SARDINIA_DEVICE=cuda:0` el índice dentro de ese conjunto.
No hace falta crear todas las carpetas para validar configuración.

Las variables centrales todavía no migran las rutas hardcodeadas de los scripts
históricos; consultar [CONFIGURATION.md](CONFIGURATION.md). La migración es etapa 3.
Las pruebas no necesitan `FIRMS_MAP_KEY` ni autenticación GEE. Para solicitudes
reales, inyectar credenciales mediante el entorno del trabajo o un gestor de
secretos; `.env.example` solo documenta nombres. Nunca guardar claves en este YAML,
en scripts batch o en logs. GEE se integra en etapa 4; ver la seccion Landsat.

## Registro reproducible

Guardar junto a cada ejecución el commit, configuración resuelta, versiones y
plataforma. Ejemplo para validación CPU:

```bash
mkdir -p "$SARDINIA_OUTPUT_ROOT/validation"
git rev-parse HEAD > "$SARDINIA_OUTPUT_ROOT/validation/commit.txt"
python -m pip freeze > "$SARDINIA_OUTPUT_ROOT/validation/packages.txt"
python -m pytest -q -ra --junitxml="$SARDINIA_OUTPUT_ROOT/validation/pytest.xml"
```

Revisar que los manifiestos no contengan URLs de repositorios privados con tokens.
El registro versionado de etapa 2 usa nombres/versiones de distribuciones para
evitar rutas locales o credenciales. No afirmar resultados de entrenamiento ni
compatibilidad GPU a partir de una instalación exitosa.


## Pipeline histórico de etapa 3

Instalar los extras geospatial, remote-sensing, ml y visualization ya existentes.
Copiar `configs/historical.yaml` y adaptar sus rutas al almacenamiento de Turing;
se resuelven respecto al YAML, no al directorio de trabajo. Primero ejecutar:

```bash
python -m sardinia_fire.historical_cli all --config configs/historical.yaml --year 2024 --month 7 --dry-run
```

Aportar límite territorial y GeoParquet CFVA normalizados. Para adquisición FIRMS,
inyectar `FIRMS_MAP_KEY` por entorno sin escribirla en YAML ni logs. El comando
`all` ejecuta adquisición: delimitar siempre el período de prueba antes de usarlo.
Las etapas pueden ejecutarse separadas con `--resume`; una firma distinta requiere
otra ruta `--root` o un overwrite explícito. No ejecutar simultáneamente dos jobs
sobre la misma salida. No requiere GPU y no entrena modelos.

Usar sparse y medir RAM/tiempo antes de ampliar el período. La consolidación y el
replay conservan datos en memoria; el benchmark sintético local no valida memoria
multianual ni rendimiento en Turing. Consultar STAGE3_REPORT.md para límites y
DATA_LEAKAGE.md para disponibilidad temporal de productos SP.

## Landsat (etapa 4)

Instalar en el entorno del proyecto, sin modificar el Python global:

```bash
python -m pip install -e '.[landsat,geospatial,remote-sensing,ml,visualization,dev]'
export GEE_PROJECT='ID_DEL_PROYECTO_HABILITADO'
sardinia-landsat all --config configs/landsat/research_pre.yaml --dry-run
sardinia-landsat inventory --config configs/landsat/research_pre.yaml --resume
```

Antes de la segunda ejecucion, configurar catalogo real y credenciales GEE segun
[LANDSAT.md](LANDSAT.md). No autenticar interactivamente dentro del job. Usar rutas
YAML del servidor para catalogo, cache y output. Empezar con un evento/64 pixeles,
un worker y limites del YAML de investigacion. Ese YAML usa proxy temporal y no
acredita evaluacion operacional. GPU no necesaria. Linux/Turing no ejecutados
localmente; tampoco GCS. Para batch instalar `google-cloud-storage` y configurar
bucket, permisos y cuota. Reanudar cuando la tarea remota termine.

### Piloto real por etapas (preparado el 2026-12-10, no ejecutado en Turing)

Seguir [el procedimiento acotado](STAGE4_REAL_RUNBOOK.md): inspeccionar inventario,
selección y auditoría antes de descargar. No ejecutar `all --resume` como primera
prueba real. Para compartir el máximo de 100 intentos entre inventario y descarga,
usar el mismo proveedor en una sesión Python como se documenta allí. Varias
invocaciones CLI crean contadores independientes.

Transferir el código del commit elegido, YAML y catálogo real con manifiestos y
procedencia por el mecanismo de acceso ya autorizado al servidor. No se presupone
SSH ni se han transferido archivos en esta sesión. Excluir `.venv` de Windows y
credenciales: configurar autenticación autorizada directamente en Linux, fuera
del repositorio y antes del job. No activar facturación ni usar exportaciones GCS.

Instalar el extra `landsat` además del entorno descrito arriba y comprobar
`python -m pip check`. El piloto no requiere GPU. En una copia del YAML definir
rutas absolutas Linux para `paths.catalog`, `paths.output` y `paths.cache`,
manteniendo los límites del piloto. Las variables SARDINIA_* no sustituyen
automáticamente las rutas de este YAML. Registrar versiones, commit y SHA-256 de
cada archivo transferido, por ejemplo:

```bash
export PILOT_CONFIG='/ruta/autorizada/pilot.yaml'
export PILOT_CATALOG='/ruta/autorizada/catalog'
export PILOT_LOGS='/ruta/autorizada/logs-piloto'
mkdir -p "$PILOT_LOGS"
find "$PILOT_CATALOG" -type f -exec sha256sum {} +
python -m sardinia_fire.landsat.cli inventory --config "$PILOT_CONFIG" --dry-run
```

Comparar los hashes con el origen antes de procesar. Después de completar e
inspeccionar inventario/selección/auditoría/descarga, una etapa **local** puede
ejecutarse con nohup, conservando un log nuevo y código de salida:

```bash
stamp=$(date -u +%Y%m%dT%H%M%SZ)
export PILOT_STAGE=preprocess
nohup bash -c 'python -u -m sardinia_fire.landsat.cli "$PILOT_STAGE" --config "$PILOT_CONFIG" --resume; result=$?; printf "exit_code=%s\n" "$result"; exit "$result"' > "$PILOT_LOGS/$PILOT_STAGE-$stamp.log" 2>&1 < /dev/null &
pilot_pid=$!
printf '%s\n' "$pilot_pid" > "$PILOT_LOGS/$PILOT_STAGE-$stamp.pid"
tail -f "$PILOT_LOGS/$PILOT_STAGE-$stamp.log"
```

Salir de `tail` no detiene el job. Comprobar el código de salida en el log y los
artefactos antes de repetir el bloque con `PILOT_STAGE=features`, luego `visualize`
y finalmente `validate`. No lanzar esas etapas simultáneamente. El manifiesto
de una etapa publicada permite verificar hashes y `validate` abre los GeoTIFF;
la validación científica de píxeles sigue siendo una revisión separada.

Usar `df -h /ruta/autorizada` y `du -sh /ruta/autorizada/salidas /ruta/autorizada/cache`
antes/después. Registrar bytes, tiempo y contador remoto además de los logs.
Mantener la caché para reanudar. Si cambian entradas, configuración, código o
rutas tras transferir, no forzar la reutilización de manifiestos incompatibles:
crear otra ejecución y preservar los resultados previos. No borrar caché ni
ampliar el procesamiento automáticamente por alcanzar un límite de espacio/cuota.
