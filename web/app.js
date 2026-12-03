const colors = ['#246f4a', '#d99848', '#527fad', '#a16ba7'];
const endpoints = { origin: null, destination: null };
let choosing = 'origin';
let map;
let bounds;
let routeLayer;
let markers = {};
let routes = [];
let requestId = 0;
const message = document.querySelector('#message');
const form = document.querySelector('#route-form');
const findButton = document.querySelector('#find-button');
const routeList = document.querySelector('#route-list');

function setMessage(text) { message.textContent = text; }

function setChoosing(which) {
  choosing = which;
  for (const name of ['origin', 'destination']) {
    document.querySelector(`#${name}-button`).classList.toggle('active', name === which);
  }
  const label = which === 'origin' ? 'starting point' : 'destination';
  document.querySelector('#map-hint').textContent = `Click the map to choose your ${label}.`;
  document.querySelector('#map-help').textContent = `Select a ${label} on the map`;
}

function clearRoutes() {
  requestId += 1;
  routes = [];
  routeLayer.clearLayers();
  routeList.replaceChildren();
  document.querySelector('#results').hidden = true;
  findButton.disabled = !(endpoints.origin && endpoints.destination);
  findButton.firstChild.textContent = 'Find routes ';
  setMessage('');
}

function setPoint(which, latlng) {
  clearRoutes();
  endpoints[which] = [latlng.lng, latlng.lat];
  document.querySelector(`#${which}-label`).textContent = `${latlng.lat.toFixed(5)}, ${latlng.lng.toFixed(5)}`;
  if (markers[which]) map.removeLayer(markers[which]);
  const icon = L.divIcon({ className: `map-marker ${which}`, html: which === 'origin' ? 'A' : 'B', iconSize: [30, 30], iconAnchor: [15, 15] });
  markers[which] = L.marker(latlng, { icon, keyboard: false }).addTo(map);
  findButton.disabled = !(endpoints.origin && endpoints.destination);
  if (which === 'origin' && !endpoints.destination) setChoosing('destination');
  else if (which === 'destination' && !endpoints.origin) setChoosing('origin');
  else if (endpoints.origin && endpoints.destination) {
    document.querySelector('#map-hint').textContent = 'Ready to find routes. Select a point to change it.';
    document.querySelector('#map-help').textContent = 'Choose Find routes to compare options';
  }
}

function duration(seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  return `${minutes} min`;
}

function selectRoute(index) {
  routeLayer.clearLayers();
  routes.forEach((feature, i) => {
    if (i === index) return;
    L.geoJSON(feature, { style: { color: colors[i], weight: 5, opacity: .65 } }).addTo(routeLayer);
  });
  L.geoJSON(routes[index], { style: { color: '#fff', weight: 10, opacity: .95 } }).addTo(routeLayer);
  L.geoJSON(routes[index], { style: { color: colors[index], weight: 6, opacity: 1 } }).addTo(routeLayer);
  document.querySelectorAll('.route-card').forEach((card, i) => {
    card.classList.toggle('selected', i === index);
    card.setAttribute('aria-pressed', String(i === index));
  });
}

function showRoutes(collection) {
  routes = collection.features;
  routeList.replaceChildren();
  routes.forEach((feature, index) => {
    const p = feature.properties;
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'route-card';
    card.style.setProperty('--route-color', colors[index]);
    const extra = index ? `+${duration(p.extra_minutes * 60)}` : 'Shortest time';
    const green = p.greenery_percent == null ? 'Unavailable' : `${Math.round(p.greenery_percent)}% greenery`;
    card.innerHTML = `<span class="route-title"><span class="route-dot"></span><span></span><span class="duration"></span></span><span class="route-stats"><span></span><b></b><span></span></span>`;
    card.querySelector('.route-title span:nth-child(2)').textContent = p.label;
    card.querySelector('.duration').textContent = duration(p.duration_seconds);
    const stats = card.querySelectorAll('.route-stats > *');
    stats[0].textContent = `${(p.distance_m / 1000).toFixed(2)} km`;
    stats[1].textContent = green;
    stats[2].textContent = extra;
    const stress = document.createElement('span');
    stress.textContent = p.traffic_stress_mean == null ? 'Stress unavailable' : `Stress ${p.traffic_stress_mean.toFixed(1)}/4`;
    card.querySelector('.route-stats').append(stress);
    card.addEventListener('click', () => selectRoute(index));
    routeList.append(card);
  });
  document.querySelector('#route-count').textContent = `${routes.length} ${routes.length === 1 ? 'ROUTE' : 'ROUTES'}`;
  document.querySelector('#results').hidden = false;
  selectRoute(0);
  const props = routes[0].properties;
  const longSnaps = [];
  if (props.origin_snap_m >= 25) longSnaps.push(`start ${Math.round(props.origin_snap_m)} m`);
  if (props.destination_snap_m >= 25) longSnaps.push(`destination ${Math.round(props.destination_snap_m)} m`);
  if (longSnaps.length) {
    setMessage(`Route starts and ends on the nearest eligible mapped streets (${longSnaps.join(', ')} away). Access from your selected points is not included in the route or travel time.`);
  }
  const visible = L.geoJSON(collection);
  const routeBounds = visible.getBounds();
  for (const marker of Object.values(markers)) routeBounds.extend(marker.getLatLng());
  if (routeBounds.isValid()) map.fitBounds(routeBounds.pad(.18), { maxZoom: 16 });
  document.querySelector('#map-help').textContent = routes.length === 1 ? 'One distinct route found' : 'Select a route to compare';
}

async function initialize() {
  if (typeof L === 'undefined') throw new Error('The map library could not load. Check your internet connection and reload.');
  const response = await fetch('/api/config');
  if (!response.ok) throw new Error('Could not load the study area.');
  const config = await response.json();
  const b = config.bounds;
  bounds = L.latLngBounds([b.south, b.west], [b.north, b.east]);
  map = L.map('map', { zoomControl: true }).fitBounds(bounds.pad(.12));
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>' }).addTo(map);
  L.rectangle(bounds, { color: '#6d956c', weight: 2, opacity: .75, fillOpacity: 0, dashArray: '6 6', interactive: false }).addTo(map);
  routeLayer = L.layerGroup().addTo(map);
  map.on('click', (event) => {
    if (!bounds.contains(event.latlng)) { setMessage('Choose a point inside the outlined study area.'); return; }
    setPoint(choosing, event.latlng);
  });
  document.querySelector('#origin-button').addEventListener('click', () => setChoosing('origin'));
  document.querySelector('#destination-button').addEventListener('click', () => setChoosing('destination'));
  form.querySelectorAll('input[name="mode"]').forEach(input => input.addEventListener('change', clearRoutes));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!endpoints.origin || !endpoints.destination) return;
    const thisRequest = ++requestId;
    findButton.disabled = true;
    findButton.firstChild.textContent = 'Finding routes… ';
    setMessage('');
    try {
      const response = await fetch('/api/routes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...endpoints, mode: form.elements.mode.value }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not find a route.');
      if (thisRequest === requestId) showRoutes(data);
    } catch (error) {
      if (thisRequest === requestId) { clearRoutes(); setMessage(error.message); }
    } finally {
      if (thisRequest === requestId) { findButton.disabled = false; findButton.firstChild.textContent = 'Find routes '; }
    }
  });
}

initialize().catch(error => setMessage(error.message));
