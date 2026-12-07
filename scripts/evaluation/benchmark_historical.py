"""Small synthetic compute benchmark; never a scientific fire result."""

import argparse
import json
import time
import tracemalloc
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from sardinia_fire.clustering.historical import reconstruct
from sardinia_fire.clustering.st_dbscan_sparse import st_dbscan_sparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    rng = np.random.default_rng(42)
    n = 600
    # Twelve separated temporal spans; within each span the calendar is irrelevant.
    hours = np.repeat(np.arange(12) * 72, 50) + np.tile(np.linspace(0, 12, 50), 12)
    frame = gpd.GeoDataFrame(dict(detection_id=[f"synthetic_{i:04}" for i in range(n)],
                                 acq_datetime_utc=pd.Timestamp("2024-12-20", tz="UTC")
                                 + pd.to_timedelta(hours, unit="h")),
                            geometry=gpd.points_from_xy(500000 + rng.normal(0, 500, n),
                                                        4400000 + rng.normal(0, 500, n)), crs=32632)
    rows = []
    partitions = []
    for name, function in [("sparse_global", st_dbscan_sparse),
                           ("sparse_safe_temporal_batches", reconstruct),
                           ("dense_safe_temporal_batches",
                            lambda x: reconstruct(x, implementation="dense"))]:
        tracemalloc.start()
        start = time.perf_counter()
        result = function(frame)
        elapsed = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        partitions.append({frozenset(g.detection_id) for _, g in result.groupby("cluster_id")})
        rows.append(dict(implementation=name, detections=n, elapsed_seconds=elapsed,
                         python_traced_peak_bytes=peak))
    if not partitions[0] == partitions[1] == partitions[2]:
        raise AssertionError("Partition mismatch")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dict(
        synthetic=True, seed=42, equal_partitions=True, temporal_spans=12,
        largest_span=50, memory_scope="tracemalloc, not full process RSS", results=rows),
        indent=2), encoding="utf-8", newline="\n")
    print(output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
