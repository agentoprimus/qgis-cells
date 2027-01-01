"""Checks of the core without a window: python3 test/core.py"""
import os, sys, math, tempfile, shutil, random, hashlib, time, atexit
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cell_editor'))
import numpy as np, core
from core import Grid, Problem
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); gdal.PushErrorHandler('CPLQuietErrorHandler'); gdal.SetConfigOption('CPL_LOG', os.devnull)
T = tempfile.mkdtemp(prefix='cells.', dir=os.environ.get('CELLS_TMP')); atexit.register(shutil.rmtree, T, True); good = bad = 0; n = 0
def ok(what, x, more=''):
    global good, bad
    if x: good += 1
    else: bad += 1; print('BAD ', what, str(more)[:300])
def new(ext='.tif'):
    global n; n += 1; return f'{T}/{n}{ext}'
def make(a, kind=None, nd=None, opt=(), gt=(1000, 5, 0, 2000, 0, -5), scale=None, offset=None, driver='GTiff', ext='.tif', ov=None, stats=False):
    a = a if a.ndim == 3 else a[None]; p = new(ext); d = gdal.GetDriverByName(driver).Create(p, a.shape[2], a.shape[1], a.shape[0], kind or gdal.GDT_Float32, list(opt)); d.SetGeoTransform(gt); s = osr.SpatialReference(); s.ImportFromEPSG(32633); d.SetProjection(s.ExportToWkt())
    for i, x in enumerate(a):
        b = d.GetRasterBand(i + 1); nd is None or b.SetNoDataValue(nd); scale is None or b.SetScale(scale); offset is None or b.SetOffset(offset); b.WriteArray(x)
    d.SetMetadataItem('AREA_OR_POINT', 'Point'); d.SetMetadataItem('NOTE', 'keep me'); d.FlushCache()
    if stats: [d.GetRasterBand(i + 1).ComputeStatistics(False) for i in range(len(a))]; d.GetRasterBand(1).GetDefaultHistogram(force=1)
    if ov: d.BuildOverviews('AVERAGE', ov)
    d = None; return p
def read(p): return gdal.Open(p).ReadAsArray()
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
def fails(code, f, *a):
    try: f(*a)
    except Problem as e: return e.code == code
    except Exception as e: print('   other error', repr(e)[:200])
    return False
rng = np.random.default_rng(7); random.seed(7); dem = (rng.random((300, 700)) * 900).astype('f4')

# every number type: what goes in, what comes out, what is refused
NEW = int(gdal.VersionInfo()) >= 3070000; print('GDAL', gdal.__version__, 'numpy', np.__version__)
for kind, v, wrong in [x for x in ((gdal.GDT_Byte, 255, 256), (gdal.GDT_Int16, -32768, 32768), (gdal.GDT_UInt16, 65535, -1), (gdal.GDT_Int32, -2**31, 2**31), (gdal.GDT_UInt32, 2**32 - 1, -1), (getattr(gdal, 'GDT_Int64', None), 2**53 + 1, 2**63), (getattr(gdal, 'GDT_UInt64', None), 2**64 - 1, -1), (getattr(gdal, 'GDT_Int8', None), -128, 128), (gdal.GDT_Float32, 1.1, 1e39), (gdal.GDT_Float64, 1e300, math.inf)) if x[0]]:
    g = Grid(make(np.ones((9, 9)), kind)); name = gdal.GetDataTypeName(kind); t = new(); ok(name + ' set', g.set(1, 4, 5, v) == 1); ok(name + ' too large', fails('range' if g.info[1]['type'].kind in 'iu' else 'range_float', g.set, 1, 0, 0, wrong)); g.save_copy(t); x = read(t); ok(name + ' saved', x[4, 5] == g.info[1]['type'].type(v) and (np.delete(x.ravel(), 41) == 1).all(), x[4, 5])
    if g.info[1]['type'].kind in 'iu': ok(name + ' half', fails('whole', g.set, 1, 0, 0, 1.5))
