# Multi-objective green route optimization

This GIS project compares walking and cycling routes in central Bengaluru by **estimated travel time** and **surrounding greenery**. Given an origin, destination and travel mode, the application displays the fastest route and up to three distinct alternatives that explore the trade-off between travel time and greenery. The user chooses among the routes.

The application combines OpenStreetMap street data with a Dynamic World satellite-derived land-cover composite. Its weighted routing approach is adapted from [Helsinki Green Paths](https://doi.org/10.5334/jors.400). The final application scope is greenery and time; surface temperature, air quality, noise and traffic stress are not used by the planner.

## Run the application

From the project directory, with Python 3.10 or later:

```sh
PYTHONPATH=src python3 -B -m green_routes.api.server
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Select an origin and a destination inside the outlined study area by clicking the map or entering latitude and longitude and selecting **Set** for each point. Choose walking or cycling, and select **Find routes**. Select a route card to highlight it. Press Ctrl+C to stop the server. The map tiles and Leaflet library require internet access.

### Suggested demo trips

These examples were checked against the local Dynamic World graph described below. Coordinates are **latitude, longitude**, matching the order shown by the planner. Enter each coordinate pair in the corresponding field and select **Set**, or zoom in and click near each location on the map. Small differences in clicks can change the snapped street and results.

| Mode | Starting point (latitude, longitude) | Destination (latitude, longitude) |
| --- | --- | --- |
| Walking | [12.97721, 77.59000](https://www.openstreetmap.org/?mlat=12.97721&mlon=77.59000#map=18/12.97721/77.59000) | [12.98074, 77.59843](https://www.openstreetmap.org/?mlat=12.98074&mlon=77.59843#map=18/12.98074/77.59843) |
| Cycling | [12.97000, 77.58400](https://www.openstreetmap.org/?mlat=12.97000&mlon=77.58400#map=18/12.97000/77.58400) | [12.98074, 77.59843](https://www.openstreetmap.org/?mlat=12.98074&mlon=77.59843#map=18/12.98074/77.59843) |

The links show the locations on OpenStreetMap for reference; enter or select them separately in the planner. The same destination makes the walking and cycling examples easy to compare.

| Mode and route | Estimated time | Distance | Surrounding greenery | Extra time |
| --- | ---: | ---: | ---: | ---: |
| Walking: Fastest | 16 min 21 sec | 1.23 km | 23.11% | — |
| Walking: Alternative 1 | 17 min 18 sec | 1.30 km | 69.42% | 57 sec |
| Walking: Alternative 2 | 19 min 31 sec | 1.46 km | 75.49% | 3 min 10 sec |
| Cycling: Fastest | 11 min 41 sec | 2.92 km | 1.44% | — |
| Cycling: Alternative 1 | 13 min 2 sec | 3.26 km | 30.66% | 1 min 21 sec |

The table shows rounded values from the routing response; the interface rounds times and greenery to whole numbers. Both examples illustrate estimated surrounding land-cover greenery, rather than observed street-level views. A later graph update or different map click may change these results.

#### Additional cycling demo: Hudson Circle to Vidhana Soudha

This trip provides a larger greenery gain for a small time increase. The location names describe nearby landmarks, rather than exact addresses.

| Endpoint | Coordinates (latitude, longitude) |
| --- | --- |
| Start: Hudson Circle area | [12.96677, 77.58737](https://www.openstreetmap.org/?mlat=12.96677&mlon=77.58737#map=18/12.96677/77.58737) |
| Destination: Vidhana Soudha area | [12.97984, 77.59284](https://www.openstreetmap.org/?mlat=12.97984&mlon=77.59284#map=18/12.97984/77.59284) |

Choose **Cycling** and enter these exact coordinates to reproduce the following results on the current graph:

| Route | Estimated time | Distance | Surrounding greenery | Extra time |
| --- | ---: | ---: | ---: | ---: |
| Fastest | 11 min 7 sec | 2.78 km | 1.81% | — |
| Alternative 1 | 11 min 29 sec | 2.87 km | 35.08% | 23 sec |

The alternative increases estimated greenery by **33.27 percentage points** for approximately **23 seconds** of extra travel time. The interface rounds route times to whole minutes, so both may display as 11 minutes; the extra time is rounded separately.

The server expects `data/processed/central-bengaluru.dynamic-world.json`. Raw and processed data are Git-ignored, so a fresh checkout requires the graph to be rebuilt using the steps below. No API key is needed to run the planner with an existing graph. Earth Engine access is required to create a new Dynamic World export.

## Architecture

```mermaid
flowchart LR
    OSM["OpenStreetMap<br/>Street network and access tags"] --> Builder["Graph builder<br/>Walking and cycling access<br/>Segment lengths"]
    DW["Dynamic World<br/>Annual land-cover composite<br/>Google Earth Engine"] --> Green["Greenery processor<br/>25 m segment buffers<br/>Vegetated fraction"]
    Builder --> Green
    Green --> Graph["Routing graph<br/>Segment length, access<br/>and greenery"]
    Graph --> Router["Routing service<br/>Dijkstra searches and<br/>alternative filtering"]
    Router <-->|Routing API| UI["Route planner<br/>Origin, destination and mode<br/>Fastest and alternatives"]
```

## Study area and data

The pilot covers 77.579°E to 77.606°E and 12.965°N to 12.985°N, including Cubbon Park and Vidhana Soudha. The [configuration](config/central-bengaluru.json) defines this boundary, the assumed speeds and a maximum snapping distance of 100 m.

| Data | Use | Refresh |
| --- | --- | --- |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Street segments, connectivity, and mapped walking/cycling access and direction | Re-download and rebuild the graph when the network needs updating. |
| [Dynamic World V1](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1) | 10 m land-cover labels used to estimate greenery around each segment | Use a 12-month composite; refresh approximately annually by manually exporting and rebuilding the attributed graph. Refreshing is not automated. |

The documented OSM extract from 3 December 2026 contains 8,116 nodes and 9,460 street segments. The documented Dynamic World export uses 31 scenes from 1 December 2025 to 1 December 2026, exclusive, and supplied usable greenery estimates for all 9,460 segments.

## Methodology

### 1. Build the street graph

The OSM extract is converted into a directed graph whose segments store their lengths and eligible modes and directions. The planner uses mapped static access, barriers, separate sidewalks and one-way rules. For a request it snaps each selected point to the nearest eligible segment within 100 m, then splits the affected segments for that request. Routes measure distance and time between the snapped locations.

The assumed travel speeds are **4.5 km/h for walking** and **15 km/h for cycling**. For segment $e$, its estimated time is $t_e=\ell_e/v_m$, where $\ell_e$ is its length and $v_m$ is the speed for the selected mode.

### 2. Attach greenery to street segments

The Earth Engine [export script](src/green_routes/layers/export_dynamic_world.js) selects the most frequent Dynamic World land-cover label at each pixel over a year. The greenery processor samples pixel centres within **25 m** of each segment in a projected coordinate system. Trees, grass, and shrub and scrub are treated as green. For segment $e$:

$$G_e=\frac{\text{number of valid green pixels in the buffer}}{\text{number of valid pixels in the buffer}}.$$

The result is a fraction between 0 and 1. A segment needs at least **80% valid pixel coverage** to receive a score. The score represents surrounding land cover: it is not a street-level view, shade measurement or assessment of vegetation quality.

### 3. Generate routes

The application first uses Dijkstra's least-cost path algorithm on eligible segments to find the **Fastest** route. It then repeats the search with a penalty for time spent in less-green surroundings:

$$C_e(s)=t_e\left[1+s(1-G_e)\right], \qquad P^*(s)=\arg\min_P\sum_{e\in P} C_e(s).$$

Here $G_e$ is segment greenery and $s$ controls sensitivity to greenery. At $s=0$, the cost is travel time. For alternatives, the implementation tries $s\in\{0.5,1,2,4,8\}$. A larger sensitivity penalizes less-green segments more strongly, potentially favoring a longer route. This nonnegative environmental impedance follows the form described in [Helle et al. (2023), Equation 1](https://doi.org/10.5334/jors.400); the sensitivities are project starting values, not calibrated Bengaluru preferences. The weighted cost is a search score, not the displayed travel time.

Greenery-based searches use only segments with valid greenery values. The fastest route can still use segments without them. When a route lacks complete greenery data, its displayed greenery is unavailable.

### 4. Filter and compare routes

The application removes duplicate edge sequences and candidate alternatives dominated by another candidate in travel time and cumulative greenery penalty $\sum_e t_e(1-G_e)$, with at least one strict improvement. It always keeps Fastest. It then processes remaining candidates by increasing travel time, skipping a route when its shared street length divided by the union of street lengths is at least 90% with an already retained route. Up to three alternatives are returned; fewer may be available when searches yield identical or similar paths.

This sensitivity sweep generates candidate trade-offs; it does not enumerate the complete Pareto frontier. There is no user-set maximum detour.

The displayed greenery is the **time-weighted mean segment greenery**:

$$\text{Route greenery (\%)}=100\times\frac{\sum_{e\in P}t_eG_e}{\sum_{e\in P}t_e}.$$

Each route card displays estimated time, distance, greenery percentage and extra time relative to Fastest. The cumulative penalty used for routing and the displayed average greenery are distinct measures.

## Build or refresh the data

### Build the OSM graph

```sh
curl -fsSL 'https://api.openstreetmap.org/api/0.6/map.json?bbox=77.579,12.965,77.606,12.985' \
  -o data/raw/central-bengaluru.osm.json

PYTHONPATH=src python3 -B -m green_routes build \
  --osm data/raw/central-bengaluru.osm.json \
  --config config/central-bengaluru.json \
  --output data/processed/central-bengaluru.graph.json
```

### Export and attach greenery

Open the [Dynamic World export script](src/green_routes/layers/export_dynamic_world.js) in the [Earth Engine Code Editor](https://code.earthengine.google.com/), adjust the exclusive end date if refreshing, and start the Drive export from **Tasks**. Earth Engine requires a registered Google Cloud project with the Earth Engine API enabled and appropriate access. Download the GeoTIFF to `data/raw/central-bengaluru-dynamic-world.tif`. See [Earth Engine access](https://developers.google.com/earth-engine/guides/access) and [image exports](https://developers.google.com/earth-engine/guides/exporting_images).

Install the GIS dependencies with Python 3.12 or later, then attribute the graph. Update the period argument to match the export:

```sh
python3 -m pip install -r requirements-gis.txt

PYTHONPATH=src python3 -B -m green_routes attribute-greenery \
  --graph data/processed/central-bengaluru.graph.json \
  --raster data/raw/central-bengaluru-dynamic-world.tif --source dynamic-world \
  --period '2025-12-01 to 2026-12-01 (exclusive)' \
  --output data/processed/central-bengaluru.dynamic-world.json
```

The same steps can refresh greenery later; the current application reads the resulting local graph at startup.

## Validation and limitations

The [baseline routes](outputs/step-1-fastest-routes.geojson) include walking and cycling examples, including a mapped one-way street that produces a cycling detour. The [Dynamic World validation routes](outputs/step-2-dynamic-world-routes.geojson) record these sample trade-offs:

| Trip | Fastest greenery | Alternative greenery | Extra time |
| --- | ---: | ---: | ---: |
| Walk, Vidhana Soudha area to Cubbon Park metro, Alternative 1 | 23.11% | 69.45% | 57 sec |
| Walk, Vidhana Soudha area to Cubbon Park metro, Alternative 2 | 23.11% | 75.51% | 3 min 10 sec |
| Cycle, Vidhana Soudha area to Bengaluru Aquarium area, Alternative 1 | 9.46% | 18.63% | 23 sec |

These are model outputs, not field-validated measures of visible greenery. The 10 m land-cover resolution, classification errors and 25 m buffer can misrepresent individual streets. Routing depends on OSM coverage and fixed speeds; turn restrictions, conditional access, crossing delays, slopes and live traffic are not modeled. The study area is limited to central Bengaluru, and selected points can be up to 100 m from the snapped street; off-network access is not included in route time or distance.

Run the automated checks with:

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

## Project structure

```text
config/                      Study area and routing settings
data/raw/                    Local OSM and raster inputs (Git-ignored)
data/processed/              Locally built routing graphs (Git-ignored)
src/green_routes/network/    OSM import and graph construction
src/green_routes/layers/     Land-cover export and segment attribution
src/green_routes/routing/    Dijkstra search and alternative filtering
src/green_routes/api/        Local route API and web server
web/                         Browser route planner
tests/                       Automated checks
outputs/                     Example routes and prototype outputs
```
