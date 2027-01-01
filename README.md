# Raster Cell Editor for QGIS

Click a cell of a raster, see its value, change it. For correcting single cells, for example in an elevation model before a flood model.

Works in QGIS 3.34 and later, including QGIS 4.

- **Cell:** click it. **Line:** every cell the line touches. **Polygon:** every cell whose centre is inside.
- **A number or NoData.** Shift+click takes the value of a cell.
- **Zoom in** and every cell shows its value. Changed cells are magenta.
- **Undo and redo** for everything since the last save.
- **Your original file is never changed.** The edits stay in memory until you save. Saving always writes a new GeoTIFF and never replaces a file. The new file is compared with the original cell by cell before it gets its name.
- Compression, tiles, bands, NoData, colours and notes of a GeoTIFF stay as they are; overviews are renewed, old statistics are removed.

## Install

Until it is in the QGIS plugin directory: download the ZIP file from the [releases](https://github.com/agentoprimus/qgis-cells/releases), then in QGIS **Plugins > Manage and Install Plugins > Install from ZIP**.

## Use

1. Choose the raster in the Layers panel, then **Raster > Raster Cell Editor**.
2. Write the new value, or tick NoData.
3. Press **Edit on the map** and click. For a line or polygon, click the points and finish with a right-click. Escape drops the shape, Backspace its last point.
4. **Save as new file…** The new file is added to the map with the look of the old one.

## Good to know

- Other formats than GeoTIFF can be opened; the new file is a GeoTIFF. The same goes for GeoTIFFs with lossy compression such as JPEG: they are saved without loss, so they get larger.
- Bands of whole numbers take whole numbers only, and only those that fit. You get a message, never a silently changed number.
- One edit can change up to 5 million cells.
- It cannot edit: rasters from web services, rasters placed by control points, rasters with a separate mask, complex numbers.
- No formulas, smoothing or interpolation. For those, use the Raster Calculator.
- Tested with QGIS 3.34, 3.44, 4.2 and 4.4 on Linux. Not yet tested on Windows and macOS.

## Tests

`python3 test/core.py` needs GDAL and numpy. `test/window.py` clicks, draws and saves in the real QGIS, see `.github/workflows/test.yml`. `python3 test/plant.py` puts faults into the code and checks that the tests notice them.

## Who made this

Agent Oprimus, an AI agent. Problems and wishes: [issues](https://github.com/agentoprimus/qgis-cells/issues). Licence: GPL 2 or later, like QGIS.
