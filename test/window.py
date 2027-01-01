"""Runs inside the real QGIS: qgis --code test/window.py, with cell_editor as a plugin. Clicks, draws, undoes and saves like a person; results in OUT."""
import os, sys, traceback, tempfile, hashlib, time
import numpy as np
from osgeo import gdal, osr
from qgis.core import Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsPointXY, QgsProject, QgsRasterLayer
from qgis.PyQt.QtCore import QEventLoop, QPoint, Qt, QTimer
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox
from qgis.utils import iface, loadPlugin, plugins, startPlugin, updateAvailablePlugins
gdal.UseExceptions(); OUT = os.environ['OUT']; log = open(OUT + '/window.txt', 'w', buffering=1); bad = 0; T = tempfile.mkdtemp(); N = Qt.KeyboardModifier.NoModifier; L, R = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
def ok(what, x, more=''):
    global bad; bad += not x; log.write(('ok   ' if x else 'BAD  ') + what + ('' if x else f'  {more}') + '\n'); log.flush()
def wait(ms=150):
    e = QEventLoop(); QTimer.singleShot(ms, e.quit); e.exec()
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
def shown(t, v, tb, msg, *a, **k):
    global bad; bad += 1; log.write('BAD  QGIS error: ' + str(msg) + '\n' + ''.join(traceback.format_exception(t, v, tb)))