g = Grid(make(np.ones((9, 9)), gdal.GDT_Byte, opt=['NBITS=4'])); ok('4 bits', g.set(1, 1, 1, 15) == 1 and fails('range', g.set, 1, 1, 1, 16)); t = new(); g.save_copy(t); ok('4 bits saved', read(t)[1, 1] == 15)
g = Grid(make(np.full((9, 9), 100), gdal.GDT_Int16, scale=.1, offset=5)); ok('scaled value', g.to_value(1, g.raw(1, 0, 0)) == 15.0); g.set(1, 0, 0, 20); t = new(); g.save_copy(t); d = gdal.Open(t); ok('scaled saved', read(t)[0, 0] == 150 and d.GetRasterBand(1).GetScale() == .1)
if not NEW: ok('signed bytes refused by old GDAL', fails('signed', Grid, make(np.ones((5, 5)), gdal.GDT_Byte, opt=['PIXELTYPE=SIGNEDBYTE'])))
# NoData
for nd in (-9999, math.nan):
    p = make(dem, nd=nd); g = Grid(p); g.set(1, 3, 3, None); ok(f'nodata {nd}', g.is_nodata(1, g.raw(1, 3, 3)) and not g.is_nodata(1, g.raw(1, 3, 4))); ok('nodata twice is no change', g.set(1, 3, 3, None) == 0); t = new(); g.save_copy(t); x = read(t)[3, 3]; ok('nodata saved', x == nd or (x != x and nd != nd)); ok('nodata cell gets a value', g.set(1, 3, 3, 7) == 1)
ok('no nodata defined', fails('no_nodata', Grid(make(dem)).set, 1, 0, 0, None))
ok('outside', fails('outside', Grid(make(dem)).set, 1, 300, 0, 1))
ok('complex refused', fails('complex', Grid, make(np.ones((5, 5)), gdal.GDT_CFloat32)))

# places and shapes, compared with a plain calculation for every cell; also turned and south-up grids
for gt in ((1000, 5, 0, 2000, 0, -5), (1000, 5, 0, 2000, 0, 5), (1000, 4, 3, 2000, 3, -4), (-3.2, .001, 0, 51, 0, -.0007)):
    g = Grid(make(dem[:60, :80], gt=gt)); rc = [(random.randrange(60), random.randrange(80)) for _ in range(50)]
    ok('cell', all(g.cell(*gdal.ApplyGeoTransform(gt, c + random.uniform(.01, .99), r + random.uniform(.01, .99))) == (r, c) for r, c in rc)); ok('cell outside', g.cell(*gdal.ApplyGeoTransform(gt, -.01, 5)) is None and g.cell(*gdal.ApplyGeoTransform(gt, 80.01, 5)) is None)
    for k in range(15):
        pts = [(random.uniform(-20, 100), random.uniform(-20, 80)) for _ in range(random.randint(3, 7))]; w = [gdal.ApplyGeoTransform(gt, *q) for q in pts + pts[:1]]; P = ogr.CreateGeometryFromWkt('POLYGON((' + ','.join(f'{x!r} {y!r}' for x, y in w) + '))')
        r, c = g.cells_in(P.ExportToWkb()); got = set(zip(r.tolist(), c.tolist())); want = set()
        for i in range(60):
            for j in range(80):
                inside = False
                for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                    if (y1 > i + .5) != (y2 > i + .5) and j + .5 < (x2 - x1) * (i + .5 - y1) / (y2 - y1) + x1: inside = not inside
                if inside: want.add((i, j))
        ok('polygon', got == want, (gt, len(got), len(want), sorted(got ^ want)[:5]))
        a, b = pts[:2]; L = ogr.CreateGeometryFromWkt('LINESTRING(' + ','.join('%r %r' % tuple(gdal.ApplyGeoTransform(gt, *q)) for q in (a, b)) + ')'); r, c = g.cells_in(L.ExportToWkb()); got = set(zip(r.tolist(), c.tolist()))
        walk = {(math.floor(a[1] + (b[1] - a[1]) * s / 20000), math.floor(a[0] + (b[0] - a[0]) * s / 20000)) for s in range(20001)}; walk = {(i, j) for i, j in walk if 0 <= i < 60 and 0 <= j < 80}; ok('line', walk <= got and len(got - walk) <= 2, (gt, len(got), len(walk), sorted(walk - got)[:4], sorted(got - walk)[:4]))
