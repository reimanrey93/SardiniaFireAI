"""Collection 2 optical scaling and independent QA masks; extreme values retained."""

import numpy as np

from sardinia_fire.landsat.config import AUXILIARY, OPTICAL


def qa_masks(raw, quality):
    if "QA_PIXEL" not in raw or "QA_RADSAT" not in raw:
        raise ValueError("Required QA bands missing")
    qa_raw = np.asarray(raw["QA_PIXEL"])
    sat_raw = np.asarray(raw["QA_RADSAT"])
    known = np.isfinite(qa_raw) & np.isfinite(sat_raw) & (qa_raw >= 0) & (sat_raw >= 0)
    qa = np.where(known, qa_raw, 1).astype(np.uint16)
    sat = np.where(known, sat_raw, 0).astype(np.uint16)
    masks = {
        name: (qa & (1 << bit)) != 0
        for bit, name in enumerate(["fill", "dilated_cloud", "cirrus", "cloud", "shadow", "snow"])
    }
    masks["water"] = (qa & 128) != 0
    masks["terrain_occlusion"] = (sat & (1 << 11)) != 0
    masks["qa_known"] = known
    masks["clear"] = known & ((qa & 63) == 0) & ~masks["terrain_occlusion"]
    if quality.get("mask_water", False):
        masks["clear"] &= ~masks["water"]
    for i in range(1, 8):
        masks[f"saturated_b{i}"] = known & ((sat & (1 << (i - 1))) != 0)
    masks["saturated_b9"] = known & ((sat & 256) != 0)
    masks["saturation_any"] = known & ((sat & 383) != 0)
    # QA_RADSAT L8/9 does not provide B10/B11 saturation bits.
    masks["thermal_saturation_known"] = np.zeros(qa.shape, dtype=bool)
    return masks


def preprocess_optical(raw, scene, quality):
    product = scene["product"]
    if product not in {"L2", "TOA"}:
        raise ValueError("Expected C2 L2 DN or calibrated TOA")
    shapes = {np.asarray(a).shape for a in raw.values()}
    if len(shapes) != 1 or len(next(iter(shapes))) != 2:
        raise ValueError("Bands must share a two-dimensional grid")
    masks = qa_masks(raw, quality)
    shape = masks["clear"].shape
    scaled, valid, units, scaling = {}, {}, {}, {}
    aerosol_valid = np.ones(shape, bool)
    if product == "L2":
        aerosol_raw = np.asarray(raw.get("SR_QA_AEROSOL", np.full(shape, np.nan)))
        known = np.isfinite(aerosol_raw) & (aerosol_raw >= 0)
        aerosol = np.where(known, aerosol_raw, 1).astype(np.uint16)
        aerosol_valid = (
            known
            & ((aerosol & 1) == 0)
            & (((aerosol >> 6) & 3) <= quality.get("max_aerosol_level", 3))
        )
        masks["aerosol_valid"] = aerosol_valid
        masks["aerosol_interpolated"] = (aerosol & 32) != 0
        masks["aerosol_retrieval_valid"] = (aerosol & 2) != 0
    for i, (band, name) in enumerate(OPTICAL.items(), start=2):
        source = band if product == "L2" else f"B{i}"
        array = np.asarray(raw.get(source, np.full(shape, np.nan)), dtype=float)
        factor, offset = (0.0000275, -0.2) if product == "L2" else (1.0, 0.0)
        support = np.isfinite(array) & ((array > 0) if product == "L2" else True)
        scaled[name] = np.where(support, array * factor + offset, np.nan)
        valid[name] = masks["clear"] & aerosol_valid & support
        if quality.get("exclude_saturated", True):
            valid[name] &= ~masks[f"saturated_b{i}"]
        units[name] = "surface_reflectance" if product == "L2" else "toa_reflectance"
        scaling[name] = dict(source_band=source, factor=factor, offset=offset, units=units[name])
    return dict(
        values=scaled,
        valid=valid,
        masks=masks,
        units=units,
        scaling=scaling,
        optical_valid=np.logical_and.reduce(list(valid.values())),
    )


def kelvin_to_celsius(values):
    return np.asarray(values, dtype=float) - 273.15


def preprocess(raw, scene, quality):
    evidence = {n.removeprefix("evidence_"): a for n, a in raw.items() if n.startswith("evidence_")}
    raw = {n: a for n, a in raw.items() if not n.startswith("evidence_")}
    result = preprocess_optical(raw, scene, quality)
    if evidence:
        result["evidence"] = preprocess({**raw, **evidence}, scene, quality)["values"]
    shape = result["optical_valid"].shape
    missing = np.full(shape, np.nan)
    thermal_names = ["lst_k"] if scene["product"] == "L2" else ["bt_b10_k", "bt_b11_k"]
    if scene["product"] == "L2":
        supported = scene.get("processing_level") == "L2SP"
        for source, (factor, unit) in AUXILIARY.items():
            array = np.asarray(raw.get(source, missing), dtype=float)
            result["values"][source] = np.where(
                supported & np.isfinite(array) & (array >= 0), array * factor, np.nan
            )
            result["units"][source] = unit
            result["scaling"][source] = dict(
                source_band=source, factor=factor, offset=0, units=unit
            )
        dn = np.asarray(raw.get("ST_B10", missing), dtype=float)
        support = supported & np.isfinite(dn) & (dn > 0)
        result["values"]["lst_k"] = np.where(support, dn * 0.00341802 + 149.0, np.nan)
        values = result["values"]
        valid = support & result["masks"]["clear"]
        valid &= values["ST_QA"] <= quality["max_st_qa_k"]
        valid &= values["ST_CDIST"] >= quality["min_cloud_distance_km"]
        valid &= values["ST_EMIS"] >= quality["min_emissivity"]
        valid &= values["ST_EMSD"] <= quality["max_emissivity_sd"]
        result["valid"]["lst_k"] = valid
        result["scaling"]["lst_k"] = dict(
            source_band="ST_B10", factor=0.00341802, offset=149.0, units="K"
        )
    else:
        for band, name in [("B10", "bt_b10_k"), ("B11", "bt_b11_k")]:
            value = np.asarray(raw.get(band, missing), dtype=float)
            support = np.isfinite(value) & (value > 0)
            result["values"][name] = np.where(support, value, np.nan)
            result["valid"][name] = result["masks"]["clear"] & support
            result["scaling"][name] = dict(source_band=band, factor=1.0, offset=0.0, units="K")
    for name in thermal_names:
        result["units"][name] = "K"
    result["thermal_valid"] = np.logical_and.reduce([result["valid"][n] for n in thermal_names])
    return result
