"""Edits of single raster cells, without any window: kept in memory, undone and redone, saved as a NEW file. Needs GDAL and numpy only."""
import contextlib, math, os, traceback, uuid
import numpy as np
from osgeo import gdal, ogr

B = 256                     # edits are kept in squares of this size
PART = 4096                 # polygons are worked out in squares of this size
MAX_CELLS = 5_000_000       # most cells one edit may change
LOSSY = ('JPEG', 'WEBP', 'LERC', 'JXL', 'JPEG2000')


class Problem(Exception):
    """Something the user should read: code + values, put into words by the window."""
    def __init__(self, code, *args): super().__init__(code, *args); self.code, self.values = code, args


@contextlib.contextmanager
def _errors():
    """GDAL reports errors as exceptions inside, and as before outside. gdal.ExceptionMgr does this only from GDAL 3.7 on."""
    was = [(m, m.GetUseExceptions()) for m in (gdal, ogr)]
    for m, _ in was: m.UseExceptions()
    try: yield
    finally:
        for m, on in was:
            if not on: m.DontUseExceptions()


def _open(path, update=False):
    with _errors():
        return gdal.OpenEx(path, gdal.OF_RASTER | gdal.OF_VERBOSE_ERROR | (gdal.OF_UPDATE if update else 0), open_options=['IGNORE_COG_LAYOUT_BREAK=YES'] if update else [])


def _same(a, b): return (a == b) | ((a != a) & (b != b))