g = Grid(make(dem)); ok('shape outside', len(g.cells_in(ogr.CreateGeometryFromWkt('POINT(0 0)').ExportToWkb())[0]) == 0)
r, c = g.cells_in(ogr.CreateGeometryFromWkt('POINT(1012 1988)').ExportToWkb()); ok('point', list(zip(r, c)) == [(2, 2)], (r, c))

# shapes worked out in parts are the same as in one piece
g = Grid(make(dem))
for k in range(60):
    pts = [(random.choice((random.uniform(-20, 720), random.randrange(0, 700, 50))), random.choice((random.uniform(-20, 320), random.randrange(0, 300, 50)))) for _ in range(random.randint(3, 6))]; w = ','.join('%r %r' % tuple(gdal.ApplyGeoTransform(g.gt, *q)) for q in pts + pts[:1])
    for kind in ('POLYGON((%s))', 'LINESTRING(%s)'):
        x = []
        for core.PART in (4096, 50): r, c = g.cells_in(ogr.CreateGeometryFromWkt(kind % w).ExportToWkb()); x.append(set(zip(r.tolist(), c.tolist()))); ok('no cell twice', len(x[-1]) == len(r))
        if kind[0] == 'P':   # only a cell whose centre lies exactly on the edge may go either way
            def off(r, c): return min(abs((x2 - x1) * (r + .5 - y1) - (y2 - y1) * (c + .5 - x1)) / (math.hypot(x2 - x1, y2 - y1) or 1) for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))
            ok('polygon in parts', all(off(*z) < 1e-6 for z in x[0] ^ x[1]), (len(x[0] ^ x[1]), max([off(*z) for z in x[0] ^ x[1]] or [0]))); continue
        # a line along a border may take the cells of either side; but no gap, and no cell it doesn't touch
        q = pts + pts[:1]; E = 1e-6
        def gaps(cells):
            n = 0
            for (x1, y1), (x2, y2) in zip(q, q[1:]):
                for i in range(1501):
                    u, v = x1 + (x2 - x1) * i / 1500, y1 + (y2 - y1) * i / 1500
                    if E < u < 700 - E and E < v < 300 - E: n += not any((a, b) in cells for a in {math.floor(v - E), math.floor(v + E)} for b in {math.floor(u - E), math.floor(u + E)})
            return n
        def far(r, c):
            for (x1, y1), (x2, y2) in zip(q, q[1:]):   # does the piece of line meet the cell, a hair larger?
                lo, hi = 0., 1.
                for o, d, m in ((x1, x2 - x1, c), (y1, y2 - y1, r)):
                    if d == 0:
                        if not m - E <= o <= m + 1 + E: lo = 2.
                    else: t1, t2 = sorted(((m - E - o) / d, (m + 1 + E - o) / d)); lo, hi = max(lo, t1), min(hi, t2)
                if lo <= hi: return False
            return True
        for name, cells in zip(('whole', 'parts'), x): ok(f'line ({name}): no gap', gaps(cells) == 0, (gaps(cells), q)); ok(f'line ({name}): no stray cell', not any(far(*z) for z in cells), [z for z in cells if far(*z)][:4])
core.PART = 4096

# 400 random steps of set, undo and redo against a second, very simple implementation
g = Grid(make(dem[None].repeat(2, 0), nd=-9999)); now = dem[None].repeat(2, 0).copy(); past, future = [], []
for i in range(400):
    k = random.random()
    if k < .55:
        b = random.randint(1, 2); m = random.choice((1, 3, 400, 20000)); r, c = rng.integers(0, 300, m), rng.integers(0, 700, m); v = random.choice((None, random.uniform(-5, 999), 5)); before = now.copy(); now[b - 1][r, c] = -9999 if v is None else np.float32(v); d = int((now != before).sum()); e = g.set(b, r, c, v); ok('changed cells', d == e, (d, e))
        if d: past.append(before); future = []
    elif k < .8: ok('undo', (g.undo() > 0) == bool(past)); past and (future.append(now), now := past.pop())
    else: ok('redo', (g.redo() > 0) == bool(future)); future and (past.append(now), now := future.pop())
    r, c = random.randrange(300), random.randrange(700); ok('value now', g.raw(1, r, c) == now[0][r, c])
