import math, os
import numpy as np
from qgis.core import Qgis, QgsCoordinateTransform, QgsCsException, QgsGeometry, QgsMapLayerProxyModel, QgsMapLayerStyle, QgsPointXY, QgsProject, QgsProviderRegistry, QgsRasterLayer, QgsWkbTypes
from qgis.gui import QgsApplicationExitBlockerInterface, QgsMapCanvasItem, QgsMapLayerComboBox, QgsMapTool, QgsRasterBandComboBox, QgsRubberBand
from qgis.PyQt.QtCore import QPointF, QRectF, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QImage, QKeySequence, QPen, QPolygonF, QTransform
from qgis.PyQt.QtWidgets import QButtonGroup, QCheckBox, QDockWidget, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton, QRadioButton, QVBoxLayout, QWidget
try: from qgis.PyQt.QtGui import QAction
except ImportError: from qgis.PyQt.QtWidgets import QAction
from .core import B, Grid, Problem

NAME = 'Raster Cell Editor'
TEXT = {'no_bands': 'This raster has no bands.', 'no_position': 'This raster has no regular grid, for example because it is placed by control points. Please georeference it first.', 'complex': 'Rasters with complex numbers cannot be edited.', 'mask': 'This raster hides cells with a separate mask. That is not supported yet.',
        'signed': 'This raster holds signed bytes in an old form that this QGIS reads wrongly. It cannot be edited here.', 'shape': 'This shape crosses the edge of the map, so it is not clear which cells are meant. Please draw two smaller ones.', 'too_many': 'That is too many cells at once. The limit is {0:,}.', 'outside': 'That is outside the raster.', 'no_nodata': 'This band has no NoData value, so a cell cannot be set to NoData.', 'whole': 'This band holds whole numbers only.',
        'range': 'This band can hold values from {0} to {1}.', 'range_float': 'This band cannot hold that number.', 'exists': 'This file exists already: {0}\n\nExisting files are never replaced. Please choose another name.', 'ending': 'The name must end in .tif or .tiff.',
        'folder': 'This folder does not exist: {0}', 'changed': 'The original file has been changed by another program since you started, so your edits no longer fit it.', 'compare': 'The new file did not match the original plus your edits, so it was deleted. Nothing was saved. Your edits are still here.', 'stopped': 'Stopped. Nothing was saved. Your edits are still here.'}


def words(e): return TEXT[e.code].format(*e.values) if isinstance(e, Problem) else f'{type(e).__name__}: {e}'


def file_of(layer):
    """What GDAL has to open for a layer."""
    parts = QgsProviderRegistry.instance().decodeUri('gdal', layer.source()); p = parts.get('path') or ''
    return p if os.path.isfile(p) and not parts.get('layerName') and not parts.get('vsiPrefix') else layer.source().split('|')[0]


