# Arquitectura vigente tras etapa 2

Se conserva el paquete `src/sardinia_fire` y las interfaces de reconstrucción,
evaluación, features y modelos del experimento original. No hay un pipeline
multimodal implementado todavía.

| Capa | Implementación actual | Límite |
| --- | --- | --- |
| Configuración histórica | `utils/config.py:load_yaml`, cinco YAML originales | Los scripts conservan periodos/rutas anteriores |
| Configuración central | `utils/settings.py`, `configs/project.yaml` | Contrato v1 nuevo, consumido explícitamente; no migra automáticamente scripts |
| Inspección CLI | `sardinia-config` / `utils/check_config.py` | Valida y serializa; no descarga, crea directorios ni entrena |
| Credenciales | `utils/credentials.py` + entorno; FIRMS reutiliza helper | No incorpora secretos a settings; GEE solo tiene convención documentada |
| Runtime | Resolución CPU/CUDA y aplicación explícita de semillas | No es todavía el trainer de etapa 13 |
| Dependencias | Core y seis extras funcionales/de herramientas | SDK futuros excluidos |
| CI | `.github/workflows/ci.yml`, Windows/Linux Python 3.12; Linux 3.11 | Preparada; ejecución remota no verificada en la entrega sin push |

La separación entre `load_yaml` y `load_settings` es intencional: no reinterpretar
YAML anteriores ni modificar resultados históricos para introducir configuración.
Los consumidores nuevos reciben `ProjectSettings`; en etapa 3 se migrarán las
entradas CLI históricas con pruebas de equivalencia y parámetros explícitos.

Las rutas se resuelven en el borde de configuración; las credenciales se leen en
el momento de la solicitud; ninguna de esas operaciones descarga datos. La selección
de dispositivo y semillas también es explícita. Los imports del paquete base no
deben forzar instalación/importación de Torch o SDK remotos.

La arquitectura objetivo, contratos causales y orden de ampliación siguen en
[ROADMAP.md](ROADMAP.md); los riesgos científicos auditados en [AUDIT.md](AUDIT.md)
no se consideran resueltos por esta etapa de infraestructura.
