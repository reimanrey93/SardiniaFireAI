"""Non-destructive historical CFVA quality catalog."""

import hashlib
from pathlib import Path

import geopandas as gpd
import pandas as pd
from pyproj import CRS

from sardinia_fire.ingestion.cfva import polygon_only


def consolidate_cfva(paths, start, end, metric_crs="EPSG:32632"):
    crs = CRS(metric_crs)
    if not crs.is_projected or any(a.unit_name != "metre" for a in crs.axis_info):
        raise ValueError("Area CRS must be projected in metres")
    frames = []
    for path in sorted(map(Path, paths)):
        frame = gpd.read_parquet(path)
        if frame.crs is None:
            raise ValueError("CFVA source CRS missing")
        frame = frame.to_crs(crs)
        frame["source_file"] = str(path.resolve())
        frame["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        frames.append(frame)
    if not frames:
        raise ValueError("No CFVA input files")
    result = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=crs)
    result = result.loc[result.year.between(pd.Timestamp(start).year,
                                           pd.Timestamp(end).year)].copy()
    result["source_fire_id"] = result.get("source_fire_id", pd.Series(dtype="string"))
    result["original_fire_id"] = result.get("fire_id", pd.Series(dtype="string"))
    result["duplicate_source_id"] = result.duplicated(["year", "source_fire_id"], keep=False)
    result["missing_source_id"] = result.source_fire_id.isna()
    result["geometry_original_wkb"] = result.geometry.to_wkb(hex=True)
    result["geometry_invalid_original"] = ~result.geometry.is_valid
    if "geometry_repaired" in result:
        result["geometry_invalid_original"] |= result.geometry_repaired.fillna(False)
    invalid = result.geometry.notna() & ~result.geometry.is_valid
    result.loc[invalid, "geometry"] = result.loc[invalid].geometry.make_valid().apply(polygon_only)
    result["spatial_reference_valid"] = (
        result.geometry.notna() & ~result.geometry.is_empty & result.geometry.is_valid
        & result.geometry.geom_type.isin(["Polygon", "MultiPolygon"]))
    result["calculated_area_ha"] = (result.geometry.area / 10000).where(
        result.spatial_reference_valid)
    area = pd.Series(float("nan"), index=result.index)
    for field in ("official_area_ha", "totale_ha", "ha_totale", "ha_totali"):
        if field in result:
            area = area.fillna(pd.to_numeric(result[field], errors="coerce"))
    result["official_area_ha"] = area
    result["missing_official_area"] = area.isna()
    result["invalid_official_area"] = area.le(0)
    result["area_difference_ha"] = result.calculated_area_ha - area
    result["area_review_required"] = (
        area.isna() | area.le(0)
        | ((result.area_difference_ha.abs() > .05)
           & (result.area_difference_ha.abs() / area > .01)))
    result["fire_date"] = pd.to_datetime(result.fire_date, errors="coerce", utc=True)
    result["missing_date"] = result.fire_date.isna()
    valid = result.fire_date.dt.year.eq(result.year) & result.fire_date.notna()
    if "temporal_reference_valid" in result:
        valid &= result.temporal_reference_valid.fillna(False)
    result["temporal_reference_valid"] = valid
    result["date_quality"] = valid.map({True: "calendar_day", False: "unverified"})
    result["within_requested_dates"] = result.fire_date.between(
        pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1),
        inclusive="left")
    # Keep undated and inconsistent records in the requested years for review.
    rep = result.geometry.representative_point().to_crs(4326)
    result["longitude"] = rep.x
    result["latitude"] = rep.y
    result["possible_overlap"] = False
    good = result.loc[result.spatial_reference_valid]
    for idx, geom in good.geometry.items():
        candidates = good.sindex.query(geom, predicate="intersects")
        result.loc[idx, "possible_overlap"] = any(
            good.index[j] != idx and geom.intersection(good.geometry.iloc[j]).area > 0
            for j in candidates)
    payload = result[["year", "source_fire_id", "geometry_original_wkb", "source_sha256"]]
    keys = payload.astype(str).agg("|".join, axis=1).map(
        lambda s: hashlib.sha256(s.encode()).hexdigest())
    result["fire_id"] = keys + ":" + keys.groupby(keys).cumcount().astype(str)
    result["source"] = "CFVA_Sardegna"
    return result.loc[result.within_requested_dates | ~result.temporal_reference_valid
                      ].reset_index(drop=True)
