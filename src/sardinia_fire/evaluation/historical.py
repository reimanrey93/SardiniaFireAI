"""Historical candidate graph and conservative, explicit label selection."""

import pandas as pd

from sardinia_fire.evaluation.event_matching import match_events


def associate(detections, cfva, spatial_tolerance_m=1000, temporal_tolerance_days=3,
              min_matching_detections=1, require_intersection=False, high_quality_fraction=.5):
    if not 0 <= high_quality_fraction <= 1:
        raise ValueError("Invalid high quality fraction")
    reference = cfva.loc[cfva.spatial_reference_valid & cfva.temporal_reference_valid].copy()
    reference["fire_date"] = pd.to_datetime(reference.fire_date, utc=True).dt.tz_localize(None)
    candidates = match_events(
        detections, reference,
        spatial_tolerance_m=0 if require_intersection else spatial_tolerance_m,
        temporal_tolerance_days=temporal_tolerance_days,
        min_matching_detections=min_matching_detections)
    mapping = detections.loc[detections.cluster_id.ge(0)].drop_duplicates("cluster_id")
    candidates["event_id"] = candidates.cluster_id.map(mapping.set_index("cluster_id").event_id)
    counts = detections.groupby("event_id").size()
    candidates["matching_fraction"] = (
        candidates.matching_detections / candidates.event_id.map(counts))
    candidates["event_degree"] = candidates.groupby("event_id").fire_id.transform("nunique")
    candidates["fire_degree"] = candidates.groupby("fire_id").event_id.transform("nunique")
    candidates["relationship"] = "one_to_one"
    candidates.loc[candidates.event_degree.gt(1), "relationship"] = "one_to_many"
    candidates.loc[candidates.fire_degree.gt(1), "relationship"] = "many_to_one"
    candidates.loc[candidates.event_degree.gt(1) & candidates.fire_degree.gt(1),
                   "relationship"] = "many_to_many"
    candidates["ambiguous"] = candidates.event_degree.gt(1) | candidates.fire_degree.gt(1)
    quality_fields = ["area_review_required", "duplicate_source_id", "possible_overlap",
                      "geometry_invalid_original", "missing_source_id"]
    reference_bad = cfva.set_index("fire_id")[quality_fields].any(axis=1)
    candidates["reference_review_required"] = candidates.fire_id.map(reference_bad).fillna(True)
    candidates["high_quality"] = (
        ~candidates.ambiguous & ~candidates.reference_review_required
        & candidates.matching_fraction.ge(high_quality_fraction))
    candidates["selected_for_label"] = candidates.high_quality
    candidates["selection_reason"] = candidates.selected_for_label.map(
        {True: "unique_mutual_candidate_quality_pass", False: "withheld_for_review"})
    labels = candidates.loc[candidates.selected_for_label, ["event_id", "fire_id"]].copy()
    labels["burned_area_ha"] = labels.fire_id.map(cfva.set_index("fire_id").official_area_ha)
    labels["label_source"] = "CFVA_official_area_ha"
    labels["label_use"] = "evaluation_only"
    status = pd.DataFrame({"event_id": mapping.event_id})
    status["association_status"] = status.event_id.map(
        candidates.groupby("event_id").ambiguous.any().map(
            {True: "ambiguous", False: "candidate"})).fillna("unmatched_unknown")
    return candidates, labels, status.reset_index(drop=True)
