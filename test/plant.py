"""Plants one fault at a time in the core; the core test must notice each of them: python3 test/plant.py"""
import os, sys, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); src = open(here + '/cell_editor/core.py').read()
F = [('undo forgets which cells were edits', 'm[r, c] = was', 'm[r, c] = False'), ('a new edit keeps the redo list', 'self.done.append(step); self.undone = []', 'self.done.append(step)'), ('lines skip a row now and then', 'for o, d in ((x1, dx), (y1, dy)):', 'for o, d in ((x1, dx),):'), ('polygons take every touched cell', 'burn_values=[1])', "burn_values=[1], options=['ALL_TOUCHED=TRUE'])"),
     ('integers are cut off silently', "if not i['low'] <= v <= i['high']: raise", "if False: raise"), ('scale ignored when writing', "(value - i['offset']) / i['scale']", 'value'), ('lossy files copied as they are', "LOSSY = ('JPEG', ", "LOSSY = ("), ('old statistics stay', "k.startswith('STATISTICS_') for k in md", "False for k in md"),
     ('overviews stay old', 'gdal.RegenerateOverviews(o,', '(lambda *a: 0)(o,'), ('parts of a shape left out', 'for x in range(c0, c1, S):', 'for x in range(c0, max(c0 + 1, c1 - S), S):'), ('NoData of another type', 'return n if math.isfinite(n) and n == int(n) and low <= n <= high else None', 'return n'), ('files stay open', 'traceback.clear_frames(e.__traceback__)', 'pass'), ('control points ignored', "if gt is None and (", 'if False and ('), ('no comparison', 'self._compare(tmp, lambda', '(lambda *a: 0)(tmp, lambda'), ('comparison skips the edits', 'if k: part = want', 'if False: part = want'), ('existing files not looked for', 'if os.path.lexists(f): raise', 'if False: raise'), ('name not reserved', 'os.O_CREAT | os.O_EXCL', 'os.O_CREAT'),
     ('leftovers stay', "if f.startswith(mark): _remove(os.path.join(folder, f))", "pass"), ('empty file stays after an error', 'for f in final: _remove(f)', 'pass'), ('changed original not noticed', "if self._stamp() != self.stamp: raise Problem('changed')", 'pass'), ('last column lost', 'min(B, self.width - bc * B)', 'min(B, self.width - bc * B - 1)'), ('histograms stay', "c.tag == 'Histograms' or", '')]
assert all(f[1] in src for f in F), [f[0] for f in F if f[1] not in src]
def run(f):
    d = tempfile.mkdtemp(prefix='plant.', dir=os.environ.get('CELLS_TMP')); os.mkdir(d + '/tmp'); shutil.copytree(here + '/test', d + '/test'); os.mkdir(d + '/cell_editor'); assert f[1] in src, f[0]; open(d + '/cell_editor/core.py', 'w').write(src.replace(f[1], f[2]))
    try: r = subprocess.run([sys.executable, d + '/test/core.py', 'small'], env={**os.environ, 'CELLS_TMP': d + '/tmp'}, capture_output=True, text=True, timeout=100); L = [l for l in (r.stdout + r.stderr).split('\n') if 'BAD' in l or 'rror' in l or 'Problem' in l]; return f[0], r.returncode == 1 and bool(L), f'exit {r.returncode} ' + (L or ['nothing said'])[-1].strip()[:110]
    finally: shutil.rmtree(d)
with ThreadPoolExecutor(2) as x: R = list(x.map(run, F))
for name, code, line in R: print('noticed ' if code else 'MISSED  ', name, '|', line)
sys.exit(any(not c for _, c, _ in R))
