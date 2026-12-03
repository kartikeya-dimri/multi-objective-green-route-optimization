# multi-objective-green-route-optimization

This GIS project compares walking and cycling routes in a selected area of Bengaluru using the [Helsinki Green Paths methodology](https://doi.org/10.5334/jors.400). Given an origin, a destination, a travel mode, and a departure time defaulting to the current time, the planner will show the fastest route alongside distinct alternatives generated for greenery, land surface temperature, and air quality.

## Run the greenery route planner

The interactive prototype currently supports walking, cycling, travel time, and Dynamic World greenery in central Bengaluru. Run it from the project directory with Python 3.10 or later:

```sh
PYTHONPATH=src python3 -B -m green_routes.api.server
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), click a starting point and destination inside the outlined area, choose walking or cycling, and select **Find routes**. Select a route card to highlight it on the map. Press Ctrl+C in the terminal to stop the server. The map tiles and Leaflet library require internet access. The current graph is stored in `data/processed/central-bengaluru.dynamic-world.json`; the Step 1 and Step 2 commands below describe how to rebuild it if the local data are missing.

Greenery is the time-weighted share of vegetation cover within 25 m of route segments, estimated from Dynamic World satellite imagery. Routes use fixed travel speeds and mapped access, so travel times are estimates.

## Traffic stress research integration

This branch integrates the decision tables from [LTS-OSM](https://github.com/mbonsma/LTS-OSM) for cycling and the 2024 [Pedestrian Level of Traffic Stress report](https://rosap.ntl.bts.gov/view/dot/77204/dot_77204_DS1.pdf#page=32) for walking. The server enriches the greenery graph from `data/raw/central-bengaluru.osm.json` at startup. The route cards report the percentage of constituent segments with a score. A maximum segment score is shown only when all segments in the route are classified. The route API identifies whether crossings were evaluated.

The cycling classifier applies the repository's mixed-traffic rules, source rule order, facility branches, and intersection maximum rule where required inputs are available. It treats missing speed, lane count, facility width, and parking information as unknown, rather than applying the upstream implementation's regional defaults. It also leaves side-specific separated tracks unclassified until the direction of travel can be established. The pedestrian classifier implements report Tables 4–13, including the minimum crossing score for inaccessible curb ramps. A posted `maxspeed` is used as an estimate of prevailing speed when present. The report's effective sidewalk, shoulder and buffer widths, traffic volume, and crossing treatments are needed for many table entries. Generic OSM `width` is not treated as sidewalk width. When sidewalk sides or crossing inputs are ambiguous, scores remain unknown.

For alternatives, Dijkstra searches for the fastest path within each LTS threshold from 1 through 4, including classified bicycle intersection nodes and classified pedestrian crossing nodes. It only offers a traffic-stress alternative when its required segment and crossing scores are available. This threshold approach is a project routing choice. The reports provide facility scores rather than a travel-time penalty. Existing fastest and greenery routes remain available and disclose incomplete LTS coverage. The crossing evaluator accepts explicit inputs, but pedestrian crossing tags in this extract do not supply enough detail to classify them. Routes shown from the existing greenery search do not have a full intersection evaluation.

In the current central Bengaluru extract, **891 of 4,957 cycling segments** and **0 of 8,235 walking segments** have sufficient mapped inputs under these conservative rules. These are segment counts, not lengths. Consequently, a trip may have no fully classified low-stress route. The results are research prototypes and have not been validated against Bengaluru field conditions. The upstream code contains some differences between executable conditions and rule descriptions. This branch follows the executable conditions where implemented and keeps unavailable inputs unscored.

## Proposed architecture

```mermaid
flowchart LR
    OSM["OpenStreetMap<br/>Bengaluru street network"] --> Builder["Graph builder<br/>Walking and cycling access<br/>Travel time by mode"]
    Green["Greenery<br/>Dynamic World<br/>Annual composite"] --> Updater
    Heat["Surface temperature<br/>Copernicus and ECOSTRESS<br/>Profiles by departure hour"] --> Updater
    Air["Air quality<br/>Google Air Quality API or OpenAQ<br/>Daily PM₂.₅ at 06:00 IST"] --> Updater
    Updater["Graph updater<br/>Assign environmental estimates<br/>to street segments"] --> Graph
    Builder --> Graph["Routing graph<br/>Travel time and environmental<br/>estimates by segment"]
    Graph --> Router["Routing service<br/>Fastest and weighted routes<br/>Remove near-duplicates"]
    Router <-->|Routing API| Planner["Route planner<br/>Origin, destination, mode, departure time<br/>Fastest and numbered alternatives"]
```

## Routing criteria and refresh schedule

| Criterion | Street segment measure and source | Project refresh |
| --- | --- | --- |
| Greenery | Maximize the percentage of surrounding land classified as trees, grass, or shrub and scrub. Use the 10 m [Dynamic World V1 collection](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1) in Google Earth Engine. Start with a 25 m buffer on each side of the street centerline. | Annually, using a composite of valid observations from the preceding 12 months. Sentinel-2 revisits roughly every 2–5 days, with fewer usable observations under clouds. |
| Surface temperature | Minimize estimated land surface temperature (°C) around the segment at the departure hour. Use [Copernicus Land Surface Temperature Daily Cycle v3](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/clms/bio-geophysical-parameters/temperature-and-reflectance/land-surface-temperature/lst-daily-cycle_global_3km_10daily_v3.html) for the roughly 3 km background and [NASA ECOSTRESS L2T LSTE v2](https://developers.google.com/earth-engine/datasets/catalog/NASA_ECOSTRESS_L2T_LSTE_V2) for 70 m observations. | Select the matching hour on every request. Refresh the background with each roughly 10-day Copernicus release and recalibrate local temperature differences annually from available quality-screened ECOSTRESS imagery. |
| Air quality | Minimize estimated PM₂.₅ concentration (µg/m³). With a Google basemap, use numeric data from the [Google Maps Air Quality API](https://developers.google.com/maps/documentation/air-quality/overview) at roughly 500 m resolution and display India's AQI for context. With an OpenStreetMap basemap, use hourly [OpenAQ measurements](https://docs.openaq.org/resources/measurements#hours) at Bengaluru CPCB/KSPCB stations, interpolate their daily PM₂.₅ means onto the route network, and display PM₂.₅. | Daily at 06:00 IST, using the previous local day's hourly PM₂.₅ values. Display the observation date. |

The temperature estimate combines the regional median for the departure hour with local temperature differences learned from quality-screened ECOSTRESS scenes for comparable hours and seasons. Evaluate those differences on held-out images and offer temperature-based alternatives where coverage supports them. Label the result as typical surface temperature for the departure hour. Copernicus reports each composite within two days of the end of its observation window. [Copernicus daily-cycle manual](https://land.copernicus.eu/en/technical-library/product-user-manual-land-surface-temperature-10-daily-version-3/@@download/file#page=13)

The [Dynamic World explorer](https://dynamicworld.app/explore) rendered land-cover data for Bengaluru. A [NASA catalog search](https://cmr.earthdata.nasa.gov/search/granules.json?collection_concept_id=C2076090826-LPCLOUD&point=77.5946%2C12.9716&temporal=2024-01-01T00%3A00%3A00Z%2C2026-12-02T23%3A59%3A59Z&page_size=1000) found 195 distinct ECOSTRESS overpasses whose footprints cover a point in central Bengaluru. Clear-sky coverage over the study area still needs checking. The [public Google Air Quality demo](https://storage.googleapis.com/gmp-maps-demos/airquality/index.html) returned India's AQI and PM₂.₅ at local sample points. The project's history requests still need testing with credentials from a billing-enabled project. [Google API billing requirements](https://developers.google.com/maps/documentation/air-quality/usage-and-billing)

## Routing methodology

Use Dijkstra’s least-cost path algorithm on a directed OpenStreetMap graph that respects walking and cycling access and direction restrictions. Snap the origin and destination to segments eligible for the selected mode. For edge $e$, base travel time is $t_e=\ell_e/v_{e,m}$ in seconds, where $\ell_e$ is length in metres and $v_{e,m}$ is speed in metres per second. Use 4.5 km/h for walking and 15 km/h for cycling as initial speed assumptions.

For environmental criterion $k$, minimize the sum of the edge costs along the path:

$$C_{e,k}(s)=t_e\bigl(1+s\,p_{e,k}\bigr),\qquad P^*_{k,s}=\arg\min_P\sum_{e\in P}C_{e,k}(s).$$

This is the environmental impedance function from [Helle et al. (2023), Equation 1](https://doi.org/10.5334/jors.400). Each search uses one environmental criterion and a fixed sensitivity $s$. All edge costs are nonnegative. The environmental penalty accumulates with time spent on each edge.

| Criterion | Edge value | Penalty $p_{e,k}$ |
| --- | --- | --- |
| Greenery | Vegetated fraction $G_e$ within 25 m of the street centerline | $1-G_e$ |
| Surface temperature | Typical land surface temperature in °C for the local departure hour | Normalized temperature |
| Air quality | Previous local day’s mean PM₂.₅ in µg/m³ | Normalized PM₂.₅ |

Normalize temperature and PM₂.₅ with `clip((value − P5) / (P95 − P5), 0, 1)`. Estimate the 5th and 95th percentiles from valid, length-weighted segment values in a representative reference period for the study area. Use fixed, versioned bounds across route requests. If the percentiles coincide, use the reference minimum and maximum. Skip the criterion when the reference values are constant or when the valid-data subgraph has no feasible path. For a request, use one temperature profile and one daily PM₂.₅ layer throughout the search.

1. Run Dijkstra at $s=0$ on the full eligible graph to find **Fastest**. Then run it for each available criterion at $s \in \{0.5,1,2,4,8\}$ using edges with valid values for that criterion. With full coverage, this produces up to 16 paths before filtering. The sensitivity values are starting parameters for Bengaluru and will be checked on sample trips for both modes.
2. Remove identical edge sequences. Among candidates with complete data, discard alternatives that another candidate matches or improves on travel time and every cumulative environmental penalty $\sum_e t_e p_{e,k}$, with at least one strict improvement. Always retain **Fastest**.
3. Process the remaining paths by increasing actual travel time. Skip a path if its shared street length divided by the union of street lengths is at least 90% with an already retained path. Return up to three numbered alternatives, with extra minutes relative to **Fastest** and time-weighted averages of the original environmental values. Mark a route metric as unavailable if the route lacks complete data for it.

The candidate set comes from separate time–environment trade-offs for the three criteria. The route response can contain fewer alternatives when the searches converge on the same streets.

## Implementation plan

1. **Build the street network and fastest-route baseline.** Define a bounded central Bengaluru study area. Import OpenStreetMap streets, apply walking and cycling access and direction rules, and build the directed graph. Verify fastest routes for both modes on real origin–destination pairs, including a case where access rules change the route.
2. **Add greenery and generate the first alternatives.** Export a 12-month Dynamic World composite for the study area, compute vegetation cover within 25 m of each segment, and attach it to the graph. Implement the sensitivity sweep, duplicate filtering, and route summaries. Check that selected test trips show the expected trade-off between extra minutes and greenery.
3. **Integrate temperature and air quality.** Check ECOSTRESS clear-sky coverage and evaluate local temperature estimates on held-out scenes. Attach temperature by departure hour. Build the daily PM₂.₅ layer from the air-quality source compatible with the selected basemap, and verify coverage and timestamps before enabling it. Store the source date and coverage for each layer and exercise the missing-data rules.
4. **Connect the API and planner.** Return route geometry, travel time, extra minutes, and environmental metrics from the Python backend. Build a browser UI for origins, destinations, mode, and departure time. Display the fastest and numbered alternatives, with unavailable metrics clearly marked.
5. **Validate the full workflow.** Run a fixed set of Bengaluru trips for both modes. Record travel-time differences, environmental gains, route overlap, and layer availability. Verify the annual greenery, roughly 10-day regional temperature, and daily 06:00 IST PM₂.₅ refresh processes.

## Folder structure

```text
config/                      Study area, routing settings, and layer refresh settings
data/
  raw/                       Local source downloads and GIS exports
  processed/                 Build outputs used by routing
src/green_routes/
  layers/                    Environmental layer preparation and segment attribution
  network/                   OpenStreetMap import, graph construction, and snapping
  routing/                   Edge costs, Dijkstra searches, and alternative filtering
  api/                       Route request and response handling
web/                         Browser route planner
tests/                       Routing, data-layer, and end-to-end checks
outputs/                     Existing prototype and project result exports
```

## Step 1 baseline

The pilot covers central Bengaluru from 77.579°E to 77.606°E and 12.965°N to 12.985°N, including Cubbon Park and Vidhana Soudha. The [pilot config](config/central-bengaluru.json) sets the bounds, mode speeds, and a 100 m maximum snapping distance. The December 3, 2026 OpenStreetMap extract produced 8,116 nodes and 9,460 street segments. [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)

The [four verified routes](outputs/step-1-fastest-routes.geojson) can be opened as a vector layer in QGIS. Distances and times cover the routes between the snapped endpoints.

| Trip | Walking | Cycling |
| --- | --- | --- |
| Vidhana Soudha area to Cubbon Park metro | 1.23 km, 16 min 21 sec | 1.99 km, 7 min 59 sec |
| Lady Curzon Road, against the mapped cycling direction | 93 m, 1 min 14 sec | 621 m, 2 min 29 sec |

For the Lady Curzon Road case, the cycling route goes around the block because the segment is mapped as one-way. The walking route takes the direct segment. The baseline handles static segment and barrier access, mapped separate sidewalks, and one-way rules. Travel times use fixed mode speeds. Turn restrictions, conditional access, and delays at crossings are outside this baseline. [Lady Curzon Road in OpenStreetMap](https://www.openstreetmap.org/way/23515741)

Build and run the baseline from the project directory with Python 3.10 or later. The source JSON and graph are cached locally under `data/`.

```sh
# Fetch the public extract if it is absent.
curl -fsSL 'https://api.openstreetmap.org/api/0.6/map.json?bbox=77.579,12.965,77.606,12.985' \
  -o data/raw/central-bengaluru.osm.json

PYTHONPATH=src python3 -B -m green_routes build \
  --osm data/raw/central-bengaluru.osm.json \
  --config config/central-bengaluru.json \
  --output data/processed/central-bengaluru.graph.json

# Coordinates are longitude, latitude. Change --mode to bike to compare.
PYTHONPATH=src python3 -B -m green_routes route \
  --graph data/processed/central-bengaluru.graph.json \
  --origin 77.60397314 12.98071566 --destination 77.60425586 12.98150244 \
  --mode walk

PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

## Step 2 greenery routes

The greenery command scores pixels whose centres fall within 25 m of each street segment in a projected raster. A segment receives a greenery estimate when at least 80% of sampled pixels have valid class labels. Routes report the time-weighted mean greenery, extra minutes, and source metadata. The fastest route remains available when greenery data are missing, and the sensitivity sweep uses segments with usable estimates.

Use [the Earth Engine export script](src/green_routes/layers/export_dynamic_world.js) in the [Earth Engine Code Editor](https://code.earthengine.google.com/) and start the Drive export from **Tasks**. Earth Engine requires a registered Google Cloud project with the Earth Engine API enabled and permission to use it. The planner accepts the exported GeoTIFF locally. [Earth Engine access requirements](https://developers.google.com/earth-engine/guides/access) · [GeoTIFF export documentation](https://developers.google.com/earth-engine/guides/exporting_images)

The [Dynamic World validation routes](outputs/step-2-dynamic-world-routes.geojson) use the 10 m annual composite exported on December 3, 2026. The composite used 31 input scenes from December 1, 2025 up to December 1, 2026 and supplied usable greenery estimates for all 9,460 segments. Both trips kept the same fastest route as the [earlier Esri validation run](outputs/step-2-greenery-routes.geojson).

| Validation trip | Fastest greenery | Alternative greenery | Extra time |
| --- | ---: | ---: | ---: |
| Walk, Vidhana Soudha area to Cubbon Park metro, Alternative 1 | 23.11% | 69.45% | 57 sec |
| Walk, Vidhana Soudha area to Cubbon Park metro, Alternative 2 | 23.11% | 75.51% | 3 min 10 sec |
| Cycle, Vidhana Soudha area to Bengaluru Aquarium area, Alternative 1 | 9.46% | 18.63% | 23 sec |

Install the raster dependencies with Python 3.12 or later. Save the Earth Engine export as `data/raw/central-bengaluru-dynamic-world.tif` and use the matching date range under `--period`.

```sh
python3 -m pip install -r requirements-gis.txt

PYTHONPATH=src python3 -B -m green_routes attribute-greenery \
  --graph data/processed/central-bengaluru.graph.json \
  --raster data/raw/central-bengaluru-dynamic-world.tif --source dynamic-world \
  --period '2025-12-01 to 2026-12-01 (exclusive)' \
  --output data/processed/central-bengaluru.dynamic-world.json

PYTHONPATH=src python3 -B -m green_routes route --greenery \
  --graph data/processed/central-bengaluru.dynamic-world.json \
  --origin 77.5900021 12.9772093 --destination 77.598434 12.9807351 --mode walk
```

## Step 3 temperature and air quality

### Surface temperature

The [ECOSTRESS export script](src/green_routes/layers/export_ecostress.js) produced 84 tiles across 71 distinct overpasses for the November–February pilot. The audit mosaics tiles from the same orbit, requires usable retrievals in at least 70% of the pilot street pixels, and learns local offsets relative to each pass's pilot median. It evaluates the offsets on separate overpasses from the same time block. [NASA ECOSTRESS dataset](https://developers.google.com/earth-engine/datasets/catalog/NASA_ECOSTRESS_L2T_LSTE_V2)

| Local time | Clear passes | Scored holdouts | Error with local offsets | Error using a regional value alone |
| --- | ---: | ---: | ---: | ---: |
| 00:00–05:59 IST | 16 | 3 | 1.53 °C | 1.57 °C |
| 06:00–11:59 IST | 10 | 2 | 0.46 °C | 0.50 °C |
| 12:00–17:59 IST | 6 | 0 | — | — |
| 18:00–23:59 IST | 3 | 0 | — | — |

The overnight and morning offsets cover all 9,460 segments and gave small improvements on the held-out passes. Afternoon and evening temperature routing needs more observations. The combined temperature layer awaits authenticated access to the regional Copernicus median and observation fractions. The November 21, 2026 regional product is listed as `c_gls_LST10-DC_202611210000_GLOBE_GEO_V3.0.1_nc`, and the unauthenticated download returned HTTP 401. When the product is available locally, the command interpolates the adjacent UTC hourly medians at the departure time in IST. [Copernicus product](https://land.copernicus.eu/en/products/temperature-and-reflectance/daily-land-surface-temperature-global-v3-0-3km) · [Copernicus authentication](https://documentation.dataspace.copernicus.eu/APIs/Token.html)

```sh
PYTHONPATH=src python3 -B -m green_routes audit-temperature \
  --graph data/processed/central-bengaluru.dynamic-world.json \
  --ecostress data/raw/central-bengaluru-ecostress-winter-qc.tif \
  --output data/processed/ecostress-winter-audit.json

# Run after obtaining the Copernicus NetCDF.
PYTHONPATH=src python3 -B -m green_routes attribute-temperature \
  --graph data/processed/central-bengaluru.air-quality-2026-11-29.json \
  --ecostress data/raw/central-bengaluru-ecostress-winter-qc.tif \
  --copernicus data/raw/c_gls_LST10-DC_202611210000_GLOBE_GEO_V3.0.1.nc \
  --departure '2026-11-29T09:00:00+05:30' \
  --output data/processed/central-bengaluru.environment.json
```

### Air quality

The [historical validation routes](outputs/step-3-archived-air-quality-routes.geojson) include dated PM₂.₅ estimates for November 29, 2026. Four of eight tracked CPCB/KSPCB stations had at least 18 valid hours that day. We used inverse-distance-squared interpolation at segment midpoints and fixed the scaling bounds using the six earlier days with adequate station coverage. [OpenAQ public measurement archive](https://docs.openaq.org/aws/about)

The archived pilot range was 49.16–56.10 µg/m³, with a 25.14 µg/m³ station holdout MAE. The authenticated [OpenAQ validation routes](outputs/step-3-openaq-routes-2026-12-02.geojson) use December 2, 2026 measurements from six stations with 21–22 valid hourly readings each. They provide PM₂.₅ estimates for all 9,460 segments. The pilot range was 28.75–29.66 µg/m³, with an 8.92 µg/m³ station holdout MAE. For both snapshots, the estimates are included for context and air-quality ranking stays disabled because the holdout error exceeds the modeled spatial range. [OpenAQ API keys](https://docs.openaq.org/using-the-api/api-key)

The API command reads `OPENAQ_API_KEY` from the environment or the Git-ignored `.env` in the project root. The run on December 3, 2026 verified the previous-day fetch. Scheduled execution at 06:00 IST remains part of the planner setup.

```sh
PYTHONPATH=src python3 -B -m green_routes attribute-air-quality \
  --graph data/processed/central-bengaluru.dynamic-world.json \
  --archive data/raw/openaq --date 2026-11-29 \
  --output data/processed/central-bengaluru.air-quality-2026-11-29.json

# With OPENAQ_API_KEY set locally or in .env, refresh using the previous day in IST.
PYTHONPATH=src python3 -B -m green_routes attribute-air-quality \
  --graph data/processed/central-bengaluru.dynamic-world.json --openaq-api \
  --reference-graph data/processed/central-bengaluru.air-quality-2026-11-29.json \
  --output data/processed/central-bengaluru.air-quality.json

PYTHONPATH=src python3 -B -m green_routes route --environment \
  --graph data/processed/central-bengaluru.air-quality-2026-11-29.json \
  --origin 77.5900021 12.9772093 --destination 77.598434 12.9807351 --mode walk
```
