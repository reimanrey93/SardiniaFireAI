"""Spectral/thermal descriptions, not a validated active-fire classifier."""

import warnings

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree


def divide(numerator, denominator):
    numerator, denominator = np.broadcast_arrays(numerator, denominator)
    output = np.full(numerator.shape, np.nan, dtype=float)
    good = np.isfinite(numerator) & np.isfinite(denominator) & (np.abs(denominator) > 1e-12)
    np.divide(numerator, denominator, out=output, where=good)
    return output


def spectral_indices(processed):
    v = {
        n: np.where(processed["valid"][n], processed["values"][n], np.nan)
        for n in ("blue", "green", "red", "nir", "swir1", "swir2")
    }
    b, g, r, n, s1, s2 = (v[k] for k in ("blue", "green", "red", "nir", "swir1", "swir2"))
    return dict(
        NDVI=divide(n - r, n + r),
        NDMI=divide(n - s1, n + s1),
        NBR=divide(n - s2, n + s2),
        NBR2=divide(s1 - s2, s1 + s2),
        EVI=2.5 * divide(n - r, n + 6 * r - 7.5 * b + 1),
        SAVI=1.5 * divide(n - r, n + r + 0.5),
        BSI=divide(s1 + r - n - b, s1 + r + n + b),
        MNDWI=divide(g - s1, g + s1),
    )


def statistics(array, valid=None, saturated=None, resolution=30):
    array = np.asarray(array, dtype=float)
    mask = np.isfinite(array) & (valid if valid is not None else True)
    data = array[mask]
    names = [
        "mean",
        "median",
        "max",
        "min",
        "std",
        "p5",
        "p25",
        "p75",
        "p90",
        "p95",
        "p99",
        "iqr",
        "gradient_mean_k_per_m",
    ]
    result = dict.fromkeys(names, np.nan)
    result.update(
        valid_fraction=float(mask.mean()),
        valid_pixels=int(mask.sum()),
        saturated_fraction=float(np.mean(saturated)) if saturated is not None else np.nan,
    )
    if data.size:
        percentiles = np.percentile(data, [5, 25, 75, 90, 95, 99])
        result.update(
            mean=float(data.mean()),
            median=float(np.median(data)),
            max=float(data.max()),
            min=float(data.min()),
            std=float(data.std()),
            iqr=float(percentiles[2] - percentiles[1]),
        )
        result.update(zip(["p5", "p25", "p75", "p90", "p95", "p99"], percentiles, strict=True))
        clean = np.where(mask, array, np.nan)
        if min(array.shape) >= 2:
            gy, gx = np.gradient(clean, resolution)
            magnitude = np.hypot(gx, gy)
            finite = magnitude[np.isfinite(magnitude)]
            if finite.size:
                result["gradient_mean_k_per_m"] = float(finite.mean())
    return result


def reference_masks(grid, firms_points, inner_m=300, outer_m=1500):
    if not firms_points or not 0 <= inner_m < outer_m:
        raise ValueError("Reference ring requires observed FIRMS points and valid radii")
    transform = Transformer.from_crs(4326, grid.crs, always_xy=True)
    xy = np.array([transform.transform(*point) for point in firms_points])
    columns, rows = np.meshgrid(np.arange(grid.width) + 0.5, np.arange(grid.height) + 0.5)
    pixels = np.column_stack(
        [
            (grid.left + columns * grid.resolution).ravel(),
            (grid.top - rows * grid.resolution).ravel(),
        ]
    )
    distance = cKDTree(xy).query(pixels)[0].reshape(grid.height, grid.width)
    return distance <= inner_m, (distance > inner_m) & (distance <= outer_m)


def anomalies(array, valid, reference, min_reference_pixels=20):
    array = np.where(valid, array, np.nan)
    background = array[reference & np.isfinite(array)]
    empty = np.full(array.shape, np.nan)
    if background.size < min_reference_pixels:
        return dict(
            delta=empty,
            robust_z=empty.copy(),
            reference_count=int(background.size),
            reference_median=np.nan,
            reference_mad=np.nan,
            reference_available=False,
        )
    median = float(np.median(background))
    mad = float(np.median(np.abs(background - median)))
    return dict(
        delta=array - median,
        robust_z=(array - median) / (0.0 + 1.4826 * mad) if mad > 0 else empty,
        reference_count=int(background.size),
        reference_median=median,
        reference_mad=mad,
        reference_available=True,
    )