class Grid:
    def __init__(self, path):
        self.path = path; self.ds = ds = _open(path); self.width, self.height, self.bands = ds.RasterXSize, ds.RasterYSize, ds.RasterCount
        if not self.bands: raise Problem('no_bands')
        gt = ds.GetGeoTransform(can_return_null=True)
        if gt is None and (ds.GetGCPCount() or ds.GetMetadata('RPC')): raise Problem('no_position')   # QGIS shows these bent into place
        gt = gt or (0, 1, 0, 0, 0, -1)   # like QGIS, which puts a file without a position below the zero line
        self.inv = gdal.InvGeoTransform(gt); self.gt = gt
        if self.inv is None: raise Problem('no_position')
        self.info = {}
        for b in range(1, self.bands + 1):
            band = ds.GetRasterBand(b); kind = gdal.GetDataTypeName(band.DataType)
            if kind.startswith('C'): raise Problem('complex')
            m = band.GetMaskFlags()
            if not m & (gdal.GMF_ALL_VALID | gdal.GMF_ALPHA | gdal.GMF_NODATA) or (m & gdal.GMF_PER_DATASET and not m & gdal.GMF_ALPHA): raise Problem('mask')
            if band.GetMetadataItem('PIXELTYPE', 'IMAGE_STRUCTURE') == 'SIGNEDBYTE': raise Problem('signed')   # GDAL before 3.7 reads these wrong
            kind_np = band.ReadAsArray(0, 0, 1, 1).dtype; bits = int(band.GetMetadataItem('NBITS', 'IMAGE_STRUCTURE') or 0)
            low = high = None
            if kind_np.kind in 'iu':
                low, high = int(np.iinfo(kind_np).min), int(np.iinfo(kind_np).max)
                if bits and kind_np.kind == 'u': high = 2 ** bits - 1
            self.info[b] = dict(type=kind_np, low=low, high=high, nodata=_fitting(band.GetNoDataValue(), kind_np, low, high), scale=band.GetScale() or 1.0, offset=band.GetOffset() or 0.0)
        self.blocks = {}; self.done = []; self.undone = []; self.stamp = self._stamp()

    def close(self): self.ds = None

    def _stamp(self):
        try: s = os.stat(self.path); return s.st_size, s.st_mtime_ns
        except OSError: return None

    # ---- where
    def cell(self, x, y):
        """(row, column) of a place in the grid's own coordinates, or None outside."""
        c, r = gdal.ApplyGeoTransform(self.inv, x, y)
        if not (math.isfinite(c) and math.isfinite(r)): return None
        r, c = math.floor(r), math.floor(c); return (r, c) if 0 <= r < self.height and 0 <= c < self.width else None

    def corners(self, row, col):
        return [gdal.ApplyGeoTransform(self.gt, col + i, row + j) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]

    def cells_in(self, wkb):
        """Cells of a shape: polygon = centre inside, line = every cell it touches. Returns rows, columns."""
        g = ogr.CreateGeometryFromWkb(bytes(wkb))
        if g is None or g.IsEmpty(): return np.zeros(0, int), np.zeros(0, int)
        g = g.GetLinearGeometry(); g.FlattenTo2D(); self._to_cells(g)
        if g.GetDimension() < 2: return self._along(g)
        x0, x1, y0, y1 = g.GetEnvelope()
        if not all(map(math.isfinite, (x0, x1, y0, y1))): raise Problem('shape')
        c0, r0 = max(0, math.floor(x0)), max(0, math.floor(y0)); c1, r1 = min(self.width, math.floor(x1) + 1), min(self.height, math.floor(y1) + 1)
        if c0 >= c1 or r0 >= r1: return np.zeros(0, int), np.zeros(0, int)
        S = PART; rows, cols, n = [], [], 0   # in parts, so that a large shape needs little memory
        if ((c1 - c0) // S + 1) * ((r1 - r0) // S + 1) > 600: raise Problem('too_many', MAX_CELLS)
        with _errors():
            v = (ogr.GetDriverByName('MEM') or ogr.GetDriverByName('Memory')).CreateDataSource('x'); layer = v.CreateLayer('x', None, ogr.wkbUnknown); f = ogr.Feature(layer.GetLayerDefn()); f.SetGeometry(g); layer.CreateFeature(f)
            for y in range(r0, r1, S):
                for x in range(c0, c1, S):
                    w, h = min(S, c1 - x), min(S, r1 - y)
                    m = gdal.GetDriverByName('MEM').Create('', w, h, 1, gdal.GDT_Byte); m.SetGeoTransform((x, 1, 0, y, 0, 1))
                    gdal.RasterizeLayer(m, [1], layer, burn_values=[1]); r, c = np.nonzero(m.ReadAsArray()); n += len(r)
                    if n > MAX_CELLS: raise Problem('too_many', MAX_CELLS)
                    rows.append(r + y); cols.append(c + x)
        return (np.concatenate(rows), np.concatenate(cols)) if rows else (np.zeros(0, int), np.zeros(0, int))

    def _along(self, g):
        """Every cell that points and lines touch. Worked out here and not by GDAL, whose answer differs a little between processors."""
        found = []; n = 0
        for p in self._points(g):
            if not np.isfinite(p).all(): raise Problem('shape')
            for (x1, y1), (x2, y2) in zip(p, p[1:] if len(p) > 1 else p):
                dx, dy = x2 - x1, y2 - y1; lo, hi = 0.0, 1.0
                for o, d, size in ((x1, dx, self.width), (y1, dy, self.height)):   # the part inside the grid
                    if d == 0: hi = hi if 0 <= o < size else -1.0
                    else: a, b = sorted((-o / d, (size - o) / d)); lo, hi = max(lo, a), min(hi, b)
                if lo > hi: continue
                t = [np.array((lo, hi))]   # where it enters another column or row
                for o, d in ((x1, dx), (y1, dy)):
                    if d: a, b = sorted((o + lo * d, o + hi * d)); t.append((np.arange(math.ceil(a), math.floor(b) + 1) - o) / d)
                t = np.sort(np.clip(np.concatenate(t), lo, hi)); m = (t[:-1] + t[1:]) / 2; c, r = np.floor(x1 + m * dx).astype('i8'), np.floor(y1 + m * dy).astype('i8'); ok = (r >= 0) & (c >= 0) & (r < self.height) & (c < self.width); found.append(r[ok] * self.width + c[ok]); n += len(r)
                if n > 4 * MAX_CELLS: raise Problem('too_many', MAX_CELLS)
        flat = np.unique(np.concatenate(found)) if found else np.zeros(0, 'i8')
        if len(flat) > MAX_CELLS: raise Problem('too_many', MAX_CELLS)
        return flat // self.width, flat % self.width

    def _points(self, g):
        if g.GetGeometryCount(): return [p for i in range(g.GetGeometryCount()) for p in self._points(g.GetGeometryRef(i))]
        return [np.array([(g.GetX(i), g.GetY(i)) for i in range(g.GetPointCount())], float)]

    def _to_cells(self, g):
        if g.GetGeometryCount():
            for i in range(g.GetGeometryCount()): self._to_cells(g.GetGeometryRef(i))
        else:
            for i in range(g.GetPointCount()): x, y = gdal.ApplyGeoTransform(self.inv, g.GetX(i), g.GetY(i)); g.SetPoint_2D(i, x, y)

    # ---- values. "raw" is what the file holds, "value" is raw * scale + offset, which is what QGIS shows
    def to_raw(self, band, value):
        """The number the file will hold for a value; None = NoData."""
        i = self.info[band]; t = i['type']
        if value is None:
            if i['nodata'] is None: raise Problem('no_nodata')
            return t.type(i['nodata'])
        plain = i['scale'] == 1 and i['offset'] == 0
        v = value if plain else (value - i['offset']) / i['scale']
        if t.kind == 'f':
            with np.errstate(over='ignore'): raw = t.type(v)
            if not np.isfinite(raw): raise Problem('range_float')
            return raw
        if not math.isfinite(v): raise Problem('range_float')
        if plain and v != int(v): raise Problem('whole')
        v = int(v) if plain else round(v)
        if not i['low'] <= v <= i['high']: raise Problem('range', self.to_value(band, i['low']), self.to_value(band, i['high']))
        return t.type(v)

    def to_value(self, band, raw):
        i = self.info[band]; raw = raw.item() if hasattr(raw, 'item') else raw
        return raw if i['scale'] == 1 and i['offset'] == 0 else raw * i['scale'] + i['offset']

    def text(self, band, raw):
        """A value as people write it: as many digits as the number type really has."""
        i = self.info[band]; return str(raw) if i['scale'] == 1 and i['offset'] == 0 else f'{self.to_value(band, raw):.12g}'

    def is_nodata(self, band, raw):
        n = self.info[band]['nodata']; return n is not None and bool(_same(np.asarray(raw), self.info[band]['type'].type(n)))

    def raw(self, band, row, col):
        k = self.blocks.get((band, row // B, col // B))
        if k is not None and k[1][row % B, col % B]: return k[0][row % B, col % B]
        return self.ds.GetRasterBand(band).ReadAsArray(col, row, 1, 1)[0, 0]

    def edited(self, band, row, col): k = self.blocks.get((band, row // B, col // B)); return k is not None and bool(k[1][row % B, col % B])

    # ---- edits
    def set(self, band, rows, cols, value):
        """Gives cells a value (None = NoData). Returns how many really change; a change of nothing is not remembered."""
        raw = self.to_raw(band, value); rows, cols = np.atleast_1d(np.asarray(rows, 'i8')), np.atleast_1d(np.asarray(cols, 'i8'))
        if len(rows) > MAX_CELLS: raise Problem('too_many', MAX_CELLS)
        if len(rows) and (rows.min() < 0 or cols.min() < 0 or rows.max() >= self.height or cols.max() >= self.width): raise Problem('outside')
        if len(rows): flat = np.unique(rows * self.width + cols); rows, cols = flat // self.width, flat % self.width
        step = []; changed = 0
        for key, r, c in self._split(band, rows, cols):
            v, m = self._block(key); old, was = v[r, c].copy(), m[r, c].copy(); differs = ~_same(old, raw)
            if not differs.any(): continue
            r, c, old, was = r[differs], c[differs], old[differs], was[differs]; step.append((key, r.astype('u1'), c.astype('u1'), old, was, raw)); changed += len(r)
        if step: self.done.append(step); self.undone = []; self._apply(step, True)
        return changed

    def _split(self, band, rows, cols):
        if not len(rows): return
        k = (rows // B) * (self.width // B + 1) + cols // B; order = np.argsort(k, kind='stable'); k, rows, cols = k[order], rows[order], cols[order]
        for part in np.split(np.arange(len(k)), np.nonzero(np.diff(k))[0] + 1): r, c = rows[part], cols[part]; yield (band, int(r[0] // B), int(c[0] // B)), r % B, c % B

    def _window(self, key): _, br, bc = key; return bc * B, br * B, min(B, self.width - bc * B), min(B, self.height - br * B)

    def _block(self, key):
        """Values as they are now (original + edits) and which ones are edits."""
        if key in self.blocks: return self.blocks[key]
        v = self.ds.GetRasterBand(key[0]).ReadAsArray(*self._window(key)); return v, np.zeros(v.shape, bool)

    def _apply(self, step, forward):
        for key, r, c, old, was, new in step:
            v, m = self.blocks[key] = self._block(key)
            if forward: v[r, c] = new; m[r, c] = True
            else: v[r, c] = old; m[r, c] = was
            if not m.any(): del self.blocks[key]

    def undo(self):
        if self.done: s = self.done.pop(); self._apply(s, False); self.undone.append(s); return sum(len(p[1]) for p in s)
        return 0

    def redo(self):
        if self.undone: s = self.undone.pop(); self._apply(s, True); self.done.append(s); return sum(len(p[1]) for p in s)
        return 0

    def count(self): return sum(int(m.sum()) for _, m in self.blocks.values())

    # ---- saving
    def save_copy(self, target, progress=lambda part: True):
        """Writes a new file with the edits. Nothing is ever replaced. The new file is compared with the original, cell by cell, before it gets its name."""
        target = os.path.abspath(target); folder, name = os.path.split(target); stem, ext = os.path.splitext(name)
        if ext.lower() not in ('.tif', '.tiff'): raise Problem('ending')
        if not os.path.isdir(folder): raise Problem('folder', folder)
        self._free(target)
        if self._stamp() != self.stamp: raise Problem('changed')
        mark = f'~{stem[:60]}-{uuid.uuid4().hex[:8]}'; tmp = os.path.join(folder, mark + ext); made = []
        try:
            self._write(tmp, made, lambda p: progress(p * .6)); self._compare(tmp, lambda p: progress(.6 + p * .4))
            if self._stamp() != self.stamp: raise Problem('changed')
            self._free(target); final = []; files = [f for f in sorted(os.listdir(folder)) if f.startswith(mark)]
            try:
                for f in sorted(files, key=lambda f: f == mark + ext):   # the picture itself last
                    to = os.path.join(folder, stem + f[len(mark):])
                    try: os.close(os.open(to, os.O_CREAT | os.O_EXCL | os.O_WRONLY))   # takes the name, fails if somebody else has it
                    except FileExistsError: raise Problem('exists', to)
                    final.append(to); os.replace(os.path.join(folder, f), to)
            except BaseException:
                for f in final: _remove(f)
                raise
        except BaseException as e: traceback.clear_frames(e.__traceback__); raise   # closes the files: Windows does not delete open ones
        finally:
            for f in os.listdir(folder):
                if f.startswith(mark): _remove(os.path.join(folder, f))
        return target

    def _free(self, target):
        stem = os.path.splitext(target)[0]
        for f in (target, target + '.aux.xml', target + '.ovr', target + '.msk', stem + '.aux.xml', stem + '.tfw', stem + '.TFW', stem + '.tifw', stem + '.wld'):
            if os.path.lexists(f): raise Problem('exists', f)

    def _write(self, tmp, made, progress):
        src = self.ds; st = src.GetMetadata('IMAGE_STRUCTURE') or {}; stem = os.path.splitext(self.path)[0]; files = [os.path.abspath(f) for f in (src.GetFileList() or [])]; me = os.path.abspath(self.path)
        own = src.GetDriver().ShortName == 'GTiff' and os.path.isfile(self.path) and not st.get('COMPRESSION', '').upper().replace('YCBCR ', '').startswith(LOSSY) and all(f.startswith((me, os.path.abspath(stem) + '.')) for f in files)
        with _errors():
            if own:   # a copy of the file itself: compression, tiles, tags and colours stay what they are
                for f in files:
                    to = tmp + f[len(me):] if f.startswith(me) else os.path.splitext(tmp)[0] + f[len(os.path.abspath(stem)):]
                    if f.endswith('.aux.xml'): _clean_xml(f, to)
                    else: self._copy(f, to, progress if f == me else lambda p: True)
                out = _open(tmp, True)
            else:
                stop = []
                def tick(p, *_):
                    if not progress(p * .9): stop.append(1)
                    return 0 if stop else 1
                try: out = gdal.GetDriverByName('GTiff').CreateCopy(tmp, src, 1, ['COMPRESS=DEFLATE', 'TILED=YES', 'BIGTIFF=IF_SAFER'], tick)
                except RuntimeError:
                    if stop: raise Problem('stopped')
                    raise
                if stop or out is None: raise Problem('stopped')
            self._edit(out); out.FlushCache()
            have, n = out.GetRasterBand(1).GetOverviewCount(), src.GetRasterBand(1).GetOverviewCount(); how = (src.GetRasterBand(1).GetOverview(0).GetMetadataItem('RESAMPLING') if n else None) or 'NEAREST'
            if have:   # refills exactly the small versions that are there
                for b in range(1, self.bands + 1): o = out.GetRasterBand(b); gdal.RegenerateOverviews(o, [o.GetOverview(i) for i in range(o.GetOverviewCount())], how)
            elif n: out.BuildOverviews(how, [2 ** (i + 1) for i in range(n)])
            out.FlushCache(); out = None

    def _copy(self, a, b, progress):
        size = os.path.getsize(a) or 1; n = 0
        with open(a, 'rb') as x, open(b, 'xb') as y:
            while True:
                d = x.read(8 << 20)
                if not d: break
                y.write(d); n += len(d)
                if not progress(min(.9, .9 * n / size)): raise Problem('stopped')
            y.flush(); os.fsync(y.fileno())

    def _edit(self, out):
        for b in {k[0] for k in self.blocks}:
            band = out.GetRasterBand(b); md = band.GetMetadata() or {}
            if any(k.startswith('STATISTICS_') for k in md): band.SetMetadata({k: v for k, v in md.items() if not k.startswith('STATISTICS_')})
        for key, (v, m) in sorted(self.blocks.items(), key=lambda kv: kv[0]):
            x, y, w, h = self._window(key); band = out.GetRasterBand(key[0]); a = band.ReadAsArray(x, y, w, h); a[m] = v[m]; band.WriteArray(a, x, y)

    def _same_place(self, new):
        """Same position and coordinate system. Another format may word the same system differently, so then the meaning counts."""
        a, b = self.ds.GetGeoTransform(), new.GetGeoTransform(); size = max(abs(x) for x in (a[1], a[2], a[4], a[5]))
        if any(abs(x - y) > size * 1e-6 for x, y in zip((a[0], a[3]), (b[0], b[3]))) or any(abs(x - y) * max(self.width, self.height) > size * 1e-6 for x, y in zip(a[1:3] + a[4:], b[1:3] + b[4:])): return False
        if self.ds.GetProjection() == new.GetProjection(): return True
        p, q = self.ds.GetSpatialRef(), new.GetSpatialRef(); return p is not None and q is not None and bool(p.IsSame(q, ['CRITERION=EQUIVALENT_EXCEPT_AXIS_ORDER_GEOGCRS', 'IGNORE_DATA_AXIS_TO_SRS_AXIS_MAPPING=YES']))

    def _compare(self, tmp, progress):
        new = _open(tmp)
        if (new.RasterXSize, new.RasterYSize, new.RasterCount) != (self.width, self.height, self.bands) or not self._same_place(new) or new.GetRasterBand(1).GetOverviewCount() != self.ds.GetRasterBand(1).GetOverviewCount(): raise Problem('compare', 'frame')
        n = self.bands * ((self.height - 1) // B + 1); i = 0; wide = 16 * B
        for b in range(1, self.bands + 1):
            p, q = self.ds.GetRasterBand(b), new.GetRasterBand(b)
            if p.DataType != q.DataType or not _nd(p, q): raise Problem('compare', 'type')
            for y in range(0, self.height, B):
                for x in range(0, self.width, wide):
                    w, h = min(wide, self.width - x), min(B, self.height - y); want = p.ReadAsArray(x, y, w, h)
                    for bc in range(x // B, (x + w - 1) // B + 1):
                        k = self.blocks.get((b, y // B, bc))
                        if k: part = want[:, bc * B - x:(bc + 1) * B - x]; part[k[1]] = k[0][k[1]]
                    got = q.ReadAsArray(x, y, w, h)
                    if got is None or not _same(want, got).all(): raise Problem('compare', 'values')
                i += 1
                if not progress(i / n): raise Problem('stopped')


def _fitting(n, t, low, high):
    """The NoData value, or None if a cell of this type can never hold it (for example -9999 in bytes)."""
    if n is None: return None
    if t.kind in 'iu': return n if math.isfinite(n) and n == int(n) and low <= n <= high else None
    with np.errstate(over='ignore'): return n if not math.isfinite(n) or np.isfinite(t.type(n)) else None


def _nd(p, q): a, b = p.GetNoDataValue(), q.GetNoDataValue(); return a == b or (a is not None and b is not None and a != a and b != b)


def _clean_xml(a, b):
    """Copies an .aux.xml without the statistics and histograms: they no longer fit after an edit."""
    with open(a, 'rb') as f: data = f.read()
    try: text = data.decode('utf-8-sig')
    except UnicodeDecodeError: text = data.decode('latin-1')
    try: tree = gdal.ParseXMLString(text)   # GDAL's own reader does not expand entities, so a manipulated file can't fill the memory
    except RuntimeError: tree = None
    if not tree: return   # GDAL ignores a broken one too

    def old(n):
        if n[0] != 0: return False
        key = next((x[2][1] for x in n[2:] if x[0] == 2 and x[1] == 'key' and len(x) > 2), '')
        return n[1] in ('Histograms', '?xml') or (n[1] == 'MDI' and key.startswith('STATISTICS_'))

    def clean(n): return n[:2] + [clean(x) for x in n[2:] if not old(x)]
    roots = [tree] if tree[1] else tree[2:]   # without a name: a list of everything on the top level
    with open(b, 'w', encoding='utf-8', newline='\n') as f: f.write(''.join(gdal.SerializeXMLTree(clean(x)) for x in roots if not old(x)))


def _remove(f):
    try: os.remove(f)
    except OSError: pass
