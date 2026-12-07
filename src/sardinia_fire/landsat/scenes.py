"""Causal scene selection; no CFVA geometry or final event identity is accepted."""

import json

import geopandas as gpd
import pandas as pd

SCENE_COLUMNS = [
    "scene_id",
    "collection",
    "sensor",
    "product",
    "acquisition_time",
    "available_at",
    "availability_verified",
    "processing_level",
    "wrs_path",
    "wrs_row",
    "cloud_cover",
    "optical_valid_fraction",
    "thermal_valid_fraction",
]


def utc(value):
    return pd.to_datetime(value, utc=True)


def snapshot_targets(snapshots, memberships, detections, center="snapshot_centroid"):
    """Derive event anchor and center from recorded snapshot members only."""
    targets = []
    if snapshots.snapshot_id.duplicated().any() or detections.detection_id.duplicated().any():
        raise ValueError("Nonunique master catalog identifiers")
    for snapshot in snapshots.itertuples():
        ids = memberships.loc[memberships.snapshot_id.eq(snapshot.snapshot_id), "detection_id"]
        if ids.duplicated().any() or not set(ids) <= set(detections.detection_id):
            raise ValueError("Invalid snapshot membership")
        members = detections.loc[detections.detection_id.isin(ids)].copy()
        if members.empty:
            raise ValueError("Snapshot lacks FIRMS observations")
        acquired = utc(members.acq_datetime_utc)
        available = utc(members.get("available_at", acquired)).fillna(acquired)
        if acquired.gt(snapshot.cutoff_utc).any() or available.gt(snapshot.cutoff_utc).any():
            raise ValueError("Future FIRMS detection in snapshot")
        members["acq_datetime_utc"] = acquired
        members = members.sort_values(["acq_datetime_utc", "detection_id"])
        geo = members.to_crs(4326)
        if center == "first_detection":
            point = geo.geometry.iloc[0]
        elif center == "snapshot_centroid":
            point = (
                gpd.GeoSeries([members.to_crs(32632).geometry.union_all().centroid], crs=32632)
                .to_crs(4326)
                .iloc[0]
            )
        else:
            raise ValueError("Center must use first_detection or snapshot_centroid")
        targets.append(
            dict(
                snapshot_id=snapshot.snapshot_id,
                event_id=snapshot.operational_event_id,
                cutoff_time=utc(snapshot.cutoff_utc),
                first_detection=acquired.min(),
                horizon_h=snapshot.horizon_h,
                longitude=point.x,
                latitude=point.y,
                firms_points_json=json.dumps([[p.x, p.y] for p in geo.geometry]),
                firms_time_proxy=bool(getattr(snapshot, "availability_proxy", True)),
            )
        )
    return pd.DataFrame(
        targets,
        columns=[
            "snapshot_id",
            "event_id",
            "cutoff_time",
            "first_detection",
            "horizon_h",
            "longitude",
            "latitude",
            "firms_points_json",
            "firms_time_proxy",
        ],
    )


def search_windows(target, config):
    first, cutoff = utc(target["first_detection"]), utc(target["cutoff_time"])
    mode = config["mode"]
    if mode == "pre":
        if config["strategy"] == "climatology":
            return [
                (
                    "historical_climatology",
                    first - pd.DateOffset(years=config.get("climatology_years", 5)),
                    first,
                )
            ]
        return [
            (f"pre_{days}d", first - pd.Timedelta(days=days), first)
            for days in sorted(set(config["pre_days"]))
        ]
    if mode == "early":
        return [("during", first, cutoff + pd.Timedelta(milliseconds=1))]
    return [
        (f"post_{lo}_{hi}d", first + pd.Timedelta(days=lo), first + pd.Timedelta(days=hi + 1))
        for lo, hi in config["post_windows"]
    ]


def select_scenes(candidates, config):
    """Keep rejected candidates, and select each modality independently."""
    rows = candidates.copy()
    if rows.empty:
        for name in ("selected", "selected_optical", "selected_thermal", "availability_proxy"):
            rows[name] = pd.Series(dtype=bool)
        rows["selection_reason"] = pd.Series(dtype="string")
        rows["age_days"] = pd.Series(dtype=float)
        return rows
    keys = ["snapshot_id", "window", "scene_id"]
    if rows.duplicated(keys).any():
        raise ValueError("Duplicate scene candidates")
    acquired = utc(rows.acquisition_time)
    rows["acquisition_time"] = acquired
    cutoff = utc(rows.cutoff_time)
    published = utc(rows.available_at)
    if acquired.isna().any() or cutoff.isna().any():
        raise ValueError("Missing acquisition or cutoff time")
    if (rows.availability_verified.eq(True) & published.isna()).any():
        raise ValueError("Verified availability requires a timestamp")
    verified = rows.availability_verified.fillna(False).astype(bool) & published.notna()
    if published.lt(acquired).any():
        raise ValueError("Scene availability precedes acquisition")
    rows["availability_proxy"] = ~verified
    effective = published.where(verified, acquired)
    temporal = acquired.ge(utc(rows.window_start)) & acquired.lt(utc(rows.window_end))
    if config["mode"] != "retrospective":
        temporal &= acquired.le(cutoff) & effective.le(cutoff)
        if config["availability_policy"] == "verified":
            temporal &= verified
    if config["strategy"] == "climatology":
        difference = (acquired.dt.dayofyear - utc(rows.first_detection).dt.dayofyear).abs()
        temporal &= (
            difference.clip(upper=366)
            .map(lambda d: min(d, 366 - d))
            .le(config.get("climatology_doy_tolerance", 30))
        )
        temporal &= acquired.dt.year.lt(utc(rows.first_detection).dt.year)
    threshold = config["min_valid_fraction"]
    for modality in ("optical", "thermal"):
        fraction = rows[f"{modality}_valid_fraction"]
        if (fraction.notna() & ~fraction.between(0, 1)).any():
            raise ValueError("Invalid valid fraction")
        rows[f"eligible_{modality}"] = temporal & fraction.ge(threshold) & fraction.gt(0)
    rows.loc[rows["product"].eq("L2") & rows.processing_level.ne("L2SP"), "eligible_thermal"] = (
        False
    )
    rows["age_days"] = (utc(rows.first_detection) - acquired).dt.total_seconds() / 86400
    rows["selected_optical"], rows["selected_thermal"] = False, False
    rows["selection_reason"] = "quality_below_threshold"
    rows.loc[~temporal, "selection_reason"] = "temporal_or_availability_excluded"
    grouping = ["snapshot_id", "window", "sensor", "product"]
    for _, group in rows.groupby(grouping, sort=True):
        for modality in ("optical", "thermal"):
            valid = group.loc[group[f"eligible_{modality}"]].sort_values(
                ["acquisition_time", f"{modality}_valid_fraction", "scene_id"],
                ascending=[False, False, True],
            )
            if config["strategy"] == "climatology":
                years = utc(valid.acquisition_time).dt.year.nunique()
                if len(valid) < config["min_climatology_scenes"] or years < 3:
                    rows.loc[valid.index, "selection_reason"] = "insufficient_climatology_support"
                    continue
            chosen = valid.head(1) if config["strategy"] == "latest" else valid
            rows.loc[valid.index, "selection_reason"] = "eligible_not_selected"
            rows.loc[chosen.index, f"selected_{modality}"] = True
    rows["selected"] = rows.selected_optical | rows.selected_thermal
    rows.loc[rows.selected, "selection_reason"] = "selected_" + config["strategy"]
    return rows.sort_values(keys).reset_index(drop=True)
