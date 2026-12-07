# Stage 4 delivery report

Date: 2026-12-07. Implementation and local validation complete. Real Earth Engine
validation remains pending. No push, dataset-scale acquisition, training or stage 5.

## Recovered state

Stage 3 ended at `2d31f26`. Six stage-4 commits already existed:
`e9a41b2` (provider), `1c0ca4e` (scene catalog), `28aa176` (optical QA),
`63bcb24` (thermal), `5a962c5` (grids/cache), `781b505` (features).
Pending tracked edits extended these modules; CLI, pipeline, reporting, YAMLs and
integration tests were untracked. The manual `write_raster` repair was present.
Git cannot attribute individual uncommitted edits to their authors; none were
reverted. Original stage-4 scope was recovered from ROADMAP, code/history and the
continuation request. No separate original stage-4 prompt was found in the repository.

The first local run reproduced 27 passing Landsat tests. `python` resolved to the
Windows Store alias, so all execution used `.venv/Scripts/python.exe`. Existing
archives `.github.rar` and `SardiniaFireAI.zip` were left untouched and untracked.

## Implemented and corrected

- Lazy bounded GEE adapter, LC08/LC09 L2 and calibrated TOA catalog, retries,
  direct NPY and resumable GCS batch path; deterministic simulated provider.
- Independent optical/thermal causal selection; strict verified availability by
  default, explicit YAML/CLI acquisition proxy, and separate post-event mode.
- Required acquisition/cutoff timestamps, verified availability timestamps and
  publication ordering checked. Zero valid coverage cannot pass a zero threshold.
- SR, LST, calibrated B10/B11 brightness temperature, independent QA/aerosol/ST
  masks and saturation flags. QA_RADSAT does not imply known thermal saturation.
- Invalid/saturated native neighbours masked before continuous bilinear resampling;
  categorical QA remains nearest. Unfiltered evidence retained separately using
  nearest. GEE inventory uses target-grid QA with the same local thresholds.
- Deterministic metric patches, alignment, atomic GeoTIFF metadata without duplicate
  arguments, post-selection coverage recomputation and empty-patch exclusion.
- Indices, thermal/SWIR statistics and experimental local anomalies, compatible
  temporal differences, median composites and historical climatology support.
- Integrity-checked cache, download interruption/reuse, quality/version-aware cache
  identities; processing version advanced to `landsat-stage4-v2`.
- CLI inventory/select/audit/download/preprocess/features/visualize/validate/all,
  bounded configurations, availability audit, Parquet/GeoTIFF/PNG and manifests.

LST, brightness temperature, FRP and flame temperature remain separate. There is
no validated active-fire classifier or new FRP/flame-temperature estimate.

## Verification

| Command (using .venv Python) | Result |
| --- | --- |
| `python -m pytest -q tests -k landsat` | 42 passed, 0 failed, 0 skipped; 204 deselected |
| `python -m pytest -q -ra` | 243 passed, 0 failed, 3 skipped; 281 warnings; 27.83 s |
| `python -m ruff check src tests scripts` | All checks passed |
| `python -m pip check` | No broken requirements found |
| `git diff --check` | Passed |
| Editable install and `sardinia-landsat ... --dry-run` | Passed, no remote actions |

The three skips are existing missing-data cases: two CFVA checks and the July 2024
ST-DBSCAN reference partition. Warnings concern temporal NumPy/pandas deprecations
and an affine multiplication deprecation; they were not suppressed to hide failures.
See [machine-readable evidence](validation/stage4-local.json). The full pytest log
is local at `outputs/validation/stage4-pytest.txt` (ignored generated output).

Regression coverage includes duplicate metadata, bad dates, zero coverage,
independent modality metadata, QA-expression parity, interpolation contamination,
extreme evidence preservation, explicit CLI proxy, cache corruption/interruption,
empty pipeline and future-scene invariance. Invariance checks compare feature tables
and GeoTIFF hashes in both `pre` and `early`, for strict and proxy policies.
Existing expected numerical results were retained; pending formatting changes do
not change assertions. The legacy-settings test excludes the new Landsat YAML
namespace while retaining its five legacy configurations and expected contents.

## Real validation and limitations

A standard Earth Engine credentials file exists. No GEE_PROJECT/provider.project
or real stage-3 catalog was configured. Its secrets were not printed. No real
connection/query/download was claimed or attempted. Numerical EE expression doubles
and synthetic end-to-end tests are not validation of the remote provider.

[LANDSAT.md](LANDSAT.md) supplies installation, exact CLI commands and a one-event,
64-pixel, 30-day smoke configuration: `configs/landsat/research_pre.yaml`. The user
must supply the real project ID and catalog path. Review actual scene IDs, scaled
values/units, dimensions/CRS, QA, features and PNG before claiming real validation.
GCS batch, Linux/Turing and scientific performance also remain unverified.

GEE product-generation time is not proof of historical publication; strict mode
normally selects no GEE scenes. Acquisition proxy permits causal retrospective
research only and cannot establish that today's reprocessed historical pixels
existed at the original cutoff. Sparse Landsat coverage and thermal resampling
limit interpretation. No stage-5 work has begun.

## Files and commits

Created: `src/sardinia_fire/landsat/{cli,pipeline,reporting}.py`, four YAML files in
`configs/landsat/`, `tests/test_landsat_pipeline.py`, `tests/test_landsat_gee_masks.py`,
`docs/LANDSAT.md`, this report and `docs/validation/stage4-local.json`.
Modified: the eight existing Landsat module files, `pyproject.toml`, five existing
Landsat test files, `tests/test_settings.py`, `README.md`, and the requested
existing guides: DATA_SOURCES, DATASET_SCHEMA, DATA_LEAKAGE, TURING_SETUP and ROADMAP
(LANDSAT is newly created).

- `0dc3dcc`: causal validation, mask-aware resampling, core/cache and regression tests.
- `211ecd7`: CLI, pipeline, reporting, configurations and integration tests.
- Documentation commit: locate with `git log -1 --format=oneline -- docs/STAGE4_REPORT.md`.

All requested stage-4 source changes are committed. The final tracked working tree
is clean; the two pre-existing archives remain untracked. No push was performed.