t = new(); g.save_copy(t); ok('400 steps saved', (read(t) == now).all())
while g.undo(): pass
ok('all undone', g.count() == 0 and not g.blocks)

# the file around the cells stays what it was
for what, opt, kw in (('plain', [], {}), ('tiles+deflate+predictor', ['TILED=YES', 'COMPRESS=DEFLATE', 'PREDICTOR=3'], {}), ('lzw+overviews', ['COMPRESS=LZW'], dict(ov=[2, 4])), ('statistics', [], dict(stats=True)), ('bigtiff', ['BIGTIFF=YES'], {}), ('bands interleaved', ['INTERLEAVE=BAND'], {}), ('world file', ['TFW=YES'], {}), ('lerc', ['COMPRESS=LERC', 'MAX_Z_ERROR=0.5'], {}), ('sparse', ['SPARSE_OK=TRUE', 'TILED=YES'], {})):
    try: p = make(dem[None].repeat(3, 0), nd=-9999, opt=opt, **kw)
    except RuntimeError as e: print('     left out:', what, str(e)[:80]); continue
    h = {f: sha(f) for f in gdal.Open(p).GetFileList()}; old = gdal.Open(p); g = Grid(p); r, c = rng.integers(0, 300, 50), rng.integers(0, 700, 50); g.set(2, r, c, 1234.5); t = new(); g.save_copy(t); d = gdal.Open(t); want = old.ReadAsArray(); want[1][r, c] = 1234.5
    ok(what + ': cells', (d.ReadAsArray() == want).all()); ok(what + ': original untouched', all(sha(f) == x for f, x in h.items())); ok(what + ': position, system, notes', d.GetGeoTransform() == old.GetGeoTransform() and d.GetProjection() == old.GetProjection() and d.GetMetadataItem('NOTE') == 'keep me' and d.GetMetadataItem('AREA_OR_POINT') == 'Point')
    if what != 'lerc': ok(what + ': structure', (d.GetMetadata('IMAGE_STRUCTURE'), d.GetRasterBand(1).GetBlockSize()) == (old.GetMetadata('IMAGE_STRUCTURE'), old.GetRasterBand(1).GetBlockSize()))
    ok(what + ': no old statistics', not any(k.startswith('STATISTICS') for k in d.GetRasterBand(2).GetMetadata()) and all(d.GetRasterBand(i).GetDefaultHistogram(force=0) is None for i in (1, 2, 3)), d.GetRasterBand(2).GetMetadata()); 'stats' in kw and ok('the original does have a histogram', old.GetRasterBand(1).GetDefaultHistogram(force=0) is not None); ok(what + ': same side files', len(d.GetFileList()) == len(old.GetFileList()), d.GetFileList())
    if 'ov' in kw: o = d.GetRasterBand(2).GetOverview(0).ReadAsArray(); q = want[1][:300, :700].reshape(150, 2, 350, 2).transpose(0, 2, 1, 3).reshape(150, 350, 4); mean = np.abs(o - q.mean(2)) < .01; one = (np.abs(o[:, :, None] - q) < .01).any(2); ok('overviews new', d.GetRasterBand(2).GetOverviewCount() == 2 and (mean.all() if NEW else (mean | one).all()), (mean.sum(), one.sum()))   # old GDAL does not note the method in the file
p = make(dem, opt=['COMPRESS=LZW']); gdal.Open(p).BuildOverviews('AVERAGE', [2]); ok('outside overview exists', os.path.exists(p + '.ovr')); g = Grid(p); g.set(1, 10, 10, 50000); t = new(); g.save_copy(t); d = gdal.Open(t); o = d.GetRasterBand(1).GetOverview(0); ok('outside overview new', o is not None and o.ReadAsArray()[5, 5] > 12000, o and o.ReadAsArray()[5, 5])
p = make(dem[:50, :50], driver='HFA', ext='.img'); g = Grid(p); g.set(1, 1, 1, 9); t = new(); g.save_copy(t); w = dem[:50, :50].copy(); w[1, 1] = 9; ok('other format becomes GeoTIFF', gdal.Open(t).GetDriver().ShortName == 'GTiff' and (read(t) == w).all())
p = new('.asc'); gdal.GetDriverByName('AAIGrid').CreateCopy(p, gdal.Open(make(np.round(dem[:20, :20])))); g = Grid(p); g.set(1, 1, 1, 9); t = new(); g.save_copy(t); ok('ascii grid', read(t)[1, 1] == 9)
p = make(dem[None].repeat(3, 0) / 4, gdal.GDT_Byte, opt=['COMPRESS=JPEG']); g = Grid(p); g.set(1, 1, 1, 9); t = new(); w = read(p); w[0, 1, 1] = 9; g.save_copy(t); ok('jpeg: neighbours unchanged', (read(t) == w).all())