class Marks(QgsMapCanvasItem):
    """Edited cells in magenta; zoomed in far enough, the value of every cell in view."""
    def __init__(self, canvas, panel): super().__init__(canvas); self.canvas, self.panel = canvas, panel; self.setZValue(50); self.written = 0

    def boundingRect(self): return QRectF(0, 0, self.canvas.width(), self.canvas.height())

    def updatePosition(self): self.prepareGeometryChange(); self.setPos(0, 0)

    def paint(self, painter, *_):
        p = self.panel; g = p.grid; self.written = 0
        if g is None or not p.isVisible(): return
        try: to = p.transform(back=True)
        except Exception: return
        def at(row, col):
            a = g.gt; q = to.transform(QgsPointXY(a[0] + col * a[1] + row * a[2], a[3] + col * a[4] + row * a[5])); return self.toCanvasCoordinates(q)
        view = self.boundingRect(); band = p.band()
        try:
            for (b, br, bc), (_, m) in list(g.blocks.items()):
                if b != band: continue
                h, w = m.shape; c = [at(br * B + y, bc * B + x) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]; quad = QPolygonF(c)
                if not quad.boundingRect().intersects(view): continue
                t = QTransform(); ok = QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)]), quad, t)
                if isinstance(ok, tuple): ok, t = ok
                if not ok: continue
                px = np.zeros((h, w, 4), 'u1'); px[m] = (170, 0, 230, 165); data = px.tobytes(); img = QImage(data, w, h, w * 4, QImage.Format.Format_ARGB32)
                painter.save(); painter.setTransform(t, True); painter.drawImage(0, 0, img); painter.restore()
            self._numbers(painter, g, band, at, view)
        except Exception: return   # never disturb QGIS while it draws; the next refresh tries again

    def _numbers(self, painter, g, band, at, view):
        back = self.panel.transform(); pts = [back.transform(self.toMapCoordinates(q.toPoint())) for q in (view.topLeft(), view.topRight(), view.bottomLeft(), view.bottomRight())]
        from osgeo import gdal
        rc = [gdal.ApplyGeoTransform(g.inv, q.x(), q.y()) for q in pts]; c0, c1 = max(0, int(min(q[0] for q in rc))), min(g.width, math.ceil(max(q[0] for q in rc))); r0, r1 = max(0, int(min(q[1] for q in rc))), min(g.height, math.ceil(max(q[1] for q in rc)))
        if c0 >= c1 or r0 >= r1 or (c1 - c0) * (r1 - r0) > 2500: return
        a, b, d = at(r0, c0), at(r0, c0 + 1), at(r0 + 1, c0); wide, high = math.hypot(b.x() - a.x(), b.y() - a.y()), math.hypot(d.x() - a.x(), d.y() - a.y())
        if wide < 44 or high < 16: return
        f = QFont(); f.setPixelSize(int(min(13, high * .45, wide / 5))); painter.setFont(f)
        for r in range(r0, r1):
            for c in range(c0, c1):
                raw = g.raw(band, r, c); s = 'NoData' if g.is_nodata(band, raw) else f'{g.to_value(band, raw):.6g}'; q = [at(r + y, c + x) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
                painter.setPen(QPen(QColor(90, 90, 90, 110), 1)); painter.drawPolygon(QPolygonF(q)); m = QPointF(sum(z.x() for z in q) / 4, sum(z.y() for z in q) / 4); box = QRectF(m.x() - wide / 2, m.y() - high / 2, wide, high)
                n = painter.fontMetrics().horizontalAdvance(s) + 6; back_ = QRectF(m.x() - n / 2, m.y() - f.pixelSize() * .7, n, f.pixelSize() * 1.4); painter.fillRect(back_, QColor(255, 255, 255, 215)); painter.setPen(QColor(165, 0, 110) if g.edited(band, r, c) else QColor(20, 20, 20)); painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), s); self.written += 1


class Tool(QgsMapTool):
    def __init__(self, canvas, panel):
        super().__init__(canvas); self.panel = panel; self.points = []; self.line = QgsRubberBand(canvas, QgsWkbTypes.GeometryType.LineGeometry); self.line.setColor(QColor(230, 0, 170)); self.line.setWidth(2); self.setCursor(Qt.CursorShape.CrossCursor)

    def flags(self): return QgsMapTool.Flag.EditTool

    def clear(self): self.points = []; self.line.reset(QgsWkbTypes.GeometryType.LineGeometry)

    def deactivate(self): self.clear(); super().deactivate()

    def canvasMoveEvent(self, e):
        p = self.toMapCoordinates(e.pos()); self.panel.look(p)
        if self.points: self.draw(p)

    def draw(self, p):
        q = self.points + [p]; self.line.reset(QgsWkbTypes.GeometryType.LineGeometry)
        for x in q + (q[:1] if self.panel.mode() == 'polygon' and len(q) > 2 else []): self.line.addPoint(x)

    def canvasReleaseEvent(self, e):
        p = self.toMapCoordinates(e.pos()); mode = self.panel.mode()
        if e.button() == Qt.MouseButton.LeftButton:
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier: self.panel.take(p)
            elif mode == 'cell': self.panel.change(QgsGeometry.fromPointXY(p))
            else: self.points.append(p); self.draw(p)
        elif e.button() == Qt.MouseButton.RightButton and self.points:
            q = self.points; self.clear()
            if mode == 'line' and len(q) > 1: self.panel.change(QgsGeometry.fromPolylineXY(q))
            elif mode == 'polygon' and len(q) > 2: self.panel.change(QgsGeometry.fromPolygonXY([q + q[:1]]))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.points: self.clear(); e.accept()
        elif e.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and self.points: self.points.pop(); self.clear() if not self.points else self.draw(self.points[-1]); e.accept()
        elif e.matches(QKeySequence.StandardKey.Undo): self.panel.step('undo'); e.accept()
        elif e.matches(QKeySequence.StandardKey.Redo): self.panel.step('redo'); e.accept()
        else: e.ignore()


