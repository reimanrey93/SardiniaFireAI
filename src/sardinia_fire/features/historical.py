"""Predictor allowlist computed strictly from immutable snapshot membership."""

import json

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from sardinia_fire.features.sensor_thermal import extract_sensor_thermal_features


def snapshot_features(snapshots, membership, detections):
    if detections.detection_id.duplicated().any() or snapshots.snapshot_id.duplicated().any():
        raise ValueError("Duplicate primary key")
    if membership.duplicated(["snapshot_id", "detection_id"]).any():
        raise ValueError("Duplicate membership")
    if not set(membership.snapshot_id) <= set(snapshots.snapshot_id):
        raise ValueError("Unknown snapshot")
    if not set(membership.detection_id) <= set(detections.detection_id):
        raise ValueError("Unknown detection")
    rows = []
    for snapshot in snapshots.itertuples():
        ids = membership.loc[membership.snapshot_id.eq(snapshot.snapshot_id), "detection_id"]
        group = detections.loc[detections.detection_id.isin(ids)].copy()
        if group.empty:
            raise ValueError("Snapshot without observations")
        times = pd.to_datetime(group.acq_datetime_utc, utc=True)
        available = pd.to_datetime(group.get("available_at", times), utc=True).fillna(times)
        if available.gt(snapshot.cutoff_utc).any() or times.gt(snapshot.cutoff_utc).any():
            raise ValueError("Future information in snapshot")
        frp = pd.to_numeric(group.frp_mw, errors="coerce")
        frp = frp.where(np.isfinite(frp) & frp.ge(0))
        temporal = pd.DataFrame({"time": times, "frp": frp}).groupby("time").agg(
            frp=("frp", lambda s: s.sum(min_count=1)), detections=("frp", "size"))
        hours = (temporal.index - times.min()).total_seconds().to_numpy() / 3600
        usable = temporal.frp.notna().to_numpy()
        slope = (float(np.polyfit(hours[usable], temporal.frp.to_numpy()[usable], 1)[0])
                 if usable.sum() > 1 else np.nan)
        duration = (times.max() - times.min()).total_seconds() / 3600
        gaps = pd.Series(temporal.index).diff().dt.total_seconds().dropna() / 3600
        metric = group.to_crs(32632)
        xy = np.column_stack([metric.geometry.x, metric.geometry.y])
        center = xy.mean(axis=0)
        hull = metric.geometry.union_all().convex_hull
        nearest = cKDTree(xy).query(xy, k=2)[0][:, 1] if len(group) > 1 else [np.nan]
        row = dict(snapshot_id=snapshot.snapshot_id, detections=len(group),
                   frp_sum_mw=frp.sum(min_count=1), frp_max_mw=frp.max(), frp_mean_mw=frp.mean(),
                   frp_p50_mw=frp.quantile(.5), frp_p90_mw=frp.quantile(.9),
                   frp_available_count=int(frp.notna().sum()), frp_slope_mw_h=slope,
                   frp_slope_available=bool(usable.sum() > 1),
                   duration_h=duration,
                   since_first_acquisition_h=(snapshot.cutoff_utc-times.min()).total_seconds()/3600,
                   mean_acquisition_gap_h=gaps.mean(), max_acquisition_gap_h=gaps.max(),
                   detections_per_h=len(group)/duration if duration else np.nan,
                   frequency_available=bool(duration),
                   spatial_rms_m=float(np.sqrt(((xy-center)**2).sum(axis=1).mean())),
                   observed_hull_ha=hull.area/10000,
                   density_per_ha=len(group)/(hull.area/10000) if hull.area else np.nan,
                   density_available=bool(hull.area),
                   nearest_detection_mean_m=float(np.mean(nearest)),
                   longitude=snapshot.longitude, latitude=snapshot.latitude,
                   platforms=int(group.satellite.nunique()),
                   sensor_counts_json=json.dumps(group.source_product.value_counts().to_dict(),
                                                 sort_keys=True),
                   availability_proxy=bool(snapshot.availability_proxy))
        day = group.get("daynight", pd.Series(index=group.index, dtype="string"))
        row["day_fraction"] = day.eq("D").mean() if day.notna().any() else np.nan
        row["night_fraction"] = day.eq("N").mean() if day.notna().any() else np.nan
        row["daynight_available_count"] = int(day.isin(["D", "N"]).sum())
        thermal = {}
        for product, subset in group.groupby("source_product"):
            thermal[product] = {}
            for band in ("bright_ti4", "bright_ti5", "brightness", "bright_t31"):
                values = pd.to_numeric(subset.get(band, pd.Series(dtype=float)), errors="coerce")
                values = values.where(np.isfinite(values)).dropna()
                thermal[product][band] = dict(count=len(values),
                                             mean_k=float(values.mean()) if len(values) else None)
        row["brightness_by_product_band_json"] = json.dumps(thermal, sort_keys=True)
        row["acquisition_evolution_json"] = json.dumps([
            dict(time=t.isoformat(), frp_sum_mw=float(r.frp) if pd.notna(r.frp) else None,
                 detections=int(r.detections)) for t, r in temporal.iterrows()])
        # Reuse existing sensor-family summaries, with no retrospective grouping.
        group["cluster_id"] = 0
        group["frp_mw"] = frp
        row.update(extract_sensor_thermal_features(group).drop(columns="cluster_id").iloc[0])
        rows.append(row)
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=["snapshot_id"])
