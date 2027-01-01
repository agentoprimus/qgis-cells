"""Takes the pictures for the web page inside the real QGIS. The valley is made up: a river, and a bridge that blocks it in the height model."""
import os, math, tempfile, traceback, numpy as np
from osgeo import gdal, osr
from qgis.core import *
from qgis.PyQt.QtCore import QEventLoop, QPoint, Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QDockWidget, QToolBar
from qgis.utils import iface, loadPlugin, plugins, startPlugin, updateAvailablePlugins
OUT = os.environ['OUT']; T = tempfile.mkdtemp(); W, H = 130, 90
def wait(ms=300): e = QEventLoop(); QTimer.singleShot(ms, e.quit); e.exec()
def main():
    w = iface.mainWindow(); w.resize(1360, 820); updateAvailablePlugins(); loadPlugin('cell_editor'); startPlugin('cell_editor'); p = plugins['cell_editor'].panel; c = iface.mapCanvas()
    y, x = np.mgrid[0:H, 0:W].astype(float); rng = np.random.default_rng(4); mid = 45 + 12 * np.sin(x / 21) + 4 * np.sin(x / 9); off = np.abs(y - mid); z = 212 - x * .018 + np.minimum(off, 40) ** 1.25 * .16 + 2.2 * np.sin(x / 15 + y / 11) * np.clip((off - 6) / 12, 0, 1); z = np.where(off < 3.2, 210.6 - x * .018, z)
    n = rng.normal(0, 1, (H, W)); n = (n + np.roll(n, 1, 0) + np.roll(n, 1, 1) + np.roll(n, (1, 1), (0, 1))) / 4; z += n * .09; road = np.abs(x - 72 - (y - 45) * .12) < 1.6; z = np.where(road, np.maximum(z, 215.2 + n * .05), z); z = np.round(z, 2).astype('f4')
    f = T + '/valley.tif'; d = gdal.GetDriverByName('GTiff').Create(f, W, H, 1, gdal.GDT_Float32); d.SetGeoTransform((512000, 2, 0, 5403000, 0, -2)); s = osr.SpatialReference(); s.ImportFromEPSG(25832); d.SetProjection(s.ExportToWkt()); d.GetRasterBand(1).SetNoDataValue(-9999); d.GetRasterBand(1).WriteArray(z); d = None
    l = QgsRasterLayer(f, 'valley'); ramp = QgsGradientColorRamp(QColor('#2f6f9f'), QColor('#8a6a4c'), False, [QgsGradientStop(.10, QColor('#7fb3c8')), QgsGradientStop(.18, QColor('#8fb573')), QgsGradientStop(.45, QColor('#d9d492')), QgsGradientStop(.75, QColor('#c49a63'))]); r = QgsSingleBandPseudoColorRenderer(l.dataProvider(), 1); r.setClassificationMin(208); r.setClassificationMax(227); r.createShader(ramp); l.setRenderer(r)
    QgsProject.instance().addMapLayer(l); QgsProject.instance().setCrs(l.crs()); iface.setActiveLayer(l); plugins['cell_editor'].action.trigger(); wait()
    for k in w.findChildren(QDockWidget):
        if k is not p and k.objectName() != 'Layers': k.hide()
    for k in w.findChildren(QToolBar): k.setVisible(k.objectName() in ('mFileToolBar', 'mMapNavToolBar'))
    wait(500); p.edit.click()
    def px(row, col): q = c.getCoordinateTransform().transform(QgsPointXY(512000 + 2 * (col + .5), 5403000 - 2 * (row + .5))); return QPoint(round(q.x()), round(q.y()))
    def click(row, col, b=Qt.MouseButton.LeftButton, m=Qt.KeyboardModifier.NoModifier): QTest.mouseMove(c.viewport(), px(row, col)); QTest.mouseClick(c.viewport(), b, m, px(row, col)); wait(60)
    def view(row, col, rows): a = c.width() / c.height(); h = rows; v = rows * a; c.setExtent(QgsRectangle(512000 + 2 * (col - v / 2), 5403000 - 2 * (row + h / 2), 512000 + 2 * (col + v / 2), 5403000 - 2 * (row - h / 2))); c.refresh(); c.waitWhileRendering(); wait(700)
    m = int(round(float(mid[0, 72]))); view(45, 65, 90); c.grab().save(OUT + '/before.png')
    view(m, 73, 13); click(m, 68, m=Qt.KeyboardModifier.ShiftModifier); p.modes.button(2).click(); e = [(m - 3.5, 69.5), (m - 3.5, 75.5), (m + 3.5, 75.5), (m + 3.5, 69.5)]; c.grab().save(OUT + '/close-before.png')
    for q in e[:3]: click(*q)
    QTest.mouseMove(c.viewport(), px(*e[3])); wait(); c.grab().save(OUT + '/close-drawing.png'); click(*e[3]); click(*e[3], Qt.MouseButton.RightButton); iface.messageBar().clearWidgets(); QTest.mouseMove(c.viewport(), px(m, 72)); wait(500); c.grab().save(OUT + '/close-after.png'); w.grab().save(OUT + '/page-window.png')
    p.store(target=T + '/valley edited.tif'); iface.messageBar().clearWidgets(); p.edit.isChecked() and p.edit.click(); view(45, 65, 90); c.grab().save(OUT + '/after.png')
def go():
    try: main()
    except BaseException: open(OUT + '/pictures-error.txt', 'w').write(traceback.format_exc())
    os._exit(0)
QTimer.singleShot(1500, go); dog = QTimer(); dog.setSingleShot(True); dog.timeout.connect(lambda: os._exit(3)); dog.start(100000)
