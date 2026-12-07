"""Availability-ordered replay. Retrospective IDs are never read."""

import heapq
import json

import geopandas as gpd
import pandas as pd

from sardinia_fire.clustering.historical import reconstruct, stable_id

SNAPSHOT_COLUMNS = ["snapshot_id", "operational_event_id", "created_at", "cutoff_utc",
                    "horizon_h", "state", "availability_proxy", "longitude", "latitude",
                    "search_start_utc", "search_end_utc", "roi_crs", "geometry"]
LINK_COLUMNS = ["snapshot_id", "detection_id"]
TRANSITION_COLUMNS = ["timestamp_utc", "event_id", "transition", "related_ids_json"]


def replay(detections, until, horizons=(0, 6, 12, 24, 48), roi_buffer_m=2000,
           search_days=30, **clustering):
    """Create provisional events from first arrivals, then reconcile prefix clusters.

    No assumed ignition time. Horizons start at first *available* detection of
    the operational identity. Late observations may change present membership,
    never earlier snapshots. Merged identities stop producing new snapshots.
    """
    if roi_buffer_m <= 0 or search_days < 0 or not horizons or min(horizons) < 0:
        raise ValueError("Invalid replay horizons or ROI")
    cutoff = pd.Timestamp(until)
    cutoff = cutoff.tz_localize("UTC") if cutoff.tzinfo is None else cutoff.tz_convert("UTC")
    data = detections.copy()
    data["acq_datetime_utc"] = pd.to_datetime(data.acq_datetime_utc, utc=True)
    if data.acq_datetime_utc.isna().any():
        raise ValueError("Missing acquisition time")
    availability = pd.to_datetime(data.get("available_at", data.acq_datetime_utc), utc=True)
    data["availability_proxy"] = availability.isna() | ("available_at" not in data)
    data["available_at"] = availability.fillna(data.acq_datetime_utc)
    if data.available_at.lt(data.acq_datetime_utc).any():
        raise ValueError("Availability precedes acquisition")
    if data.detection_id.isna().any() or data.detection_id.duplicated().any():
        raise ValueError("Detection identifiers must be unique")
    data = data.loc[data.available_at.le(cutoff)].sort_values(
        ["available_at", "detection_id"]).reset_index(drop=True)
    arrivals = list(data.groupby("available_at", sort=True).groups.items())
    schedule, snapshots, links, transitions = [], [], [], []
    registry, previous, current = {}, {}, {}
    observed = data.iloc[:0].copy()
    position = 0
    while position < len(arrivals) or schedule:
        arrival_time = arrivals[position][0] if position < len(arrivals) else None
        due = schedule[0][0] if schedule else None
        now = min(t for t in (arrival_time, due) if t is not None)
        if now > cutoff:
            break
        if arrival_time == now:
            observed = data.loc[data.available_at.le(now)].copy()
            clustered = reconstruct(observed, **clustering)
            groups = [set(g.detection_id) for _, g in
                      clustered.loc[clustered.cluster_id.ge(0)].groupby("cluster_id")]
            groups += [{d} for d in clustered.loc[clustered.cluster_id.lt(0), "detection_id"]]
            # Earliest existing identity wins a merge; deterministic ties by ID.
            groups.sort(key=lambda ids: min(ids))
            current, used = {}, set()
            for members in groups:
                old = sorted({previous[d] for d in members if d in previous},
                             key=lambda e: (registry[e]["created"], e))
                reusable = [e for e in old if e not in used]
                event = reusable[0] if reusable else stable_id("op_", [*members, now.isoformat()])
                if event not in registry:
                    registry[event] = dict(created=now, retired=False, state=None)
                    transitions.append([now, event, "created", "[]"])
                    for horizon in sorted(set(horizons)):
                        heapq.heappush(schedule, (
                            now + pd.Timedelta(hours=horizon), event, horizon))
                used.add(event)
                current[event] = members
                if len(old) > 1:
                    transitions.append([now, event, "merged", json.dumps(old)])
                if old and not reusable:
                    transitions.append([now, event, "split", json.dumps(old)])
            for event in set(previous.values()) - set(current):
                registry[event]["retired"] = True
                destinations = sorted(e for e, members in current.items()
                                      if any(previous.get(d) == event for d in members))
                transitions.append([now, event, "retired", json.dumps(destinations)])
            previous = {d: e for e, members in current.items() for d in members}
            position += 1
        while schedule and schedule[0][0] == now:
            _, event, horizon = heapq.heappop(schedule)
            if event not in current or registry[event]["retired"]:
                continue
            group = observed.loc[observed.detection_id.isin(current[event])]
            metric = group.to_crs(32632)
            roi = metric.geometry.union_all().convex_hull.buffer(roi_buffer_m).envelope
            center = gpd.GeoSeries(
                [metric.geometry.union_all().centroid], crs=32632).to_crs(4326)[0]
            sid = stable_id("snapshot_", [event, now.isoformat()])
            last = group.available_at.max()
            state = "confirmed" if len(group) >= clustering.get("min_samples", 3) else "provisional"
            if (now - last).total_seconds() / 3600 > clustering.get("eps_time_h", 24):
                state = "inactive"
            if registry[event]["state"] != state:
                transitions.append([now, event, "state_" + state, "[]"])
                registry[event]["state"] = state
            snapshots.append([sid, event, registry[event]["created"], now, horizon, state,
                              bool(group.availability_proxy.any()), center.x, center.y,
                              now - pd.Timedelta(days=search_days), now, "EPSG:32632", roi])
            links.extend([sid, d] for d in sorted(current[event]))
    return (gpd.GeoDataFrame(snapshots, columns=SNAPSHOT_COLUMNS, crs=32632),
            pd.DataFrame(links, columns=LINK_COLUMNS),
            pd.DataFrame(transitions, columns=TRANSITION_COLUMNS))