def describe_patch(processed, grid, firms_points, config):
    core, ring = reference_masks(grid, firms_points, config["ring_inner_m"], config["ring_outer_m"])
    features, maps = {}, spectral_indices(processed)
    v, masks = processed["values"], processed["valid"]
    for name in ("lst_k", "bt_b10_k", "bt_b11_k", "swir1", "swir2"):
        if name not in v:
            continue
        saturation = (
            processed["masks"]["saturated_b6" if name == "swir1" else "saturated_b7"]
            if name.startswith("swir")
            else None
        )
        stats = statistics(v[name], masks[name], saturation, grid.resolution)
        features.update({f"{name}_{key}": value for key, value in stats.items()})
        anomaly = anomalies(v[name], masks[name], ring, config["min_reference_pixels"])
        maps[f"{name}_environment_delta"] = anomaly.pop("delta")
        maps[f"{name}_robust_z"] = anomaly.pop("robust_z")
        features.update({f"{name}_{key}": value for key, value in anomaly.items()})
        near = v[name][core & masks[name] & np.isfinite(v[name])]
        features[f"{name}_firms_near_mean"] = float(near.mean()) if near.size else np.nan
        features[f"{name}_firms_near_valid_pixels"] = near.size
    for numerator, denominator in [("swir1", "nir"), ("swir2", "nir"), ("swir2", "swir1")]:
        key = f"experimental_{numerator}_over_{denominator}"
        value = divide(v[numerator], v[denominator])
        value = np.where(masks[numerator] & masks[denominator], value, np.nan)
        maps[key] = value
        stats = statistics(value)
        features.update({f"{key}_{k}": val for k, val in stats.items()})
    if "bt_b10_k" in v:
        difference = np.where(
            masks["bt_b10_k"] & masks["bt_b11_k"], v["bt_b10_k"] - v["bt_b11_k"], np.nan
        )
        maps["bt_b10_minus_b11_k"] = difference
        features.update({f"bt_difference_{k}": val for k, val in statistics(difference).items()})
    features["swir_features_experimental"] = True
    features["thermal_saturation_observable"] = False
    return features, maps


def assert_compatible(metadata, cutoff, availability_policy="verified", predictive=True):
    if availability_policy not in {"verified", "acquisition_proxy"}:
        raise ValueError("Invalid availability policy")
    if not metadata:
        raise ValueError("No temporal observations")
    for key in ("grid_id", "sensor", "product"):
        if len({str(item[key]) for item in metadata}) != 1:
            raise ValueError(f"Incompatible temporal {key}")
    if predictive:
        cutoff = pd.to_datetime(cutoff, utc=True)
        if pd.isna(cutoff):
            raise ValueError("Missing cutoff time")
        for item in metadata:
            acquisition = pd.to_datetime(item["acquisition_time"], utc=True)
            availability = pd.to_datetime(item.get("available_at"), utc=True)
            if pd.isna(acquisition):
                raise ValueError("Missing acquisition time")
            if pd.notna(availability) and availability < acquisition:
                raise ValueError("Scene availability precedes acquisition")
            verified = bool(item.get("availability_verified")) and pd.notna(availability)
            if not verified and availability_policy == "verified":
                raise ValueError("Unverified temporal availability")
            effective = availability if verified else acquisition
            if acquisition > cutoff or effective > cutoff:
                raise ValueError("Future scene in temporal product")


def temporal_difference(
    before, after, metadata, cutoff, availability_policy="verified", predictive=True
):
    assert_compatible(metadata, cutoff, availability_policy, predictive)
    if len(metadata) != 2 or pd.to_datetime(metadata[0]["acquisition_time"], utc=True) >= (
        pd.to_datetime(metadata[1]["acquisition_time"], utc=True)
    ):
        raise ValueError("Temporal pair must be strictly chronological")
    pre, post = spectral_indices(before), spectral_indices(after)
    result = {f"d{name}": pre[name] - post[name] for name in ("NDVI", "NDMI", "NBR", "NBR2")}
    for band in ("lst_k", "bt_b10_k", "bt_b11_k", "swir1", "swir2"):
        if band in before["values"] and band in after["values"]:
            result[f"{band}_change"] = np.where(
                before["valid"][band] & after["valid"][band],
                after["values"][band] - before["values"][band],
                np.nan,
            )
    return result


def composite(
    processed,
    metadata,
    cutoff,
    min_support=1,
    climatology=False,
    availability_policy="verified",
    predictive=True,
):
    assert_compatible(metadata, cutoff, availability_policy, predictive)
    if len(processed) != len(metadata) or len(processed) < min_support:
        raise ValueError("Insufficient temporal support")
    years = [pd.Timestamp(item["acquisition_time"]).year for item in metadata]
    if climatology and len(set(years)) < 3:
        raise ValueError("Climatology requires at least three years")
    result, counts = {}, {}
    common = set.intersection(*(set(p["valid"]) for p in processed))
    for band in sorted(common):
        stack = np.stack([np.where(p["valid"][band], p["values"][band], np.nan) for p in processed])
        count = np.isfinite(stack).sum(axis=0)
        enough = count >= min_support
        if climatology:
            year_support = np.stack(
                [np.isfinite(stack[np.array(years) == y]).any(axis=0) for y in sorted(set(years))]
            ).sum(axis=0)
            enough &= year_support >= 3
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # All-missing pixels remain NaN.
            result[band] = np.where(enough, np.nanmedian(stack, axis=0), np.nan)
        counts[band] = count
    return result, counts