class Blocker(QgsApplicationExitBlockerInterface):
    def __init__(self, panel): super().__init__(); self.panel = panel

    def allowExit(self): return self.panel.may_close()


class Panel(QDockWidget):
    def __init__(self, iface, parent):
        super().__init__(NAME, parent); self.setObjectName('RasterCellEditor'); self.iface, self.canvas = iface, iface.mapCanvas(); self.grids = {}; self.names = {}; self.grid = None; self.at = None; self.agreed = False
        w = QWidget(); v = QVBoxLayout(w); f = QFormLayout(); v.addLayout(f); self.layers = QgsMapLayerComboBox(); self.layers.setFilters(Qgis.LayerFilter.RasterLayer if hasattr(Qgis, 'LayerFilter') else QgsMapLayerProxyModel.Filter.RasterLayer); self.bands = QgsRasterBandComboBox(); f.addRow('Raster', self.layers); f.addRow('Band', self.bands)
        self.value = QLineEdit(); self.value.setPlaceholderText('for example 12.5'); self.nodata = QCheckBox('NoData'); h = QHBoxLayout(); h.addWidget(self.value); h.addWidget(self.nodata); f.addRow('New value', h)
        self.modes = QButtonGroup(self); h = QHBoxLayout()
        for i, (k, t, tip) in enumerate((('cell', '&Cell', 'Click a cell to change it'), ('line', '&Line', 'Click the points of a line, right-click to finish. Changes every cell the line touches.'), ('polygon', '&Polygon', 'Click the corners, right-click to finish. Changes every cell whose centre is inside.'))):
            b = QRadioButton(t); b.setToolTip(tip); b.setChecked(i == 0); b.mode = k; self.modes.addButton(b, i); h.addWidget(b)
        f.addRow('Change', h); self.edit = QPushButton('Edit on the map'); self.edit.setCheckable(True); v.addWidget(self.edit); self.here = QLabel(); self.here.setMinimumHeight(self.here.fontMetrics().height() * 2); self.here.setWordWrap(True); v.addWidget(self.here)
        self.undo, self.redo = QPushButton('&Undo'), QPushButton('&Redo'); h = QHBoxLayout(); h.addWidget(self.undo); h.addWidget(self.redo); v.addLayout(h); self.state = QLabel(); self.state.setWordWrap(True); v.addWidget(self.state); self.save = QPushButton('&Save as new file…'); v.addWidget(self.save); v.addStretch(); self.setWidget(w)
        self.tool = Tool(self.canvas, self); self.marks = Marks(self.canvas, self); self.blocker = Blocker(self)
        self.layers.layerChanged.connect(lambda *_: QTimer.singleShot(0, self.sync)); self.bands.bandChanged.connect(self.refresh); self.nodata.toggled.connect(lambda on: self.value.setEnabled(not on)); self.edit.toggled.connect(self.start); self.undo.clicked.connect(lambda: self.step('undo')); self.redo.clicked.connect(lambda: self.step('redo')); self.save.clicked.connect(lambda: self.store()); self.canvas.mapToolSet.connect(self.tool_changed)
        self.modes.buttonClicked.connect(lambda *_: self.tool.clear()); QgsProject.instance().layersWillBeRemoved.connect(self.removed); self.choose(self.layers.currentLayer())

    # ---- state
    def mode(self): return self.modes.checkedButton().mode

    def band(self): return max(1, self.bands.currentBand())

    def layer(self): return self.layers.currentLayer()

    def transform(self, back=False):
        a, b = self.canvas.mapSettings().destinationCrs(), self.layer().crs(); return QgsCoordinateTransform(b, a, QgsProject.instance()) if back else QgsCoordinateTransform(a, b, QgsProject.instance())

    def sync(self):
        """QGIS 4 announces a new layer before the list can return it, so the list is asked a moment later."""
        try: self.choose(self.layer())
        except RuntimeError: pass   # the panel is gone

    def choose(self, layer):
        self.tool.clear(); self.at = None; self.grid = self.grids.get(layer.id()) if layer else None; self.bands.setLayer(layer)
        if self.edit.isChecked() and not self.ready(): self.edit.setChecked(False)
        self.refresh()

    def ready(self):
        """Opens the file of the chosen layer, once."""
        layer = self.layer()
        if layer is None: self.tell('Please choose a raster first.'); return False
        if self.grid is not None and not self.grid.count() and self.grid._stamp() != self.grid.stamp: self.grid = self.at = None   # the file is new, and there is nothing to lose
        if self.grid is None:
            try:
                if layer.dataProvider() is None or layer.dataProvider().name() != 'gdal': raise ValueError('only rasters from files can be edited')
                self.grid = self.grids[layer.id()] = Grid(file_of(layer)); self.names[layer.id()] = layer.name()
            except Exception as e: self.tell(words(e)); return False
        return True

    def start(self, on):
        if on:
            if not self.ready(): self.edit.setChecked(False); return
            self.canvas.setMapTool(self.tool)
        elif self.canvas.mapTool() is self.tool: self.canvas.unsetMapTool(self.tool)
        self.refresh()

    def tool_changed(self, new, *_):
        if new is not self.tool and self.edit.isChecked(): self.edit.setChecked(False)

    def removed(self, ids):
        for i in ids:
            self.keep(i, f'"{self.names.get(i)}" is being removed')
            if self.grids.pop(i, None) is self.grid: self.grid = None

    def keep(self, i, why):
        """Asks about unsaved edits until they are saved or given up."""
        g = self.grids.get(i)
        while g is not None and g.count() and not self.agreed and QMessageBox.question(self, NAME, f'{why}, but {g.count():,} changed {"cell is" if g.count() == 1 else "cells are"} not saved.\n\nSave as a new file first? With "No" the changes are lost.', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes) == QMessageBox.StandardButton.Yes:
            if self.store(i, leaving=True): break

    def may_close(self):
        n = {i: g.count() for i, g in self.grids.items() if g.count()}
        self.agreed = bool(n) and QMessageBox.question(self, NAME, 'Not saved: ' + ', '.join(f'{c:,} changed {"cell" if c == 1 else "cells"} in "{self.names[i]}"' for i, c in n.items()) + '.\n\nClose anyway and lose them?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes
        if self.agreed: QTimer.singleShot(0, lambda: setattr(self, 'agreed', False))   # should QGIS stay open after all, ask again
        return not n or self.agreed

    def refresh(self, *_):
        g = self.grid; self.undo.setEnabled(bool(g and g.done)); self.redo.setEnabled(bool(g and g.undone)); n = g.count() if g else 0; self.save.setEnabled(n > 0)
        self.state.setText(f'{n:,} changed {"cell" if n == 1 else "cells"}, not saved yet' if n else 'No changes'); self.edit.setText('Editing: click on the map' if self.edit.isChecked() else 'Edit on the map'); self.look(); self.marks.update()

    def tell(self, text, level=Qgis.MessageLevel.Warning): self.iface.messageBar().pushMessage(NAME, text, level, 8)

    # ---- map
    def cell(self, p):
        try: q = self.transform().transform(p)
        except Exception: return None
        return self.grid.cell(q.x(), q.y()) if self.grid else None

    def look(self, p=None):
        if p is not None: self.at = self.cell(p)
        if self.grid is None or self.at is None: self.here.setText('Move over the raster to see values.' if self.edit.isChecked() else ''); return
        r, c = self.at; b = self.band(); raw = self.grid.raw(b, r, c); self.here.setText(f'Row {r + 1}, column {c + 1}: <b>{"NoData" if self.grid.is_nodata(b, raw) else self.grid.text(b, raw)}</b>' + (' (changed)' if self.grid.edited(b, r, c) else '') + '<br>Shift+click takes the value.')

    def take(self, p):
        c = self.cell(p)
        if c is None: return
        raw = self.grid.raw(self.band(), *c); nd = self.grid.is_nodata(self.band(), raw); self.nodata.setChecked(nd)
        if not nd: self.value.setText(self.grid.text(self.band(), raw))

    def number(self):
        if self.nodata.isChecked(): return None
        t = self.value.text().strip().replace('\u2212', '-')
        if not t: raise ValueError('Please write a new value first.')
        if t.count(',') == 1 and '.' not in t: t = t.replace(',', '.')
        try: return int(t)
        except ValueError: pass
        try: x = float(t)
        except ValueError: raise ValueError(f'"{t}" is not a number.')
        if not math.isfinite(x): raise ValueError(f'"{t}" is not a number.')
        return x

    def change(self, shape):
        g = self.grid
        try:
            v = self.number(); t = self.transform()
            if not t.isShortCircuited() and shape.type() != QgsWkbTypes.GeometryType.PointGeometry: shape = shape.densifyByCount(30)
            if not t.isShortCircuited(): self.whole(shape, t)
            if shape.transform(t) != Qgis.GeometryOperationResult.Success: raise Problem('shape')
            r, c = g.cells_in(bytes(shape.asWkb()))
            if not len(r): self.tell('There is no cell there.', Qgis.MessageLevel.Info); return
            g.set(self.band(), r, c, v); self.agreed = False; t = self.value.text().strip()
            if v is not None and g.is_nodata(self.band(), g.to_raw(self.band(), v)): self.tell(f'{t} is the NoData value of this band, so the cells are NoData now.', Qgis.MessageLevel.Info)
            elif v is not None and ',' in t and len(t.split(',')[1]) == 3: self.tell(f'"{t}" was read as {v}. For thousands, please leave out the comma.', Qgis.MessageLevel.Info)
        except ValueError as e: self.tell(str(e)); self.value.setFocus(); return
        except Exception as e: self.tell(words(e)); return
        self.refresh()

    def whole(self, shape, t):
        """Refuses a shape that another projection tears apart, as at the date line: there the middle of a short piece lands far from the middle of its ends."""
        try: self._whole([QgsPointXY(q.x(), q.y()) for q in shape.vertices()], t)
        except QgsCsException: raise Problem('shape')

    def _whole(self, p, t):
        for a, b in zip(p, p[1:]):
            m = t.transform(QgsPointXY((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)); a, b = t.transform(a), t.transform(b); long = math.hypot(b.x() - a.x(), b.y() - a.y())
            if not math.isfinite(long) or math.hypot(m.x() - (a.x() + b.x()) / 2, m.y() - (a.y() + b.y()) / 2) > .25 * long: raise Problem('shape')

    def step(self, what):
        if self.grid: getattr(self.grid, what)(); self.agreed = False; self.refresh()

    # ---- saving
    def store(self, layer_id=None, target=None, leaving=False):
        """Asks for a name and writes the new file. True if it was saved."""
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else self.layer(); g = self.grids.get(layer.id()) if layer else None
        if g is None or not g.count(): return False
        if target is None:
            base = os.path.splitext(g.path)[0] if os.path.isfile(g.path) else os.path.join(os.path.expanduser('~'), 'raster'); n = 1
            while os.path.lexists(f'{base} edited{"" if n == 1 else " " + str(n)}.tif'): n += 1
            d = QFileDialog(self, 'Save as new file', f'{base} edited{"" if n == 1 else " " + str(n)}.tif', 'GeoTIFF (*.tif *.tiff)'); d.setAcceptMode(QFileDialog.AcceptMode.AcceptSave); d.setDefaultSuffix('tif'); d.setOption(QFileDialog.Option.DontConfirmOverwrite, True); d.selectFile(f'{base} edited{"" if n == 1 else " " + str(n)}.tif')
            if not d.exec(): return False
            target = d.selectedFiles()[0]
        bar = QProgressDialog('Writing and comparing…', 'Stop', 0, 1000, self); bar.setWindowTitle(NAME); bar.setWindowModality(Qt.WindowModality.ApplicationModal); bar.setMinimumDuration(400)
        def tick(p): bar.setValue(int(p * 999)); return not bar.wasCanceled()
        try: n = g.count(); path = g.save_copy(target, tick)
        except Exception as e:
            bar.close()
            if isinstance(e, Problem) and e.code == 'changed' and not leaving:
                if QMessageBox.question(self, NAME, words(e) + '\n\nGive up your edits and read the file again?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes: self.grids.pop(layer.id(), None); layer.reload(); self.choose(self.layer()); self.ready(); self.refresh()
            else: QMessageBox.warning(self, NAME, words(e))
            return False
        bar.close(); new = QgsRasterLayer() if leaving else QgsRasterLayer(path, os.path.splitext(os.path.basename(path))[0])
        if new.isValid():
            s = QgsMapLayerStyle(); s.readFromLayer(layer); s.writeToLayer(new); QgsProject.instance().addMapLayer(new, False); root = QgsProject.instance().layerTreeRoot(); node = root.findLayer(layer.id()); parent = node.parent() if node else root; parent.insertLayer(parent.children().index(node) if node else 0, new)
        self.grids.pop(layer.id(), None)   # saved: the old layer starts afresh
        if self.grid is g: self.grid = None
        if new.isValid() and layer_id is None: self.layers.setLayer(new); self.choose(new); self.ready()
        self.refresh(); self.tell(f'{n:,} changed {"cell" if n == 1 else "cells"} saved in {path}. The original file is unchanged.', Qgis.MessageLevel.Success); return True

    def close_all(self):
        if self.canvas.mapTool() is self.tool: self.canvas.unsetMapTool(self.tool)
        self.canvas.mapToolSet.disconnect(self.tool_changed); QgsProject.instance().layersWillBeRemoved.disconnect(self.removed); self.tool.clear()
        for i in (self.marks, self.tool.line): self.canvas.scene().removeItem(i)


class Plugin:
    def __init__(self, iface): self.iface = iface; self.panel = None

    def initGui(self):
        self.action = QAction(QIcon(os.path.join(os.path.dirname(__file__), 'icon.svg')), NAME, self.iface.mainWindow()); self.action.setCheckable(True); self.iface.addRasterToolBarIcon(self.action); self.iface.addPluginToRasterMenu(NAME, self.action)
        self.panel = Panel(self.iface, self.iface.mainWindow()); self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel); self.panel.hide(); self.action.toggled.connect(self.open); self.panel.visibilityChanged.connect(self.seen); self.iface.registerApplicationExitBlocker(self.panel.blocker)

    def open(self, on):
        if on:
            layer = self.iface.activeLayer()
            if isinstance(layer, QgsRasterLayer) and not self.panel.isVisible(): self.panel.layers.setLayer(layer)
            self.panel.sync()
        self.panel.setVisible(on)
        if not on: self.panel.edit.setChecked(False)

    def seen(self, *_): self.action.blockSignals(True); self.action.setChecked(not self.panel.isHidden()); self.action.blockSignals(False); self.panel.isHidden() and self.panel.edit.setChecked(False); self.panel.marks.update()

    def unload(self):
        for i in list(self.panel.grids): self.panel.keep(i, 'The plugin is being switched off')
        self.iface.unregisterApplicationExitBlocker(self.panel.blocker); self.iface.removeRasterToolBarIcon(self.action); self.iface.removePluginRasterMenu(NAME, self.action); self.panel.close_all(); self.iface.removeDockWidget(self.panel); self.panel.deleteLater(); self.panel = None
