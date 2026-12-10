#!/usr/bin/env python3
"""Publicar una versión web ligera del CBH 2024 del ICV, sin Github Actions.

Usa el GeoTIFF original dentro de un ZIP, lo reproyecta por vecino más
próximo al visor Leaflet, recorta por el polígono provincial y genera:
- map.png: representación en colores (leyenda propia, no oficial ICV).
- values.png: valor CBH en centímetros (16 bits empaquetados en canales RG).
- manifest.json: fecha/producto, ámbito y metadatos numéricos.
"""

import argparse
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import from_bounds, from_origin
from rasterio.warp import reproject, Resampling

ROOT = Path(__file__).resolve().parents[1]
BOUNDS = (-1.679271175927163, 38.534098589468, 0.1249959139165868, 40.363559526968)
COLORS = [
    ('Menos de 0,5 m', '#eaf7e5', 0.5),
    ('0,5–1 m', '#c5e7db', 1),
    ('1–2 m', '#9ad5cf', 2),
    ('2–4 m', '#6db6ba', 4),
    ('4–8 m', '#428eac', 8),
    ('8–16 m', '#32668f', 16),
    ('Más de 16 m', '#203958', float('inf')),
]


def as_rgba(color):
    return tuple(int(color[i:i+2],16) for i in (1,3,5))


def generate(zip_path, output, width=1800, height=2200):
    province=json.loads((ROOT/'assets/provincia_valencia.geojson').read_text(encoding='utf-8'))
    geometry=province['features'][0]['geometry']
    transform=from_bounds(*BOUNDS,width,height)
    dst=np.full((height,width),np.nan,dtype=np.float32)
    # La reproyección directa del TIFF de 2,26 GB puede ser muy lenta dentro del ZIP.
    # Su fichero .ovr contiene una copia reducida y con overviews internas.
    # Se utiliza para la visualización web, sin alterar el original.
    with tempfile.TemporaryDirectory() as workdir:
        overview_path=Path(workdir)/'CBH_web_overviews.tif'
        with zipfile.ZipFile(zip_path) as zf, zf.open('CBH_arbolado_10x10.tif.ovr') as src_zip, overview_path.open('wb') as out:
            shutil.copyfileobj(src_zip,out)
        with rasterio.open('/vsizip/'+str(zip_path.resolve())+'/CBH_arbolado_10x10.tif') as original:
            source_crs=original.crs
            source_transform=original.transform
            nodata=original.nodata
        with rasterio.open(overview_path) as src:
            # .ovr comienza con una cuadrícula de 20 m en vez de 10 m.
            # Leemos la pirámide de 80 m sin georeferenciación incrustada.
            # Pasamos la matriz a reproject con su transformación calculada.
            low_width,low_height=2143,4105
            source_array=src.read(1,out_shape=(low_height,low_width),resampling=Resampling.nearest)
            overview_transform=from_origin(source_transform.c,source_transform.f,
                20*src.width/low_width,20*src.height/low_height)
            print('Overview reducido',source_array.shape,source_crs,flush=True)
            reproject(
                source=source_array,destination=dst,
                src_transform=overview_transform,src_crs=source_crs,src_nodata=nodata,
                dst_transform=transform,dst_crs='EPSG:4326',dst_nodata=np.nan,
                resampling=Resampling.nearest,num_threads=2,warp_mem_limit=256,
            )
    in_province=rasterize([(geometry,1)],out_shape=(height,width),transform=transform,fill=0,dtype='uint8')==1
    valid=np.isfinite(dst)&(dst>=0)&(dst<=100)&in_province
    print('Pixeles válidos',np.count_nonzero(valid), flush=True)
    if np.count_nonzero(valid)<1000:
        raise RuntimeError('No hay suficientes celdas CBH válidas. Revisar la fuente.')
    actual=dst[valid];print('Rango:',float(actual.min()),float(actual.max()),flush=True)
    output.mkdir(parents=True,exist_ok=True)
    visual=np.zeros((height,width,4),dtype=np.uint8)
    lower=float('-inf')
    for _label,color,upper in COLORS:
        take=valid&(dst>=lower)&(dst<upper)
        rgb=as_rgba(color)
        for c in range(3): visual[:,:,c][take]=rgb[c]
        visual[:,:,3][take]=255
        lower=upper
    Image.fromarray(visual,'RGBA').save(output/'map.png',optimize=True)
    # RG16: valor numérico original en centímetros, color NO codifica valor.
    raw=np.zeros((height,width),np.uint16)
    raw[valid]=np.clip(np.rint(dst[valid]*100),0,65535).astype(np.uint16)
    numeric=np.zeros_like(visual)
    numeric[:,:,0]=(raw>>8).astype(np.uint8)
    numeric[:,:,1]=(raw&255).astype(np.uint8)
    numeric[:,:,3][valid]=255
    Image.fromarray(numeric,'RGBA').save(output/'values.png',optimize=True)
    meta={
        'version':1,'id':'cbh','status':'published',
        'label':'CBH · Altura base de copa','source':'ICV · CBH arbolado (cartografía 2024)',
        'data_date':'2024','source_resolution_m':10,
        'image':'map.png','values_image':'values.png',
        'bounds_wgs84':list(BOUNDS),'image_width':width,'image_height':height,
        'legend':[{'label':lab,'color':col} for lab,col,_ in COLORS],
        'encoding':{'type':'rg16','scale':100,'offset':0},'decimals':2,'unit':'m',
        'valid_pixel_count':int(np.count_nonzero(valid)),
        'note':'CBH estructural histórico, no medición meteorológica actual. Producto web aproximado a partir de overviews del ICV, remuestreado por vecino más próximo.',
    }
    (output/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    # Comprobar que los valores codificados son los mismos que los rasterizados.
    sample=np.flatnonzero(valid.ravel())[::max(1,np.count_nonzero(valid)//80)][:80]
    for v in sample:
        y,x=np.unravel_index(v,dst.shape)
        coded=int(numeric[y,x,0])*256+int(numeric[y,x,1])
        if abs(coded/100-float(dst[y,x]))>0.0051:
            raise AssertionError('Error de reconstrucción numérica')
    print('PNG/mapa y rejilla: OK. Muestras validadas:',len(sample),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--zip',type=Path,required=True,help='ZIP original CBH del ICV')
    ap.add_argument('--salida',type=Path,default=ROOT/'assets/indices/cbh')
    args=ap.parse_args()
    generate(args.zip,args.salida)
