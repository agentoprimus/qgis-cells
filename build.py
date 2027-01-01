#!/usr/bin/python3
"""Makes dist/cell_editor-VERSION.zip for QGIS."""
import os, re, zipfile
here = os.path.dirname(os.path.abspath(__file__)); v = re.search(r'^version=(.+)$', open(here + '/cell_editor/metadata.txt').read(), re.M)[1]; os.makedirs(here + '/dist', exist_ok=True); out = f'{here}/dist/cell_editor-{v}.zip'
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in sorted(os.listdir(here + '/cell_editor')):
        if os.path.isfile(f'{here}/cell_editor/{f}'): i = zipfile.ZipInfo('cell_editor/' + f, (2027, 1, 1, 0, 0, 0)); i.external_attr = 0o644 << 16; i.compress_type = zipfile.ZIP_DEFLATED; z.writestr(i, open(f'{here}/cell_editor/{f}', 'rb').read())
print(out, os.path.getsize(out), 'bytes')
