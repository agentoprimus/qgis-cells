"""Can a real click on the map canvas be tested in this QGIS? Writes a small grid, shows it, clicks a cell, edits the file's copy."""
import sys, os, tempfile, numpy as np
from osgeo import gdal, osr
from qgis.core import QgsApplication, QgsRasterLayer, QgsProject, Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapToolEmitPoint
from qgis.PyQt.QtCore import Qt, QT_VERSION_STR
from qgis.PyQt.QtTest import QTest
gdal.UseExceptions()
app = QgsApplication([], True); app.initQgis(); print('QGIS', Qgis.QGIS_VERSION, 'Qt', QT_VERSION_STR, 'GDAL', gdal.__version__, 'numpy', np.__version__, 'platform', app.platformName())
p = os.path.join(tempfile.mkdtemp(), 'g.tif'); d = gdal.GetDriverByName('GTiff').Create(p, 20, 10, 1, gdal.GDT_Float32); d.SetGeoTransform((1000, 5, 0, 2000, 0, -5)); s = osr.SpatialReference(); s.ImportFromEPSG(32633); d.SetProjection(s.ExportToWkt())
g = np.arange(200, dtype='f4').reshape(10, 20) + .25; d.GetRasterBand(1).WriteArray(g); d.GetRasterBand(1).SetNoDataValue(-9999); d = None
l = QgsRasterLayer(p, 'g'); assert l.isValid(); QgsProject.instance().addMapLayer(l)
c = QgsMapCanvas(); c.setDestinationCrs(l.crs()); c.setLayers([l]); c.resize(800, 500); c.show(); c.setExtent(l.extent()); c.refresh(); c.waitWhileRendering(); app.processEvents()
got = []; tool = QgsMapToolEmitPoint(c); tool.canvasClicked.connect(lambda pt, b: got.append((pt.x(), pt.y()))); c.setMapTool(tool)
want = (7, 3); xy = QgsPointXY(1000 + 5 * (want[0] + .5), 2000 - 5 * (want[1] + .5)); px = c.getCoordinateTransform().transform(xy)
QTest.mouseClick(c.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px.toQPointF().toPoint()); app.processEvents()
assert len(got) == 1, got
cell = int((got[0][0] - 1000) / 5), int((2000 - got[0][1]) / 5); v, ok = l.dataProvider().sample(QgsPointXY(*got[0]), 1)
print('clicked', cell, 'value', v, ok); assert cell == want and ok and v == g[3, 7]
img = c.grab().save(os.path.join(os.getcwd(), 'canvas.png')); print('picture', img); print('PROBE OK'); sys.stdout.flush(); os._exit(0)
