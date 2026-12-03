"""Attach greenery fractions from categorical land-cover GeoTIFFs."""

import numpy as np
import rasterio
from rasterio.warp import transform


SOURCES = {
    "dynamic-world": {
        "source": "Google / WRI Dynamic World V1",
        "source_url": "https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1",
        "license": "CC BY 4.0", "green_classes": [1, 2, 5], "valid_classes": list(range(9)),
    },
    "esri": {
        "source": "Esri / Impact Observatory Sentinel-2 Land Use/Land Cover",
        "source_url": "https://www.arcgis.com/home/item.html?id=e8858597dc3947678d17a4ab8f88705c",
        "license": "CC BY 4.0", "green_classes": [2, 11], "valid_classes": [1, 2, 4, 5, 7, 8, 9, 11],
    },
}
BUFFER_M = 25
MIN_VALID_FRACTION = 0.8


def segment_cover(labels, affine, start, end, source):
    """Sample pixel centres in a metric buffer and include off-raster pixels in coverage."""
    a, b = start, end
    inverse = ~affine
    min_col, min_row = inverse * (min(a[0], b[0]) - BUFFER_M, max(a[1], b[1]) + BUFFER_M)
    max_col, max_row = inverse * (max(a[0], b[0]) + BUFFER_M, min(a[1], b[1]) - BUFFER_M)
    cols = np.arange(int(np.floor(min_col)), int(np.ceil(max_col)))
    rows = np.arange(int(np.floor(min_row)), int(np.ceil(max_row)))
    x = affine.c + (cols[None, :] + 0.5) * affine.a
    y = affine.f + (rows[:, None] + 0.5) * affine.e
    dx, dy = b[0] - a[0], b[1] - a[1]
    fraction = np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / (dx ** 2 + dy ** 2), 0, 1)
    inside = (x - a[0] - fraction * dx) ** 2 + (y - a[1] - fraction * dy) ** 2 <= BUFFER_M ** 2
    total = np.count_nonzero(inside)
    if not total:
        return None, 0.0

    in_raster = ((rows[:, None] >= 0) & (rows[:, None] < labels.shape[0])
                 & (cols[None, :] >= 0) & (cols[None, :] < labels.shape[1]))
    row_indices, col_indices = np.nonzero(inside & in_raster)
    sampled = labels[rows[row_indices], cols[col_indices]].compressed()
    valid = np.isin(sampled, source["valid_classes"])
    coverage = float(np.count_nonzero(valid)) / total
    if coverage < MIN_VALID_FRACTION:
        return None, coverage
    green = np.isin(sampled[valid], source["green_classes"])
    return float(np.count_nonzero(green)) / np.count_nonzero(valid), coverage


def attribute_greenery(graph, raster_path, source_name, period):
    source = SOURCES[source_name]
    with rasterio.open(raster_path) as raster:
        if raster.count != 1 or raster.crs is None or not raster.crs.is_projected:
            raise ValueError("Expected a single-band land-cover GeoTIFF in a projected CRS.")
        affine = raster.transform
        if raster.crs.linear_units_factor[1] != 1 or affine.b or affine.d or affine.a <= 0 or affine.e >= 0:
            raise ValueError("Expected a north-up GeoTIFF in a CRS with metre units.")
        labels = raster.read(1, masked=True)
        nodes = graph["nodes"]
        lons, lats = zip(*nodes.values())
        xs, ys = transform("EPSG:4326", raster.crs, lons, lats)
        projected = dict(zip(nodes, zip(xs, ys)))

    segments = []
    for segment in graph["segments"]:
        start, end = (projected[str(segment[key])] for key in ("start", "end"))
        fraction, coverage = segment_cover(labels, affine, start, end, source)
        segments.append({**segment, "greenery_fraction": fraction, "greenery_coverage": coverage})
    if not any(segment["greenery_fraction"] is not None for segment in segments):
        raise ValueError("The greenery raster has no adequately covered street segments.")
    return {
        **graph, "segments": segments,
        "greenery": {**source, "period": period, "buffer_m": BUFFER_M, "min_valid_fraction": MIN_VALID_FRACTION},
    }