# found by the outside review
for size, ext in ((1001, False), (1001, True), (777, False)):
    a = np.zeros((size, size), 'f4'); p = make(a, ov=None if ext else [2, 4, 8, 16, 32, 64, 128]); ext and gdal.Open(p).BuildOverviews('NEAREST', [2, 4, 8, 16, 32, 64, 128]); g = Grid(p); r, c = np.mgrid[0:size, 0:size]; g.set(1, r.ravel(), c.ravel(), 7); t = new(); g.save_copy(t); d, o = gdal.Open(t), gdal.Open(p); S = lambda d: [(x.XSize, x.YSize) for x in (d.GetRasterBand(1).GetOverview(i) for i in range(d.GetRasterBand(1).GetOverviewCount()))]
    ok(f'every overview is new ({size}, {ext})', S(d) == S(o) and len(S(d)) == 7 and all((d.GetRasterBand(1).GetOverview(i).ReadAsArray() == 7).all() for i in range(7)), (S(d), S(o)))
for k, nd in ((gdal.GDT_Byte, -9999), (gdal.GDT_Byte, 256), (gdal.GDT_Byte, .5), (gdal.GDT_UInt16, -9999), (gdal.GDT_Int16, -3.4e38), (gdal.GDT_Byte, math.nan)):
    p = make(np.full((9, 9), 241), k, nd=nd); o = gdal.Open(p); g = Grid(p); ok(f'nodata {nd} that cannot occur', not g.is_nodata(1, g.raw(1, 0, 0)) and fails('no_nodata', g.set, 1, 2, 2, None)); g.set(1, 1, 1, 0); ok('0 is not nodata', not g.is_nodata(1, g.raw(1, 1, 1))); t = new(); g.save_copy(t); d = gdal.Open(t); x, y = d.GetRasterBand(1).GetNoDataValue(), o.GetRasterBand(1).GetNoDataValue(); ok('and stays in the file', x == y or (x != x and y != y), (x, y))
p = new(); d = gdal.GetDriverByName('GTiff').Create(p, 50, 50); d.SetGCPs([gdal.GCP(x, y, 0, x / 2, y / 2) for x, y in ((0, 0), (100, 0), (0, 100), (100, 100))], ''); d = None; ok('control points refused', fails('no_position', Grid, p))
p = new(); d = gdal.GetDriverByName('GTiff').Create(p, 50, 50); d = None; ok('no position: below zero, as QGIS', Grid(p).cell(3.5, -7.5) == (7, 3))
p = make(dem); d = gdal.Open(p, 1); d.CreateMaskBand(gdal.GMF_PER_DATASET); d = None; ok('mask refused', fails('mask', Grid, p))
p = make(dem[:60, :60], driver='HFA', ext='.img'); gdal.Open(p, 1).BuildOverviews('NEAREST', [2, 4]); g = Grid(p); g.set(1, range(60), range(60), 5); t = new(); g.save_copy(t); d = gdal.Open(t); ok('converted file keeps its overviews', d.GetRasterBand(1).GetOverviewCount() == 2 and d.GetRasterBand(1).GetOverview(0).ReadAsArray()[3, 3] == 5); ok('stop while converting', fails('stopped', g.save_copy, new(), lambda q: q < .01))
import xml.etree.ElementTree as ET
from core import _clean_xml
def alike(x, y): return x.tag == y.tag and x.attrib == y.attrib and (x.text or '').strip() == (y.text or '').strip() and len(x) == len(y) and all(alike(a, b) for a, b in zip(x, y))
side = {'plain': '<PAMDataset><Metadata><MDI key="A">1</MDI></Metadata></PAMDataset>',
        'all': '<?xml version="1.0"?>\n<!-- hi --><PAMDataset><PAMRasterBand band="1"><Description>Höhe &lt;m&gt; &amp; "x" \'y\'</Description><Histograms><HistItem><HistMin>1</HistMin></HistItem></Histograms><Metadata><MDI key="STATISTICS_MEAN">5</MDI><MDI key="Ü&amp;&quot;">a  b</MDI><MDI>no key</MDI><MDI key="">e</MDI></Metadata></PAMRasterBand></PAMDataset>',
        'domain': '<PAMDataset><SRS>PROJCS["a",UNIT["m",1]]</SRS><Metadata domain="xml:ESRI" format="xml"><G xsi:type="t" xmlns:xsi="http://x/y"><V/></G></Metadata><GeoTransform> 1.0, 2</GeoTransform></PAMDataset>'}
