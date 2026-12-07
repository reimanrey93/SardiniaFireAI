"""Date-range FIRMS ingestion with verified availability and atomic cache files."""

import hashlib
import json
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd

from sardinia_fire.ingestion.firms import (
    SOURCES,
    download_firms_area,
    get_data_availability,
)
from sardinia_fire.ingestion.history import plan_download_windows
from sardinia_fire.preprocessing.firms import normalize_firms
from sardinia_fire.preprocessing.territory import classify_territorial_detections


def download_plan(start, end, sources, availability):
    """Report unavailable intervals explicitly; availability comes from NASA, not launch dates."""
    plan_download_windows(start, end)
    if not sources or len(set(sources)) != len(sources) or set(sources) - set(SOURCES):
        raise ValueError("Sources must be supported, nonempty and unique")
    rows = []
    for source in sources:
        found = availability.loc[availability.data_id.eq(source)]
        if len(found) != 1:
            raise ValueError(f"Availability unknown or ambiguous: {source}")
        lo, hi = pd.to_datetime(found.iloc[0][["min_date", "max_date"]], utc=True)
        if pd.isna(lo) or pd.isna(hi) or lo > hi:
            raise ValueError(f"Invalid availability: {source}")
        for day, _ in plan_download_windows(start, end, max_days=1):
            available = lo.normalize() <= pd.Timestamp(day, tz="UTC") <= hi.normalize()
            rows.append(dict(source=source, date=day, days=1,
                             status="planned" if available else "unavailable"))
    return pd.DataFrame(rows)


def acquire(start, end, root, sources=SOURCES, availability=None, resume=False,
            overwrite=False, dry_run=False, retries=3, request_interval_s=2,
            downloader=None, sleeper=time.sleep):
    """Daily cache supports overlapping requests and interruption recovery.

    A conservative serialized cadence limits this process to 300 requests/10 min.
    Other clients sharing a MAP_KEY still share NASA's quota. Retries back off.
    """
    if retries < 0 or request_interval_s < 2:
        raise ValueError("Invalid retries or cadence (minimum 2 seconds)")
    if availability is None:
        if dry_run:
            raise ValueError("Offline dry-run requires an availability CSV")
        availability = get_data_availability()
    plan = download_plan(start, end, sources, availability)
    root = Path(root)
    downloader = downloader or download_firms_area
    if dry_run:
        return plan
    root.mkdir(parents=True, exist_ok=True)
    for i, row in plan.iterrows():
        if row.status == "unavailable":
            continue
        path = root / f"{row.source}_{row.date}.csv"
        if path.exists() and not overwrite:
            if not resume:
                raise FileExistsError(path)
            raw = pd.read_csv(path)
            status = "cached"
        else:
            for attempt in range(retries + 1):
                sleeper(max(request_interval_s, 2 ** attempt))
                try:
                    raw = downloader(source=row.source, date=row.date, days=1)
                    break
                except (RuntimeError, ConnectionError, TimeoutError):
                    if attempt == retries:
                        raise RuntimeError("FIRMS request exhausted retries") from None
            status = "downloaded"
        normalized = normalize_firms(raw, row.source)
        if not normalized.acq_datetime_utc.dt.strftime("%Y-%m-%d").eq(row.date).all():
            raise ValueError("Out-of-window FIRMS records")
        if status == "downloaded":
            tmp = path.with_suffix(".csv.tmp")
            raw.to_csv(tmp, index=False)
            tmp.replace(path)
        plan.loc[i, "status"] = status
        plan.loc[i, "records"] = len(raw)
        plan.loc[i, "sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    stamp = hashlib.sha256(json.dumps([start, end, list(sources)]).encode()).hexdigest()[:16]
    plan.to_csv(root / f"inventory_{stamp}.csv", index=False)
    availability.to_csv(root / f"availability_{stamp}.csv", index=False)
    return plan


def consolidate(paths, boundary, start, end, coastal_buffer_m=500):
    """Preserve source rows and provenance; collapse exact detection fingerprints only."""
    frames = []
    for path in sorted(map(Path, paths)):
        source = next((s for s in SOURCES if path.name.startswith(s + "_")), None)
        if source is None:
            raise ValueError(f"Unknown source in filename: {path.name}")
        raw = pd.read_csv(path)
        frame = normalize_firms(raw, source)
        frame["source_file"] = str(path.resolve())
        frame["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        frame["source_row"] = range(len(frame))
        frames.append(frame)
    if not frames:
        raise ValueError("No FIRMS input files")
    result = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=4326)
    lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
    result = result.loc[result.acq_datetime_utc.between(lo, hi, inclusive="left")].copy()
    provenance = result.groupby("detection_id").apply(
        lambda g: json.dumps(sorted(set(g.source_file))), include_groups=False)
    result["source_files_json"] = result.detection_id.map(provenance)
    result["duplicate_count"] = result.groupby("detection_id").detection_id.transform("size") - 1
    result = result.drop_duplicates("detection_id").copy()
    result = classify_territorial_detections(result, boundary, coastal_buffer_m)
    return result.loc[result.within_study_area].sort_values(
        ["acq_datetime_utc", "detection_id"]).reset_index(drop=True)
