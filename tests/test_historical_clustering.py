import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from sardinia_fire.clustering.historical import reconstruct


def points(hours=(0, 1, 2), xs=(0, 20, 40)):
    return gpd.GeoDataFrame(dict(detection_id=[f"d{i}" for i in range(len(hours))],
                                 acq_datetime_utc=[pd.Timestamp("2024-12-31T23:00Z")
                                                   + pd.Timedelta(hours=h) for h in hours],
                                 satellite=["Terra"] * len(hours),
                                 source_product=["MODIS_SP"] * len(hours),
                                 frp_mw=[10.] * len(hours)),
                            geometry=[Point(500000 + x, 4400000) for x in xs], crs=32632)


def test_cross_year_month_and_order_reproducible():
    data = points()
    sparse = reconstruct(data)
    dense = reconstruct(data.iloc[::-1], implementation="dense")
    assert sparse.event_id.nunique() == 1
    assert sparse.event_id.tolist() == dense.event_id.tolist()
    assert sparse.cluster_id.tolist() == [0, 0, 0]


def test_safe_gap_and_noise():
    data = points((0, 1, 2, 100), (0, 20, 40, 0))
    result = reconstruct(data)
    assert result.cluster_id.tolist() == [0, 0, 0, -1]
    assert pd.isna(result.event_id.iloc[-1])