for kind, x in side.items():
    for enc in ('utf-8', 'utf-8-sig') + (('latin-1',) if kind == 'all' else ()):
        d = tempfile.mkdtemp(dir=T); a, b = d + '/a.xml', d + '/b.xml'; open(a, 'wb').write((x.replace('version="1.0"', 'version="1.0" encoding="ISO-8859-1"') if enc == 'latin-1' else x).encode(enc)); _clean_xml(a, b)
        w = ET.parse(a)
        for q in list(w.iter()):
            for c in list(q):
                if c.tag == 'Histograms' or (c.tag == 'MDI' and (c.get('key') or '').startswith('STATISTICS_')): q.remove(c)
        ok(f'side file {kind} {enc}', alike(w.getroot(), ET.parse(b).getroot()))
bomb = '<!DOCTYPE z [<!ENTITY a "' + 'x' * 1000 + '">' + ''.join(f'<!ENTITY {c} "{("&" + p + ";") * 10}">' for p, c in zip('abcdefgh', 'bcdefghi')) + ']><PAMDataset><D>&i;</D></PAMDataset>'
d = tempfile.mkdtemp(dir=T); open(d + '/a', 'w').write(bomb); t0 = time.time(); _clean_xml(d + '/a', d + '/b'); ok('file meant to fill the memory', time.time() - t0 < 2 and (not os.path.exists(d + '/b') or os.path.getsize(d + '/b') < 20000))
p = make(dem); open(p + '.aux.xml', 'w').write('<PAMDataset><broken'); g = Grid(p); g.set(1, 1, 1, 5); t = new(); g.save_copy(t); ok('broken side file', read(t)[1, 1] == 5)
p = new(); gdal.GetDriverByName('GTiff').Create(p, 12000, 12000, 1, gdal.GDT_Byte, ['SPARSE_OK=TRUE', 'TILED=YES']); L = ogr.CreateGeometryFromWkt('LINESTRING(0.5 -0.5,11999.5 -11999.5)'); g = Grid(p); r, c = g.cells_in(L.ExportToWkb()); ok('long line over a large grid', 12000 <= len(r) <= 36000 and len(set(zip(r.tolist(), c.tolist()))) == len(r) and set(range(12000)) == set(r.tolist()), len(r))
ok('text of values', Grid(make(np.full((3, 3), .1))).text(1, np.float32(.1)) == '0.1' and Grid(make(np.full((3, 3), 1 / 3), gdal.GDT_Float64)).text(1, np.float64(1 / 3)) == '0.3333333333333333')
if os.path.isdir('/proc/self/fd'):
    for how in ('stop', 'error'):
        p = make(dem); g = Grid(p); g.set(1, 1, 1, 5); held = []; rm = core._remove; core._remove = lambda f: (held.append([x for x in (os.path.realpath('/proc/self/fd/' + n) for n in os.listdir('/proc/self/fd')) if '~' in x]), rm(f))[1]; e_ = Grid._edit
        if how == 'error': Grid._edit = lambda self, out: 1 / 0
        try: g.save_copy(new(), lambda q: q < .7)
        except (Problem, ZeroDivisionError): pass
        core._remove = rm; Grid._edit = e_; ok(f'{how}: file closed before it is deleted', held and not any(held), held)

