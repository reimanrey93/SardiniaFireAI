# Configuración centralizada

Implementada en etapa 2: `utils/settings.py` y `configs/project.yaml`, esquema v1.
No requiere GeoPandas, Torch, credenciales ni red para cargar/validar configuración.

```bash
python -m sardinia_fire.utils.check_config --config configs/project.yaml
python -m sardinia_fire.utils.check_config --config configs/project.yaml --check-device
# Equivalente después de instalar el proyecto:
sardinia-config --config configs/project.yaml
```

La carga valida tipos, campos desconocidos, fechas inclusivas ISO, orden del período,
bbox geográfico, productos únicos habilitados, parámetros numéricos finitos, semilla
y sintaxis de dispositivo. Los CRS se conservan como identificadores no vacíos;
su interpretación geodésica corresponde al módulo que los utilice. Los módulos
ST-DBSCAN originales siguen restringidos a EPSG:32632. El esquema no amplía todavía
esa restricción ni permite sensores sin adaptador implementado.

## Rutas y precedencia

1. `project_root` se resuelve respecto al directorio del YAML (`..` en el ejemplo).
2. `storage.data_root`, `output_root`, `cache_root` se resuelven respecto a esa raíz.
3. `checkpoint_root` y `log_root` se resuelven respecto a `output_root`.
4. Una ruta absoluta nativa reemplaza esa base. Las rutas relativas son recomendadas
   en YAML versionado; almacenamiento externo se define mediante entorno.
5. `SARDINIA_DATA_ROOT`, `SARDINIA_OUTPUT_ROOT` y `SARDINIA_CACHE_ROOT` prevalecen
   sobre YAML. Un valor vacío es error, no fallback silencioso.

El archivo YAML se localiza por el argumento `--config` (relativo al CWD o absoluto).
Una vez localizado, sus rutas son independientes del CWD. No se crean carpetas ni
se comprueba su existencia al cargar. Las rutas de otra plataforma se rechazan en
vez de crear directorios con nombres engañosos. Usar `/` en rutas relativas del YAML.
No se expanden variables arbitrarias `${...}` del YAML: las variables permitidas
se aplican explícitamente. Los defaults no dependen de rutas de Windows/Turing.

## Runtime y consumo desde Python

`SARDINIA_SEED` y `SARDINIA_DEVICE` prevalecen sobre `runtime.seed/device`.
Semilla: entero entre 0 y 2^32−1; dispositivo: `cpu`, `auto`, `cuda` o `cuda:N`.
CUDA explícito falla si falta Torch o GPU/índice; `auto` permite fallback a CPU.
`load_settings` no importa Torch ni sondea CUDA; usar `resolve_device` expresamente.

```python
from sardinia_fire.utils.settings import (
    load_settings, resolve_device, seed_random_generators,
)

settings = load_settings("configs/project.yaml")
device = resolve_device(settings.runtime.device)
seed_random_generators(settings.runtime.seed, include_torch=True)  # Solo en trabajos DL.
# Crear cada directorio al escribir su primer artefacto, no al leer configuración.
# settings.to_dict() devuelve metadatos JSON serializables, sin credenciales.
```

Las semillas se aplican antes de construir modelos; no garantizan identidad numérica
entre CPU/GPU o versiones. Seleccionar hardware no inicia entrenamiento.

## Compatibilidad y extensión

`utils/config.py:load_yaml` y los cinco YAML históricos se mantienen sin cambios.
No se reinterpretan automáticamente como esquema v1. Los experimentos originales
siguen consumiendo sus propias configuraciones/rutas y resultados; **todavía no
obedecen todos las variables `SARDINIA_*`**. Su migración explícita y generalización
se hará en etapa 3. La configuración central y sus utilidades están listas para
ser consumidas sin modificar retrospectivamente el comportamiento anterior.

Agregar nuevos proveedores/campos requiere actualizar el esquema y pruebas. Los
campos desconocidos fallan para detectar errores tipográficos. No se agrega ahora
un bloque Landsat que sugiera integración existente.

## Credenciales

`.env.example` es una plantilla sin secretos; la aplicación **no carga `.env`
automáticamente**. Exportar variables con PowerShell/bash o inyectarlas mediante
el gestor de secretos del entorno de ejecución. No incluir secretos en el YAML,
argumentos CLI, configuración resuelta ni logs.

FIRMS sigue usando `FIRMS_MAP_KEY`. `require_env_secret` centraliza su lectura
diferida y permite otros nombres de proveedor futuros; errores incluyen únicamente
el nombre de la variable, no su valor. No requiere una clave al importar el paquete.

Para GEE quedan documentados `EE_PROJECT` y, cuando corresponda,
`GOOGLE_APPLICATION_CREDENTIALS` apuntando a un archivo externo. Se preferirá la
autenticación administrada del proveedor/ADC; el SDK, autenticación e inicialización
no se implementan en etapa 2. Earth Engine requiere credenciales y un proyecto
habilitado: [guía oficial](https://developers.google.com/earth-engine/guides/auth).
`EE_PROJECT` es la convención que consumirá el futuro adaptador, no una variable
que el SDK ya lea automáticamente por este proyecto.

`.gitignore` excluye `.env*` excepto la plantilla, carpetas de credenciales/secrets,
credenciales ADC, archivos de claves, datos, outputs, caché, logs, checkpoints y
temporales. Guardar claves de nombre arbitrario **fuera del checkout**: un patrón
Git no puede reconocer cualquier secreto. El almacenamiento externo ya queda
fuera del repositorio. Los tests comprueban patrones sin crear credenciales reales.

## Validación local

46 casos nuevos verifican configuración, rutas, precedencia, errores, compatibilidad
de los cinco YAML originales, semillas, CPU/CUDA simulados, CLI y protección Git.
Suite completa al cerrar configuración: **182 passed, 3 skipped, 0 failed** (185
casos), 51 advertencias existentes. No se modificó ninguna prueba histórica.
Un fallo inicial del test nuevo de `.gitignore` reveló traducción CRLF en stdin de
Git en Windows; se corrigió el transporte del test con bytes delimitados por NUL,
manteniendo la comprobación exacta de todos los patrones.
