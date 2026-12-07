"""Descriptive reports from actual catalog contents, never extrapolated counts."""

import json
from pathlib import Path

import matplotlib
import pandas as pd

from sardinia_fire.catalog import read_table

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def audit(catalog, output, run_root):
    catalog, output, run_root = Path(catalog), Path(output), Path(run_root)
    output.mkdir(parents=True, exist_ok=True)
    tables = {p.stem: read_table(p) for p in catalog.glob("*.parquet")}
    detections, cfva, snapshots = (tables[n] for n in ("detections", "cfva", "snapshots"))
    associations, labels = tables["associations"], tables["labels"]
    years = pd.to_datetime(detections.acq_datetime_utc, utc=True).dt.year
    tables["detections_by_year"] = years.value_counts().sort_index().rename_axis(
        "year").reset_index(name="detections")
    tables["detections_by_sensor"] = detections.groupby(
        [years.rename("year"), "source_product", "satellite"]).size().reset_index(name="detections")
    tables["snapshots_by_horizon"] = snapshots.groupby("horizon_h").size().reset_index(
        name="snapshots")
    tables["cfva_by_year"] = cfva.groupby("year").size().reset_index(name="official_records")
    edges = tables["event_detections"]
    noise = edges.loc[edges.event_id.isna()].merge(
        detections[["detection_id", "acq_datetime_utc"]], on="detection_id")
    tables["noise_by_year"] = pd.to_datetime(noise.acq_datetime_utc, utc=True).dt.year.value_counts(
    ).sort_index().rename_axis("year").reset_index(name="noise_detections")
    events = tables["events"]
    event_years = pd.to_datetime(events.first_acquisition, utc=True).dt.year
    tables["events_by_year"] = event_years.value_counts().sort_index().rename_axis(
        "year").reset_index(name="events")
    tables["event_sensor_counts"] = edges.dropna(subset=["event_id"]).merge(
        detections[["detection_id", "source_product", "satellite"]], on="detection_id").groupby(
            ["event_id", "source_product", "satellite"]).size().reset_index(name="detections")
    size = pd.cut(cfva.official_area_ha, [0, 1, 10, 100, 1000, float("inf")],
                  labels=["0-1", "1-10", "10-100", "100-1000", ">1000"])
    coverage = pd.DataFrame({"size_ha": size,
                             "has_candidate": cfva.fire_id.isin(associations.fire_id),
                             "has_valid_label": cfva.fire_id.isin(labels.fire_id)})
    tables["coverage_by_size"] = coverage.groupby("size_ha", observed=False).agg(
        official_records=("has_candidate", "size"),
        with_candidate=("has_candidate", "sum"), with_valid_label=("has_valid_label", "sum")
    ).reset_index()
    tables["area_distribution"] = cfva[["official_area_ha", "calculated_area_ha"]].describe(
        percentiles=[.1, .5, .9, .99]).rename_axis("statistic").reset_index()
    summary = dict(detections=len(detections), events=len(events), noise=len(noise),
                   cfva_records=len(cfva), candidate_associations=len(associations),
                   high_quality_associations=int(associations.high_quality.sum()),
                   ambiguous_associations=int(associations.ambiguous.sum()),
                   events_with_valid_labels=len(labels), snapshots=len(snapshots),
                   catalog_bytes=sum(p.stat().st_size for p in catalog.rglob("*") if p.is_file()))
    tables["summary"] = pd.DataFrame(list(summary.items()), columns=["metric", "value"])
    timings = [json.loads(p.read_text(encoding="utf-8")) for p in run_root.glob("*/timing.json")
               if p.parent.name != "audit"]
    tables["processing_times"] = pd.DataFrame(timings, columns=["stage", "elapsed_seconds"])
    tables["storage"] = pd.DataFrame([dict(file=p.name, bytes=p.stat().st_size)
                                       for p in catalog.glob("*") if p.is_file()])
    reports = ["summary", "detections_by_year", "detections_by_sensor", "cfva_by_year",
               "events_by_year", "noise_by_year", "snapshots_by_horizon", "coverage_by_size",
               "area_distribution", "quality", "processing_times", "storage", "event_sensor_counts"]
    reports.append("observation_inventory")
    lines = ["# Historical catalog audit", "",
             "Counts describe only the supplied catalog, not historical completeness.",
             "Unmatched events are unknown, not confirmed negatives.", ""]
    for name in reports:
        table = tables[name]
        table.to_csv(output / f"{name}.csv", index=False)
        lines += [f"## {name}", "", "```text", table.to_string(index=False), "```", ""]
    (output / "audit.md").write_text("\n".join(lines), encoding="utf-8")
    fig, axes = plt.subplots(1, 3, figsize=(14, 4))
    temporal = tables["detections_by_year"]
    axes[0].bar(temporal.year, temporal.detections)
    axes[0].set(xlabel="Acquisition year (UTC)", ylabel="Detections")
    geo = detections.to_crs(4326)
    axes[1].scatter(geo.geometry.x, geo.geometry.y, s=2, alpha=.5)
    axes[1].set(xlabel="Longitude", ylabel="Latitude")
    axes[2].hist(cfva.official_area_ha.dropna(), bins=30)
    axes[2].set(xlabel="Official burned area (ha)", ylabel="CFVA records")
    fig.tight_layout()
    fig.savefig(output / "historical_distributions.png", dpi=150,
                metadata={"Software": "SardiniaFireAI stage 3"})
    plt.close(fig)
