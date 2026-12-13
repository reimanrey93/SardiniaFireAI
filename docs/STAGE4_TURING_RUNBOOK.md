# Landsat en Turing: preparación para una ejecución posterior

Estos comandos **no se ejecutaron en Turing**. No constituyen una validación de
Linux ni una autorización de procesamiento masivo en esta sesión. Usar el commit
del [informe real](STAGE4_REAL_VALIDATION_REPORT.md), un entorno Linux instalado
según [TURING_SETUP.md](TURING_SETUP.md) y autenticación existente del operador.
No copiar `.venv` de Windows ni credenciales al repositorio.

## Transferencia e integridad

Transferir el catálogo real con sus manifiestos y, si se desea reutilizar las
descargas del piloto, las entradas completas de caché: `raw.npz`, `request.json`
y `manifest.json`. Los identificadores de caché no dependen de su ruta absoluta.
Conservar tamaños y SHA-256 de origen y compararlos en destino. No trasladar los
manifiestos de etapas Windows como si fueran etapas Linux reanudables: las rutas
de configuración y las firmas de entrada cambian. Usar un destino Linux nuevo
para las etapas; la caché compatible sí se reutiliza y verifica antes de fetch.

Desde la raíz del checkout Linux:

```bash
python -m pip check
python -m pytest -q -ra
python -m ruff check src tests scripts
export S4_CATALOG='/ruta/real/catalog'
export S4_CACHE='/ruta/real/landsat_cache'
python - <<'PY'
import os
from pathlib import Path
from scripts.evaluation.recover_landsat_real import verify_stage
print('catalog:', verify_stage(os.environ['S4_CATALOG']))
for folder in sorted(Path(os.environ['S4_CACHE']).iterdir()):
    if folder.is_dir() and not folder.name.startswith('.'):
        print(folder.name, verify_stage(folder))
PY
```

## Configuración explícita del lote futuro

Definir las siguientes variables con rutas y límites revisados por el operador.
No usar un límite de peticiones ilimitado. El presupuesto cuenta intentos del
adaptador, incluida inicialización y reintentos, no paquetes HTTP internos.

```bash
export S4_OUTPUT='/ruta/real/landsat-nueva-ejecucion'
export S4_CONFIG='/ruta/real/landsat-lote.yaml'
export S4_LEDGER='/ruta/real/landsat-lote-budget.json'
export S4_LOG='/ruta/real/landsat-lote.log'
# Definir S4_LIMIT_EVENTS y S4_MAX_REQUESTS con enteros positivos revisados.
# Definir GEE_PROJECT mediante la configuración autorizada del servidor.
python - <<'PY'
import os
from pathlib import Path
import yaml
from sardinia_fire.landsat.config import load_config, validate
c = load_config('configs/landsat/research_pre.yaml')
c.update(limit_events=int(os.environ['S4_LIMIT_EVENTS']), workers=1)
c['paths'] = {k: str(Path(os.environ[v]).resolve()) for k, v in {
    'catalog': 'S4_CATALOG', 'cache': 'S4_CACHE', 'output': 'S4_OUTPUT'
}.items()}
c['provider']['max_requests'] = int(os.environ['S4_MAX_REQUESTS'])
assert c['provider']['max_requests'] > 0
validate(c)
with Path(os.environ['S4_CONFIG']).open('x', encoding='utf-8') as f:
    yaml.safe_dump(c, f, sort_keys=False)
PY
python -m sardinia_fire.landsat.cli inventory --config "$S4_CONFIG" --dry-run
df -h "$S4_CACHE"
du -sh "$S4_CACHE" "$S4_CATALOG"
```

`limit_events` toma los primeros eventos cronológicos del catálogo, sin filtrar
por disponibilidad Landsat. Registrar también los eventos sin escena utilizable.
Mantener `acquisition_proxy`: cambiar a `verified` exige fechas de publicación
histórica verificadas y es otro experimento. La selección sigue siendo independiente
por modalidad, con la grilla y los umbrales del YAML.

## Ejecución posterior y reanudación acotadas

Ejecutar solo después de revisar el plan, espacio, cuota y resultados del piloto
Linux. Usar un proveedor compartido y un contador persistente para todo el lote:

```bash
nohup python -u - "$S4_CONFIG" "$S4_LEDGER" > "$S4_LOG" 2>&1 <<'PY' &
import json, sys, time
from pathlib import Path
from sardinia_fire.landsat.cli import COMMANDS, execute, make_provider
from sardinia_fire.landsat.config import load_config
config = load_config(sys.argv[1])
ledger = Path(sys.argv[2])
provider = make_provider(config)
provider.budget.count = json.loads(ledger.read_text())['attempts'] if ledger.exists() else 0
for stage in COMMANDS:
    began = time.perf_counter()
    try:
        execute(stage, config, provider=provider, resume=True)
        print(stage, 'passed', time.perf_counter() - began, flush=True)
    finally:
        temporary = ledger.with_suffix('.tmp')
        temporary.write_text(json.dumps({'attempts': provider.budget.count,
                                        'maximum': provider.budget.maximum}))
        temporary.replace(ledger)
PY
job_pid=$!
printf '%s\n' "$job_pid" > "$S4_LOG.pid"
tail -f "$S4_LOG"
```

No ejecutar dos procesos sobre el mismo destino o ledger. Una excepción detiene
el lote; no usar bucles de relanzamiento ilimitados. Antes de reanudar conservar
logs y revisar la causa. Si cambia código, configuración o entradas, `--resume`
rechaza firmas incompatibles; no sortearlo con `--overwrite` generalizado.

La validación técnica abre GeoTIFF/Parquet y verifica hashes; la aceptación
científica requiere además la auditoría independiente y revisión de cobertura.
`scripts/evaluation/validate_landsat_real.py` está acotado al piloto de 64×64,
30 m, EPSG:32632. Mantener ese perfil para el smoke de Turing. Si se cambia la
grilla, adaptar y probar la auditoría antes del lote. No iniciar Sentinel-2,
entrenamiento ni etapas posteriores con estos comandos.
