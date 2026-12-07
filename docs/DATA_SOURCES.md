# Fuentes históricas: etapa 3

La ejecución implementada usa FIRMS y archivos CFVA locales. No se descargó el
histórico 2019–2025 durante el desarrollo. No hay imágenes Landsat/Sentinel-2.

## FIRMS

Productos admitidos: `VIIRS_SNPP_SP`, `VIIRS_NOAA20_SP`, `VIIRS_NOAA21_SP`,
`MODIS_SP`. `satellite` conserva la plataforma original, incluida Terra/Aqua;
`source_product` conserva el producto y `version`, si existe, permanece intacto.
También permanecen confianza, brillo, scan/track, daynight y demás columnas originales.

La disponibilidad se consulta en
[NASA data_availability](https://firms.modaps.eosdis.nasa.gov/api/data_availability/),
con `data_id`, `min_date`, `max_date`. No se fijan fechas según lanzamiento del
satélite: un lanzamiento no demuestra disponibilidad de un producto SP.
Un producto ausente de la respuesta produce error; un día fuera de sus límites
se registra `unavailable`, nunca como cero incendios. Los límites no describen
fallas internas de cobertura, nubes ni todas las interrupciones instrumentales.

[Area API](https://firms.modaps.eosdis.nasa.gov/api/area/) permite solicitudes
de 1–5 días; esta implementación usa días individuales para compartir caché entre
meses y años. NASA documenta una cuota compartida de 5000 transacciones/10 minutos;
las solicitudes pueden tener distinto costo. Se consulta el
[estado de la clave](https://firms.modaps.eosdis.nasa.gov/content/academy/data_api/firms_api_use.html)
antes de descargar, se conserva una reserva de 50 transacciones y se espacian las
solicitudes al menos dos segundos. Al alcanzar la reserva se detiene la descarga
para reanudar después del restablecimiento; no se intenta eludir la cuota.
Las descargas usan reintentos con espera exponencial y errores sin URLs secretas.
Esta política no coordina concurrentemente otros procesos que compartan la clave.

`FIRMS_MAP_KEY` se obtiene del entorno mediante el módulo existente. Las pruebas
usan respuestas sintéticas y nunca credenciales. `--dry-run` CLI no consulta la
red: muestra el plan operativo, sin afirmar disponibilidad verificada. Para el
plan detallado offline, `download_plan` acepta una tabla de disponibilidad.
Puede configurarse `paths.availability` para usar una respuesta NASA guardada;
su vigencia es responsabilidad del operador.

CSV diarios se validan antes de publicarse mediante reemplazo atómico. Los
inventarios incluyen estado, cantidad y SHA-256. Consolidar exige un límite
territorial con CRS explícito: no se sustituye por el bounding box de la API.
La tolerancia costera predeterminada es 500 m, heredada del módulo territorial.
El límite oficial debe aportarse en `paths.boundary`; no viene incluido.

## CFVA

Se reutilizan las salidas GeoParquet del descargador existente `ingestion.cfva`
y sus normalizaciones anuales 2019–2025, incluidas correcciones documentadas.
La consolidación nueva no descarga ni inventa registros faltantes.
Entrada mínima: CRS, geometry, year, fire_date; el ID original y la superficie
pueden faltar y se señalan. Campos oficiales reconocidos: `official_area_ha`,
`totale_ha`, `ha_totale`, `ha_totali` (hectáreas).

Se retienen los registros del período solicitado y las fechas desconocidas o
inconsistentes de sus años, con `within_requested_dates` para distinguirlos.
Geometrías originales, reparación, duplicados y superposiciones
permanecen trazables. EPSG:32632 usa metros y las áreas se dividen por 10000.
No se interpreta `fire_date` como hora de ignición. Las áreas oficiales son el
target explícito; no se sustituyen automáticamente por áreas geométricas.

Las etiquetas conservadoras excluyen referencias con revisión de área, geometría
reparada, IDs problemáticos o superposición. Esto puede excluir incendios reales:
es una decisión de calidad pendiente de revisión científica, no una verdad negativa.

## Landsat Collection 2 (etapa 4)

Proveedor GEE: `LANDSAT/LC08/C02/T1_L2`, `LANDSAT/LC09/C02/T1_L2` y sus
colecciones `T1_TOA`. Fuentes oficiales consultadas el 2026-12-07:

- [LC08 L2: bandas, factores, QA y restricciones L2SR/L2SP](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2).
- [LC08 TOA: reflectancia y temperatura de brillo calibradas](https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_TOA).
- [Remuestreo GEE: vecino mas cercano predeterminado y bilinear](https://developers.google.com/earth-engine/guides/resample).

SR: 0.0000275 y offset -0.2; ST_B10: 0.00341802 y offset 149 K.
TOA B10/B11 ya esta en K. QA_RADSAT no acredita saturacion termica.
Fecha de generacion no equivale a disponibilidad historica. Se guarda como
procedencia, sin usarla como publicacion verificada. Consulta de catalogo web
no equivale a validacion del proveedor remoto. Ver [LANDSAT.md](LANDSAT.md).
