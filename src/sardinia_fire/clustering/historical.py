"""Deterministic historical reconstruction with mathematically safe partitions."""

from hashlib import sha256

import geopandas as gpd
import pandas as pd

from sardinia_fire.clustering.st_dbscan import st_dbscan
from sardinia_fire.clustering.st_dbscan_sparse import st_dbscan_sparse


def stable_id(prefix, values):
    return prefix + sha256("|".join(sorted(map(str, values))).encode()).hexdigest()[:24]


def reconstruct(detections, implementation="sparse", eps_space_m=1500,
                eps_time_h=24, min_samples=3):
    """Split only at gaps > eps_time, never at calendar boundaries.

    No edge can cross such a gap: this gives exactly the same partition as a
    global run, including border points. Continuous spans stay together; no
    heuristic merging of locally non-core points is used.
    """
    if implementation not in {"dense", "sparse"}:
        raise ValueError("implementation must be dense or sparse")
    if detections.detection_id.isna().any() or detections.detection_id.duplicated().any():
        raise ValueError("Detection IDs must be unique and nonmissing")
    points = detections.copy()
    points["acq_datetime_utc"] = pd.to_datetime(points.acq_datetime_utc, utc=True)
    points = points.sort_values(["acq_datetime_utc", "detection_id"]).reset_index(drop=True)
    algorithm = st_dbscan_sparse if implementation == "sparse" else st_dbscan
    params = dict(eps_space_m=eps_space_m, eps_time_h=eps_time_h, min_samples=min_samples)
    pieces = []
    gap_groups = points.acq_datetime_utc.diff().gt(pd.Timedelta(hours=eps_time_h)).cumsum()
    offset = 0
    for _, group in points.groupby(gap_groups):
        part = algorithm(group, **params)
        valid = part.cluster_id.ge(0)
        part.loc[valid, "cluster_id"] += offset
        offset = int(part.loc[valid, "cluster_id"].max()) + 1 if valid.any() else offset
        pieces.append(part)
    if pieces:
        result = gpd.GeoDataFrame(pd.concat(pieces, ignore_index=True), crs=points.crs)
    else:
        result = algorithm(points, **params)
    ids = {cid: stable_id("event_", group.detection_id)
           for cid, group in result.loc[result.cluster_id.ge(0)].groupby("cluster_id")}
    result["event_id"] = result.cluster_id.map(ids).astype("string")
    return result


def event_catalog(detections):
    rows = []
    for event_id, group in detections.dropna(subset=["event_id"]).groupby("event_id"):
        metric = group.to_crs(32632)
        rows.append(dict(event_id=event_id, first_acquisition=group.acq_datetime_utc.min(),
                         last_acquisition=group.acq_datetime_utc.max(), detections=len(group),
                         platforms=group.satellite.nunique(), geometry=metric.geometry.union_all()))
    return gpd.GeoDataFrame(rows, columns=["event_id", "first_acquisition", "last_acquisition",
                                          "detections", "platforms", "geometry"], crs=32632)
