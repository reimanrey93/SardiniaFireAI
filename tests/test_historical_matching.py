import geopandas as gpd
import pandas as pd
from shapely.geometry import box
from test_historical_clustering import points

from sardinia_fire.clustering.historical import reconstruct
from sardinia_fire.evaluation.historical import associate


def reference(n=1):
    return gpd.GeoDataFrame(dict(
        fire_id=[f"f{i}" for i in range(n)], fire_date=[pd.Timestamp("2025-01-01")] * n,
        spatial_reference_valid=[True] * n, temporal_reference_valid=[True] * n,
        area_review_required=[False] * n, duplicate_source_id=[False] * n,
        possible_overlap=[False] * n, geometry_invalid_original=[False] * n,
        missing_source_id=[False] * n, official_area_ha=[1.] * n),
        geometry=[box(499900, 4399900, 500200, 4400200)] * n, crs=32632)


def test_ambiguity_retains_candidates_withholds_labels():
    clustered = reconstruct(points())
    candidates, labels, status = associate(clustered, reference(2))
    assert len(candidates) == 2
    assert candidates.ambiguous.all()
    assert candidates.relationship.eq("one_to_many").all()
    assert labels.empty
    assert status.association_status.tolist() == ["ambiguous"]


def test_unique_label_and_unmatched_unknown():
    clustered = reconstruct(points())
    _, labels, _ = associate(clustered, reference())
    assert labels.burned_area_ha.tolist() == [1.]
    ref = reference()
    ref.geometry = ref.geometry.translate(100000, 0)
    _, labels, status = associate(clustered, ref)
    assert labels.empty
    assert status.association_status.tolist() == ["unmatched_unknown"]


def test_many_events_to_one_reference():
    clustered = reconstruct(points((0, 1, 2, 48, 49, 50), (0, 20, 40, 0, 20, 40)))
    candidates, labels, _ = associate(clustered, reference())
    assert candidates.relationship.tolist() == ["many_to_one", "many_to_one"]
    assert labels.empty
