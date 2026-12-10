#!/usr/bin/env python3
"""Actualiza solo los colores de SPI/SPEI desde sus valores ya publicados.
No consulta Copernicus ni modifica values.png.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from PIL import Image
from convertir_copernicus import CLASSES, THRESHOLDS, _cv_cell_mask, _cv_web_mercator_map

ROOT=Path(__file__).resolve().parents[1]
IDS=('spi3','spei3','spei6','spei12')
STYLE_VERSION='paleta_referencia_2026_12_10'

def build(index,root=ROOT):
    folder=root/'assets'/'indices'/index
    meta=json.loads((folder/'manifest.json').read_text('utf-8'))
    if meta.get('id')!=index or meta.get('status')!='published':
        raise ValueError(f'{index}: índice sin publicación válida')
    if meta.get('clip_scope')!='Comunitat Valenciana' or meta.get('native_resolution_degrees')!=.25:
        raise ValueError(f'{index}: extensión o resolución incompatibles')
    if meta.get('encoding')!={'type':'rg16','scale':4000,'offset':-8}:
        raise ValueError(f'{index}: codificación inesperada')
    raw=np.asarray(Image.open(folder/'values.png').convert('RGBA'))
    h,w=raw.shape[:2]
    if (w,h)!=(meta['values_width'],meta['values_height']):
        raise ValueError(f'{index}: dimensiones de valores incorrectas')
    west,south,east,north=meta['bounds_wgs84']
    lat=north-.125-np.arange(h)*.25
    lon=west+.125+np.arange(w)*.25
    valid=raw[:,:,3]==255
    if np.any((raw[:,:,3]!=0)&(~valid)) or valid.sum()!=meta['valid_pixel_count']:
        raise ValueError(f'{index}: máscara numérica no válida')
    if np.any(valid & ~_cv_cell_mask(lat,lon,.25,.25)):
        raise ValueError(f'{index}: valores fuera del polígono CV')
    z=(raw[:,:,0].astype(np.uint32)*256+raw[:,:,1].astype(np.uint32))/4000.-8.
    if np.any((z[valid]<-8)|(z[valid]>8)):
        raise ValueError(f'{index}: valores numéricos fuera de rango')
    cls=8-np.digitize(z,THRESHOLDS)
    rgba=np.zeros((h,w,4),dtype=np.uint8)
    for i,(_,color) in enumerate(CLASSES):
        rgba[(cls==i)&valid,:3]=tuple(bytes.fromhex(color[1:]))
    rgba[valid,3]=255
    colored=_cv_web_mercator_map(rgba,lat,lon,.25,.25)
    with Image.open(folder/'map.png') as old:
        prev=np.asarray(old.convert('RGBA'))
    if prev.shape!=colored.shape or not np.array_equal(prev[:,:,3],colored[:,:,3]):
        raise ValueError(f'{index}: cambiaría la cobertura; operación cancelada')
    meta['legend']=[{'label':label,'color':color} for label,color in CLASSES]
    meta['style_status']='paleta_usuario_9_clases'
    meta['style_version']=STYLE_VERSION
    return Image.fromarray(colored,'RGBA'),meta

def main(root=ROOT):
    checked={index:build(index,root) for index in IDS}
    with TemporaryDirectory() as td:
        tmp=Path(td)
        for index,(image,meta) in checked.items():
            image.save(tmp/f'{index}.png',optimize=True)
            (tmp/f'{index}.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        for index in IDS:
            folder=root/'assets'/'indices'/index
            (folder/'map.png').write_bytes((tmp/f'{index}.png').read_bytes())
            (folder/'manifest.json').write_bytes((tmp/f'{index}.json').read_bytes())
            print(f'{index}: color actualizado, mes {checked[index][1]["data_date"]}, valores conservados')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
