import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon, box

from sardinia_fire.ingestion.cfva_history import consolidate_cfva


def test_area_quality_and_ambiguous_records_retained(tmp_path):
    frame = gpd.GeoDataFrame(dict(year=[2024] * 3, source_fire_id=["a", "a", "b"],
                                 fire_date=["2024-07-01", None, "2023-01-01"],
                                 totale_ha=[1, 2, None]),
                            geometry=[box(500000, 4400000, 500100, 4400100),
                                      box(500050, 4400000, 500150, 4400100),
                                      Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])],
                            crs=32632)
    path = tmp_path / "cfva.parquet"
    frame.to_parquet(path)
    result = consolidate_cfva([path], "2024-01-01", "2024-12-31")
    assert len(result) == 3
    assert result.fire_id.is_unique
    assert result.calculated_area_ha.iloc[0] == pytest.approx(1)
    assert result.duplicate_source_id.sum() == 2
    assert result.possible_overlap.iloc[:2].all()
    assert result.geometry_invalid_original.iloc[2]
    assert result.temporal_reference_valid.tolist() == [True, False, False]
    assert pd.isna(result.official_area_ha.iloc[2])
    with pytest.raises(ValueError, match="metres"):
        consolidate_cfva([path], "2024-01-01", "2024-12-31", "EPSG:4326")