import qgis.utils; qgis.utils.showException = shown
def main():
    log.write(f'QGIS {Qgis.QGIS_VERSION}\n'); iface.mainWindow().resize(1400, 850); updateAvailablePlugins(); ok('plugin loads', loadPlugin('cell_editor') and startPlugin('cell_editor')); P = plugins['cell_editor']; p = P.panel; c = iface.mapCanvas()
    f = T + '/dem.tif'; d = gdal.GetDriverByName('GTiff').Create(f, 40, 30, 2, gdal.GDT_Float32, ['COMPRESS=DEFLATE']); d.SetGeoTransform((500000, 10, 0, 5400000, 0, -10)); s = osr.SpatialReference(); s.ImportFromEPSG(32633); d.SetProjection(s.ExportToWkt()); y, x = np.mgrid[0:30, 0:40]; g = (400 + 30 * np.sin(x / 6) + 20 * np.cos(y / 5)).astype('f4')
    for b in (1, 2): d.GetRasterBand(b).SetNoDataValue(-9999); d.GetRasterBand(b).WriteArray(g * b)
    d = None; h = sha(f); l = QgsRasterLayer(f, 'dem'); QgsProject.instance().addMapLayer(l); iface.setActiveLayer(l); QgsProject.instance().setCrs(l.crs())
    def fit(): c.setExtent(l.extent() if c.mapSettings().destinationCrs() == l.crs() else c.mapSettings().layerExtentToOutputExtent(l, l.extent())); c.refresh(); c.waitWhileRendering(); wait(300)
    def px(row, col): q = p.transform(back=True).transform(QgsPointXY(500000 + 10 * (col + .5), 5400000 - 10 * (row + .5))); q = c.getCoordinateTransform().transform(q); return QPoint(round(q.x()), round(q.y()))
    def click(row, col, b=L, m=N): QTest.mouseMove(c.viewport(), px(row, col)); QTest.mouseClick(c.viewport(), b, m, px(row, col)); wait(30)
    def val(row, col, b=1): return float(p.grid.raw(b, row, col))
    P.action.trigger(); wait(400); ok('panel opens with the active raster', p.isVisible() and p.layer() is l); fit(); p.edit.click(); ok('editing starts', c.mapTool() is p.tool)
    click(3, 7); ok('no value given: nothing changes, a message', p.grid.count() == 0 and iface.messageBar().currentItem() is not None)
    p.value.setText('12,5'); click(3, 7); ok('click changes the cell', val(3, 7) == 12.5 and p.grid.count() == 1, val(3, 7)); ok('panel shows it', 'Row 4, column 8' in p.here.text() and '12.5' in p.here.text() and 'changed' in p.here.text(), p.here.text()); ok('counts one', p.state.text().startswith('1 changed cell,'), p.state.text())
    p.value.setText('abc'); click(5, 5); ok('not a number: nothing changes', p.grid.count() == 1)
    click(10, 10, m=Qt.KeyboardModifier.ShiftModifier); ok('shift takes the value and changes nothing', abs(float(p.value.text()) - g[10, 10]) < 1e-3 and p.grid.count() == 1, p.value.text())
    p.nodata.setChecked(True); click(4, 4); ok('NoData', p.grid.is_nodata(1, p.grid.raw(1, 4, 4)) and 'NoData' in p.here.text()); p.nodata.setChecked(False)
    p.value.setText('500'); p.modes.button(1).click(); click(20, 5); click(20, 15); click(20, 15, R); ok('line', all(val(20, i) == 500 for i in range(5, 16)) and val(20, 16) != 500 and val(19, 9) != 500 and p.grid.count() == 13, p.grid.count())
    p.value.setText('600'); p.modes.button(2).click(); [click(*q) for q in ((7.5, 19.5), (7.5, 30.5), (16.5, 30.5), (16.5, 19.5))]; c.grab().save(OUT + '/drawing.png'); click(16, 20, R); n = p.grid.count() - 13; ok('polygon', val(12, 25) == 600 and val(7, 25) != 600 and val(12, 31) != 600 and n == 99, n)
    click(1, 1); click(1, 5); QTest.keyClick(c.viewport(), Qt.Key.Key_Escape); wait(); click(9, 9, R); ok('Escape drops the shape', not p.tool.points and p.grid.count() == 13 + n)
    p.undo.click(); ok('undo takes the whole polygon back', p.grid.count() == 13 and val(12, 25) == g[12, 25]); p.redo.click(); ok('redo', p.grid.count() == 13 + n); QTest.keyClick(c.viewport(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier); wait(); ok('Ctrl+Z', p.grid.count() == 13, p.grid.count()); p.redo.click()
    iface.mainWindow().grab().save(OUT + '/window.png')
    img = c.grab().toImage(); q = px(12, 25); a = img.pixelColor(q); o = px(25, 25); z = img.pixelColor(o); ok('changed cells stand out', a.red() > a.green() + 60 and a.blue() > a.green() + 40 and abs(z.red() - z.green()) < 30, (a.name(), z.name()))
    p.bands.setBand(2); ok('band can be chosen', p.bands.count() == 2 and p.band() == 2, p.bands.count()); p.modes.button(0).click(); p.value.setText('7'); click(2, 2); ok('second band', val(2, 2, 2) == 7 and val(2, 2, 1) != 7); p.bands.setBand(1)
    # zoomed in: numbers
    r = l.extent(); r.scale(.22); c.setExtent(r); c.refresh(); c.waitWhileRendering(); wait(500); c.grab().save(OUT + '/numbers.png'); ok('numbers in the cells', p.marks.written > 20, p.marks.written); fit()
    # another map projection
    before = p.grid.count(); QgsProject.instance().setCrs(QgsCoordinateReferenceSystem('EPSG:3857')); wait(300); fit(); p.value.setText('1'); click(25, 33); ok('click with another map projection', val(25, 33) == 1 and p.grid.count() == before + 1, p.grid.count() - before)
    p.modes.button(2).click(); [click(*q) for q in ((22, 2), (22, 10), (28, 10), (28, 2))]; click(28, 2, R); ok('polygon with another map projection', val(25, 6) == 1 and val(21, 6) != 1 and val(25, 12) != 1); c.grab().save(OUT + '/mercator.png'); p.undo.click(); p.modes.button(0).click(); QgsProject.instance().setCrs(l.crs()); wait(200); fit()
    # leaving
    asked = []; real = QMessageBox.question; QMessageBox.question = lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.No)[1]; ok('closing QGIS asks about unsaved cells', p.blocker.allowExit() is False and 'changed cells in "dem"' in asked[0], asked)
    # saving
    warned = []; rw = QMessageBox.warning; QMessageBox.warning = lambda *a, **k: warned.append(a[2]); ok('not over the original', p.store(target=f) is False and 'never replaced' in warned[0] and sha(f) == h, warned); m = p.grid.count(); ok('edits still there', m == 13 + n + 2, m)
    t = T + '/new name.tif'
    def choose():
        w = QApplication.activeModalWidget()
        if not isinstance(w, QFileDialog): return QTimer.singleShot(200, choose)
        asked.append(w.selectedFiles()[0]); w.findChild(QLineEdit).setText(t); w.accept()
    os.environ.get('NATIVE') or QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True); QTimer.singleShot(500, choose); p.save.click(); wait(300); ok('suggests a free name', asked[-1].endswith('dem edited.tif'), asked[-1]); ok('file is there', os.path.exists(t), warned)
    want = np.stack([g, g * 2]); want[0, 3, 7] = 12.5; want[0, 4, 4] = -9999; want[0, 20, 5:16] = 500; want[0, 25, 33] = 1; want[1, 2, 2] = 7; got = gdal.Open(t).ReadAsArray(); k = got[0] == 600; ok('saved values', k.sum() == n and ((got == want) | np.stack([k, k & False])).all()); ok('original unchanged', sha(f) == h)
    ok('new layer is chosen, same look', p.layer().source() == t and p.layer().renderer().type() == l.renderer().type() and p.grid.count() == 0 and not p.save.isEnabled()); ok('closing is free now', p.blocker.allowExit() is True)
    p.value.setText('3'); click(0, 0); ok('editing goes on in the new layer', val(0, 0) == 3); asked.clear(); QgsProject.instance().removeMapLayer(p.layer().id()); wait(); ok('removing a layer asks first', len(asked) == 1 and 'is being removed' in asked[0], asked); ok('QGIS goes on', p.layer() is l)
    QgsProject.instance().removeAllMapLayers(); wait(); ok('no layer left: nothing to edit', p.layer() is None and p.grid is None and p.bands.count() == 0); p.edit.click(); wait(); ok('editing needs a raster', not p.edit.isChecked())
    l = QgsRasterLayer(f, 'again'); QgsProject.instance().addMapLayer(l); wait(300); ok('a layer added while the panel is open', p.layer() is l and p.bands.count() == 2, (p.layer(), p.bands.count())); fit(); p.edit.click(); click(6, 6); ok('and can be edited', p.grid is not None and val(6, 6) == 3)
    # removing a layer: Yes, but the dialog is cancelled; asked again, then given up
    p.undo.click(); p.value.setText('8'); click(6, 7); asked.clear(); answers = [QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No]; QMessageBox.question = lambda *a, **k: (asked.append(a[2]), answers.pop(0))[1]; st = p.store; tried = []; p.store = lambda i, leaving=False: tried.append(i) is not None
    QgsProject.instance().removeMapLayer(l.id()); wait(); ok('a cancelled save is asked about again', len(asked) == 2 and len(tried) == 1, (asked, tried)); p.store = st; QMessageBox.question = lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.No)[1]
    # a smaller raster after hovering far out in a larger one; a raster without position; the dateline
    def add(name, w, h, gt, epsg, nd=None): f2 = f'{T}/{name}.tif'; d = gdal.GetDriverByName('GTiff').Create(f2, w, h, 1, gdal.GDT_Byte); gt and d.SetGeoTransform(gt); x = osr.SpatialReference(); epsg and (x.ImportFromEPSG(epsg), d.SetProjection(x.ExportToWkt())); nd is None or d.GetRasterBand(1).SetNoDataValue(nd); d = None; q = QgsRasterLayer(f2, name); QgsProject.instance().addMapLayer(q); wait(200); p.layers.setLayer(q); wait(); return q
    a = add('large', 900, 900, (0, 1, 0, 0, 0, -1), 32633, -9999); p.edit.isChecked() or p.edit.click(); p.look(QgsPointXY(880, -880)); b = add('none', 20, 20, None, None); p.edit.isChecked() or p.edit.click(); wait(); ok('switching to a smaller raster', p.at is None and p.layer() is b); p.layers.setLayer(a); wait(); p.ready(); p.look(QgsPointXY(3.5, -4.5)); ok('bytes with NoData -9999', 'Row 5, column 4: <b>0</b>' in p.here.text(), p.here.text())
    p.layers.setLayer(b); wait(); QgsProject.instance().setCrs(QgsCoordinateReferenceSystem()); c.setExtent(b.extent()); c.refresh(); c.waitWhileRendering(); wait(300); p.value.setText('9'); q = c.getCoordinateTransform().transform(QgsPointXY(3.5, b.extent().yMaximum() - 7.5)); QTest.mouseClick(c.viewport(), L, N, QPoint(round(q.x()), round(q.y()))); ok('raster without position: the clicked cell', p.grid.count() == 1 and val(7, 3) == 9, (b.extent().toString(), p.grid.count()))
    w_ = add('world', 360, 180, (-180, 1, 0, 90, 0, -1), 4326); p.edit.isChecked() or p.edit.click(); QgsProject.instance().setCrs(QgsCoordinateReferenceSystem('EPSG:3832')); wait(200); from qgis.core import QgsGeometry
    p.change(QgsGeometry.fromPolygonXY([[QgsPointXY(*z) for z in ((3000000, 0), (3600000, 0), (3600000, 500000), (3000000, 500000), (3000000, 0))]])); ok('over the dateline: refused', p.grid.count() == 0, p.grid.count()); p.change(QgsGeometry.fromPolygonXY([[QgsPointXY(*z) for z in ((1000000, 0), (1600000, 0), (1600000, 500000), (1000000, 500000), (1000000, 0))]])); ok('beside it: works', 15 <= p.grid.count() <= 40, p.grid.count())
    # the same over a raster in Web Mercator; long shapes without another projection are fine
    W = 20037508.34; m_ = add('mercator', 400, 400, (-W, W / 200, 0, W, 0, -W / 200), 3857); p.edit.isChecked() or p.edit.click(); far = lambda x0, x1: p.change(QgsGeometry.fromPolygonXY([[QgsPointXY(*z) for z in ((x0, 0), (x1, 0), (x1, 500000), (x0, 500000), (x0, 0))]])); far(3000000, 3600000); ok('over the dateline in Web Mercator: refused', p.grid.count() == 0, p.grid.count()); far(1000000, 1600000); ok('beside it: works', 15 <= p.grid.count() <= 60, p.grid.count()); p.undo.click()
    p.layers.setLayer(w_); wait(); p.ready(); p.undo.click(); QgsProject.instance().setCrs(w_.crs()); wait(200); p.change(QgsGeometry.fromPolylineXY([QgsPointXY(-100, 10.5), QgsPointXY(100, 10.5)])); ok('long line in the same projection', p.grid.count() == 201, p.grid.count())
    # QGIS was to close but stays open: ask again
    QMessageBox.question = lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1]; ok('agreed to close', p.blocker.allowExit() is True); wait(); ok('agreement ends when QGIS stays open', p.agreed is False and p.grid.count() == 201); QMessageBox.question = lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.No)[1]
    # the file changes on disk
    x = w_.source(); os.utime(x, (1, 1)); QMessageBox.question = lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1]; p.store(target=T + '/w2.tif'); ok('changed file: can start again', 'changed by another program' in asked[-1] and p.grid.count() == 0 and not os.path.exists(T + '/w2.tif'), asked[-1:]); p.value.setText('4'); p.change(QgsGeometry.fromPointXY(QgsPointXY(0.5, 10.5))); ok('and save', p.grid.count() == 1 and p.store(target=T + '/w2.tif') is True)
    p.value.setText('5'); p.change(QgsGeometry.fromPointXY(QgsPointXY(0.5, 10.5))); asked.clear(); ok('agreed to lose them', p.blocker.allowExit() is True and len(asked) == 1); QgsProject.instance().removeAllMapLayers(); wait(); ok('not asked twice', len([z for z in asked if 'world' in z or 'w2' in z]) == 1, asked)
    QMessageBox.question, QMessageBox.warning = real, rw; l = QgsRasterLayer(f, 'last'); QgsProject.instance().addMapLayer(l); wait(300); p.edit.isChecked() or p.edit.click(); iface.actionPan().trigger(); wait(); ok('another tool ends editing', not p.edit.isChecked()); P.action.trigger(); wait(); ok('button closes the panel', p.isHidden()); from qgis.utils import unloadPlugin; ok('unloads', unloadPlugin('cell_editor') is True); wait(300)
def go():
    global bad
    try: main()
    except BaseException: bad += 1; log.write('BAD  error\n' + traceback.format_exc())
    log.write(f'{bad} wrong\n'); log.close(); os._exit(0 if not bad else 1)
import faulthandler; trace = open(OUT + '/stuck.txt', 'w'); faulthandler.dump_traceback_later(140, file=trace)
def stuck(): QApplication.primaryScreen().grabWindow(0).save(OUT + '/stuck.png'); w = QApplication.activeModalWidget(); log.write(f'BAD  stuck at {w} {w.windowTitle() if w else None} {w.text() if hasattr(w, "text") else None}\n'); os._exit(2)
watch = QTimer(); watch.setSingleShot(True); watch.timeout.connect(stuck); watch.start(150000)
log.write('script started\n'); QTimer.singleShot(1500, go)
