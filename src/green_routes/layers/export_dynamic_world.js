// Run in the Google Earth Engine Code Editor and start the export from Tasks.
// Change the exclusive end date to produce a new annual composite.
var end = ee.Date('2026-12-01');
var start = end.advance(-1, 'year');
var pilot = ee.Geometry.Rectangle([77.579, 12.965, 77.606, 12.985], null, false);
var region = pilot.buffer(100).bounds();

var labels = ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
    .filterBounds(region)
    .filterDate(start, end)
    .select('label')
    .mode()
    .unmask(255)
    .toUint8();

Export.image.toDrive({
  image: labels,
  description: 'central-bengaluru-dynamic-world',
  fileNamePrefix: 'central-bengaluru-dynamic-world',
  region: region,
  crs: 'EPSG:32643',
  scale: 10,
  fileFormat: 'GeoTIFF',
  formatOptions: {noData: 255}
});
