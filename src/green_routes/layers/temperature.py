"""Validate ECOSTRESS offsets and combine them with a Copernicus daily cycle."""

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import re

import numpy as np
import rasterio
from rasterio.warp import transform

from green_routes.layers.air_quality import IST, reference_bounds, with_penalty


PERIODS = ("00–05 IST", "06–11 IST", "12–17 IST", "18–23 IST")
MIN_SCENE_COVERAGE = 0.7
MIN_TRAINING_OBSERVATIONS = 4
CLMS_FRACTION_MINIMUM = 0.3
BAND_PATTERN = re.compile(r"^(\d{4}_\d{2}_\d{2}_\d{6})_(\d+)_")


def pixel_locations(graph, raster):
    edges = graph["segments"]
    nodes = graph["nodes"]
    points = [tuple((a + b) / 2 for a, b in zip(nodes[str(edge["start"])], nodes[str(edge["end"])]))
              for edge in edges]
    lons, lats = zip(*points)
    xs, ys = transform("EPSG:4326", raster.crs, lons, lats)
    rows, cols = rasterio.transform.rowcol(raster.transform, xs, ys)
    return (np.asarray(rows), np.asarray(cols))


def fit_ecostress(graph, path):
    orbits = defaultdict(list)
    with rasterio.open(path) as raster:
        if raster.crs is None or not raster.crs.is_projected:
            raise ValueError("Expected the projected ECOSTRESS stack from the Earth Engine export.")
        edge_pixels = pixel_locations(graph, raster)
        if (min(edge_pixels[0]) < 0 or max(edge_pixels[0]) >= raster.height
                or min(edge_pixels[1]) < 0 or max(edge_pixels[1]) >= raster.width):
            raise ValueError("The ECOSTRESS export does not contain all segment midpoints.")
        pilot_pixels = tuple(np.unique(np.column_stack(edge_pixels), axis=0).T)
        for band, description in enumerate(raster.descriptions, start=1):
            match = BAND_PATTERN.match(description or "")
            if not match:
                raise ValueError("Missing ECOSTRESS acquisition date or orbit in a GeoTIFF band description.")
            stamp = datetime.strptime(match[1], "%Y_%m_%d_%H%M%S").replace(tzinfo=timezone.utc)
            temperatures = raster.read(band, masked=True).astype("float32").filled(np.nan) - 273.15
            orbits[int(match[2])].append((stamp, temperatures))

    bins = defaultdict(list)
    for tiles in orbits.values():
        stamp = min(tile[0] for tile in tiles)
        mosaic = tiles[0][1].copy()
        for _, tile in tiles[1:]:
            mosaic = np.where(np.isfinite(mosaic), mosaic, tile)
        sample = mosaic[pilot_pixels]
        if np.isfinite(sample).mean() >= MIN_SCENE_COVERAGE:
            regional = float(np.nanmedian(sample))
            bins[stamp.astimezone(IST).hour // 6].append((stamp, mosaic - regional, regional))

    models = {}
    audit = []
    for index, period in enumerate(PERIODS):
        scenes = sorted(bins[index], key=lambda scene: scene[0])
        if len(scenes) < 7:
            audit.append({"period": period, "clear_passes": len(scenes), "usable": False})
            continue
        holdouts = [scene for i, scene in enumerate(scenes) if i % 5 == 1]
        training = [scene for i, scene in enumerate(scenes) if i % 5 != 1]
        train_offsets = np.stack([offset for _, offset, _ in training])
        enough = np.isfinite(train_offsets).sum(axis=0) >= MIN_TRAINING_OBSERVATIONS
        model = np.full(train_offsets.shape[1:], np.nan)
        model[enough] = np.nanmedian(train_offsets[:, enough], axis=0)
        errors = []
        baseline_errors = []
        for _, observed, _ in holdouts:
            valid = np.isfinite(observed[pilot_pixels]) & np.isfinite(model[pilot_pixels])
            if valid.mean() >= MIN_SCENE_COVERAGE:
                measured = observed[pilot_pixels][valid]
                errors.append(float(np.mean(np.abs(measured - model[pilot_pixels][valid]))))
                baseline_errors.append(float(np.mean(np.abs(measured))))
        mae = float(np.mean(errors)) if errors else None
        baseline_mae = float(np.mean(baseline_errors)) if errors else None
        values = model[edge_pixels]
        coverage = float(np.isfinite(values).mean())
        usable = len(errors) >= 2 and coverage >= MIN_SCENE_COVERAGE and mae < baseline_mae
        audit.append({"period": period, "clear_passes": len(scenes), "training_passes": len(training),
                      "scored_holdouts": len(errors), "segment_coverage": coverage, "offset_mae_c": mae,
                      "regional_only_mae_c": baseline_mae, "usable": usable})
        if usable:
            reference = [(float(offset_value + regional), edge["length_m"])
                         for _, offset, regional in training
                         for offset_value, edge in zip(offset[edge_pixels], graph["segments"])
                         if np.isfinite(offset_value)]
            models[index] = (values, reference_bounds(reference))

    return models, {"source": "NASA ECOSTRESS L2T LSTE V002", "orbit_count": len(orbits),
                    "masked_pixel_threshold": MIN_SCENE_COVERAGE, "periods": audit}


def copernicus_hours(path, bounds, utc_time):
    """Read and interpolate two UTC median slots from a local LST10-DC NetCDF."""
    hour = utc_time.hour + utc_time.minute / 60
    earlier, fraction = divmod(hour, 1)
    bands = [int(earlier) + 1, (int(earlier) + 1) % 24 + 1]
    path = Path(path).resolve()
    with (rasterio.open(f'NETCDF:"{path}":MEDIAN') as temperatures,
          rasterio.open(f'NETCDF:"{path}":FRAC_VALID_OBS') as quality):
        if temperatures.count != 24 or quality.count != 24 or temperatures.transform != quality.transform:
            raise ValueError("Expected 24 aligned UTC slots in a Copernicus LST10-DC product.")
        # Sample the grid cells that contain the corners and centre of this compact pilot.
        west, east, south, north = (bounds[key] for key in ("west", "east", "south", "north"))
        points = [(lon, lat) for lon in (west, (west + east) / 2, east)
                  for lat in (south, (south + north) / 2, north)]
        rows, cols = rasterio.transform.rowcol(temperatures.transform, *zip(*points))
        cells = set(zip(rows, cols))
        if any(not (0 <= row < temperatures.height and 0 <= col < temperatures.width) for row, col in cells):
            raise ValueError("The Copernicus NetCDF does not cover the study area.")
        medians = []
        for band in (bands if fraction else bands[:1]):
            valid = []
            for row, col in cells:
                window = rasterio.windows.Window(int(col), int(row), 1, 1)
                kelvin = temperatures.read(band, window=window, masked=True)[0, 0]
                observed = quality.read(band, window=window, masked=True)[0, 0]
                if not (np.ma.is_masked(kelvin) or np.ma.is_masked(observed)):
                    observed = observed * quality.scales[band - 1] + quality.offsets[band - 1]
                    kelvin = kelvin * temperatures.scales[band - 1] + temperatures.offsets[band - 1]
                    if observed >= CLMS_FRACTION_MINIMUM and 240 <= kelvin <= 350:
                        valid.append(float(kelvin - 273.15))
            if not valid:
                raise ValueError(f"No adequately observed Copernicus cells for UTC hour {band - 1:02d}.")
            medians.append(float(np.median(valid)))
    return medians[0] if len(medians) == 1 else medians[0] + fraction * (medians[1] - medians[0])


def attribute_temperature(graph, stack, copernicus, departure):
    stamp = datetime.fromisoformat(departure)
    local = stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)
    if local.month not in {11, 12, 1, 2}:
        raise ValueError("The current ECOSTRESS calibration covers November–February.")
    models, audit = fit_ecostress(graph, stack)
    period = local.hour // 6
    if period not in models:
        raise ValueError(f"No validated local temperature model for {PERIODS[period]}.")
    prefix = re.search(r"LST10-DC_(\d{8})", Path(copernicus).name)
    if not prefix:
        raise ValueError("Use the original Copernicus LST10-DC filename to identify the composite date.")
    composite = datetime.strptime(prefix[1], "%Y%m%d").date()
    if composite > local.date():
        raise ValueError("Use a Copernicus composite starting on or before the requested departure date.")
    offsets, (low, high) = models[period]
    regional = copernicus_hours(copernicus, graph["config"]["bounds"], local.astimezone(timezone.utc))
    values = [float(offset + regional) if np.isfinite(offset) else None for offset in offsets]
    penalties = with_penalty(values, low, high)
    return {
        **graph,
        "segments": [{**edge, "surface_temperature_c": value, "temperature_penalty": penalty}
                     for edge, value, penalty in zip(graph["segments"], values, penalties)],
        "temperature": {"sources": ["Copernicus LST10-DC v3", audit["source"]],
                        "departure_ist": local.isoformat(), "copernicus_period_start": composite.isoformat(),
                        "background_c": regional, "local_model": audit["periods"][period],
                        "reference": {"p05": low, "p95": high}},
    }
