"""Reaplica la paleta Scott-Burgan del manifiesto a los mosaicos numéricos.
Uso: desde la raíz de este paquete ejecutar `python tools/recolorear_scott.py`.
No se conecta a servicios externos.
"""
from pathlib import Path
import json
from PIL import Image
import numpy as np

root = Path(__file__).resolve().parents[1] / 'assets/scott'
manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
colors = np.zeros((256, 4), dtype=np.uint8)
classes = np.zeros(256, dtype=np.uint8)
for i in range(1, 22): classes[i] = i
classes[100:119] = 22
classes[201:220] = 1
for row in manifest['legend']:
    rgb = bytes.fromhex(row['color'].lstrip('#'))
    colors[row['class_id']] = [*rgb, 255]
for tile in manifest['tiles']:
    path = tile['file']
    codes = np.asarray(Image.open(root / 'code' / path).convert('L'))
    rgba = colors[classes[codes]].copy()
    rgba[codes == 0, 3] = 0
    Image.fromarray(rgba, 'RGBA').save(root / 'color' / path, optimize=True)
print('Recoloreados', len(manifest['tiles']), 'mosaicos a partir de los códigos originales.')
