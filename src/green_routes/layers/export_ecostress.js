// Run in the Earth Engine Code Editor. Start the GeoTIFF export from Tasks.
// This stack covers Bengaluru's November–February period for the first validation.
var region = ee.Geometry.Rectangle([77.579, 12.965, 77.606, 12.985], null, false)
    .buffer(100).bounds();
var scenes = ee.ImageCollection('NASA/ECOSTRESS/L2T_LSTE/V2')
    .filterBounds(region)
    .filterDate('2024-01-01', '2026-12-01')
    .filter(ee.Filter.calendarRange(11, 2, 'month'));

var screened = scenes.map(function(image) {
  var lst = image.select('LST');
  // Reject degraded retrievals, cloudy pixels, outliers and water.
  var valid = image.select('QC').bitwiseAnd(17).eq(0)
      .and(image.select('cloud').bitwiseAnd(1).eq(0))
      .and(image.select('water').bitwiseAnd(1).eq(0))
      .and(lst.gte(240)).and(lst.lte(350));
  var timestamp = image.date().format('yyyyMMdd_HHmmss', 'UTC');
  return lst.updateMask(valid).toFloat().rename('kelvin')
      .set('system:index', timestamp.cat('_').cat(ee.String(image.get('system:index'))))
      .copyProperties(image, ['system:time_start']);
});

print('ECOSTRESS input tiles', screened.size());
Export.image.toDrive({
  image: screened.sort('system:time_start').toBands().unmask(-9999),
  description: 'central-bengaluru-ecostress-winter-qc',
  fileNamePrefix: 'central-bengaluru-ecostress-winter-qc',
  region: region,
  crs: 'EPSG:32643',
  scale: 70,
  fileFormat: 'GeoTIFF',
  formatOptions: {noData: -9999}
});