# nothing is overwritten, nothing is left behind when something goes wrong
left = lambda: [f for f in os.listdir(T) if f.startswith('~')]
p = make(dem); g = Grid(p); g.set(1, 1, 1, 9); h = sha(p); ok('not onto itself', fails('exists', g.save_copy, p) and sha(p) == h)
for side in ('.tif', '.tif.aux.xml', '.tif.ovr', '.tfw'):
    s = new(''); open(s + side, 'w').write('mine'); ok('not over ' + side, fails('exists', g.save_copy, s + '.tif') and open(s + side).read() == 'mine')
ok('only tif', fails('ending', g.save_copy, new('.png'))); ok('no folder', fails('folder', g.save_copy, T + '/none/x.tif'))
for at in (0, .2, .55, .7): t = new(); ok(f'stop at {at}', fails('stopped', g.save_copy, t, lambda q: q < at) and not os.path.exists(t))
real = Grid._edit
def wrong(self, out): real(self, out); b = out.GetRasterBand(1); a = b.ReadAsArray(200, 200, 1, 1); b.WriteArray(a + 1, 200, 200)
Grid._edit = wrong; t = new(); ok('a wrong neighbour is noticed', fails('compare', g.save_copy, t) and not os.path.exists(t)); Grid._edit = real
Grid._edit = lambda self, out: None; ok('a missing edit is noticed', fails('compare', g.save_copy, t) and not os.path.exists(t)); Grid._edit = real
hit = []; rep = os.replace
def somebody(self, out, pr=core.Grid._compare): hit.append(1); open(t, 'w').write('mine'); return pr(self, out, lambda q: True)
cmp = Grid._compare; Grid._compare = lambda self, tmp, pr: somebody(self, tmp, cmp); ok('a file that appears meanwhile', fails('exists', g.save_copy, t) and hit and open(t).read() == 'mine'); Grid._compare = cmp
oo = os.open
def late(f, *a): hit.append(3); open(f, 'w').write('mine'); return oo(f, *a)
os.open = late; t = new(); x = fails('exists', g.save_copy, t); os.open = oo; ok('a file that appears in the last moment', x and 3 in hit and open(t).read() == 'mine')
def boom(a, b): hit.append(2); raise PermissionError('no')
os.replace = boom; t = new()
try: g.save_copy(t); ok('rename fails', False)
except PermissionError: ok('rename fails: no empty file', 2 in hit and not os.path.exists(t))
os.replace = rep
time.sleep(.02); os.utime(p); ok('original changed meanwhile', fails('changed', g.save_copy, new())); ok('nothing left behind', not left(), left())
try: Grid(T + '/none.tif'); ok('missing file', False)
except RuntimeError: ok('missing file', True)
p = new(); gdal.GetDriverByName('GTiff').Create(p, 90000, 90000, 1, gdal.GDT_Byte, ['SPARSE_OK=TRUE', 'TILED=YES', 'BIGTIFF=YES']); s = time.time(); r, c = Grid(p).cells_in(ogr.CreateGeometryFromWkt('LINESTRING(0.5 -0.5,89999.5 -89999.5)').ExportToWkb()); s = time.time() - s; ok('line over 90,000 x 90,000 cells is quick', set(r.tolist()) == set(range(90000)) and len(r) == 90000 and s < 2, (s, len(r))); print(f'     line over 90,000 x 90,000 cells: {s:.1f} s')
# size
if 'small' in sys.argv: print(good, 'of', good + bad, 'right, without the large grid'); sys.exit(bad > 0)
big = make(np.zeros((6000, 8000), 'f4'), opt=['TILED=YES', 'COMPRESS=DEFLATE']); g = Grid(big); s = time.time(); r, c = np.mgrid[0:2000, 0:2400]; g.set(1, r.ravel(), c.ravel(), 5); a = time.time(); t = new(); g.save_copy(t); e = time.time(); ok('4.8 million cells at once', int((read(t) == 5).sum()) == 4800000); g.undo(); ok('and undone', g.count() == 0); print(f'     4.8 million cells: set {a - s:.1f} s, save and compare 48 million {e - a:.1f} s')
print(good, 'of', good + bad, 'right'); sys.exit(bad > 0)
