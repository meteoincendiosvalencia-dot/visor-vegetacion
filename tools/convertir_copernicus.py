#!/usr/bin/env python3
"""Importación LOCAL de un producto ERA5-Drought (NetCDF o GeoTIFF) a Leaflet.

Conserva la resolución nativa 0,25°: no genera detalle espacial inexistente.
Recorta la transparencia visual al límite del SHP CV convertido en GeoJSON;
la imagen de valores mantiene un píxel por celda meteorológica.
No hace llamadas a Copernicus ni modifica GitHub.

Ejemplo:
 python tools/convertir_copernicus.py --entrada spi03_gamma_global_era5_moda_ref1991to2020_202609.nc --indice spi3 --mes 2026-09
"""
import argparse
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets' / 'indices'
CV_GEOJSON = ROOT / 'assets' / 'comunitat_valenciana.geojson'
RASTER_EDGE_FACTOR = 128  # borde cartográfico fino; cada bloque sigue siendo una celda ERA5 de 0,25°
KNOWN = {'spi3':('spi',3), 'spei3':('spei',3), 'spei6':('spei',6), 'spei12':('spei',12)}
# Escala compartida de 9 categorías SPI/SPEI. Colores tomados aproximadamente
# de la imagen de referencia que proporcionó el usuario el 10/12/2026.
# No es una paleta oficial obligatoria de Copernicus; umbrales sin cambios.
CLASSES = [
 ('Extremadamente húmedo','#0419FE'),('Muy húmedo','#2998FD'),
 ('Húmedo','#71E1FD'),('Ligeramente húmedo','#AFFBD9'),
 ('Normal','#DDF9A6'),('Ligeramente seco','#FEF172'),
 ('Seco','#FC971F'),('Muy seco','#FB5F10'),('Extremadamente seco','#E8090E')]
THRESHOLDS = [-2.,-1.5,-1.,-.5,.5,1.,1.5,2.]
@lru_cache(maxsize=1)
def _cv_geometry():
 from shapely.geometry import shape
 from shapely.ops import unary_union
 obj=json.loads(CV_GEOJSON.read_text(encoding='utf-8'))
 geometry=unary_union([shape(f['geometry']) for f in obj['features']]) if obj['type']=='FeatureCollection' else shape(obj['geometry'])
 if geometry.is_empty or not geometry.is_valid:
  raise ValueError('Límite de Comunitat Valenciana vacío o no válido')
 return geometry


def _cv_bbox():
 return _cv_geometry().bounds



def _get_nc(filename, var_name):
 import xarray as xr
 with xr.open_dataset(filename, decode_times=False) as ds:
  if var_name:
   if var_name not in ds.data_vars: raise ValueError(f'Variable {var_name} inexistente: {list(ds.data_vars)}')
   v=ds[var_name]
  else:
   candidate=[x for x in ds.data_vars if x.lower().startswith(('spi','spei'))]
   if len(candidate)!=1:
    candidate=[x for x in ds.data_vars if len(ds[x].dims)>=2 and ds[x].dtype.kind in 'fi']
   if len(candidate)!=1: raise ValueError(f'Se requiere --variable; candidatas: {candidate}')
   v=ds[candidate[0]]
  lat_name=next((x for x in ['latitude','lat'] if x in v.coords),None)
  lon_name=next((x for x in ['longitude','lon'] if x in v.coords),None)
  if not lat_name or not lon_name: raise ValueError(f'No se encontraron coordenadas de latitud/longitud: {v.dims}')
  for dim in v.dims:
   if dim not in (lat_name,lon_name):
    if int(v.sizes[dim])!=1: raise ValueError(f'{dim} tiene {v.sizes[dim]} valores; extrae un solo mes antes de continuar')
    v=v.isel({dim:0})
  v=v.transpose(lat_name,lon_name)
  lats=np.asarray(v.coords[lat_name].values,dtype=np.float64)
  lons=np.asarray(v.coords[lon_name].values,dtype=np.float64)
  z=np.asarray(v.values,dtype=np.float32)
 return lats,lons,z


def _get_tif(filename):
 import rasterio
 from rasterio.crs import CRS
 with rasterio.open(filename) as src:
  if src.crs!=CRS.from_epsg(4326): raise ValueError('GeoTIFF debe estar en EPSG:4326; no se reproyectan índices.')
  if abs(src.transform.b)>1e-8 or abs(src.transform.d)>1e-8: raise ValueError('GeoTIFF girado no admitido')
  xmin,ymin,xmax,ymax=_cv_bbox()
  window=src.window(xmin-.25,ymin-.25,xmax+.25,ymax+.25).round_offsets().round_lengths()
  from rasterio.windows import Window
  row0=max(0,int(window.row_off));col0=max(0,int(window.col_off))
  row1=min(src.height,int(window.row_off+window.height));col1=min(src.width,int(window.col_off+window.width))
  if row1<=row0 or col1<=col0:raise ValueError('Sin intersección geográfica con la Comunitat Valenciana')
  sub=Window(col0,row0,col1-col0,row1-row0)
  a=src.read(1,window=sub,masked=True).filled(np.nan).astype(np.float32)
  x,y=src.xy(row0,col0,offset='center');dx,dy=src.res
  return y+np.arange(a.shape[0])*src.transform.e, x+np.arange(a.shape[1])*src.transform.a, a


def _grid(lats,lons,z):
 if z.shape!=(len(lats),len(lons)):raise ValueError('Forma del raster incompatible con coordenadas')
 if len(lats)<2 or len(lons)<2:raise ValueError('La malla de entrada tiene menos de dos celdas por dimensión')
 lons=((lons+180)%360)-180 # ERA5 emplea longitudes 0–360.
 rows=np.argsort(-lats);cols=np.argsort(lons)
 lats,lons,z=lats[rows],lons[cols],z[rows][:,cols]
 # Zona pequeña, con margen suficiente para abarcar celdas que cortan el límite.
 dx=float(np.median(np.diff(lons)));dy=float(np.median(-np.diff(lats)))
 if not (.249<dx<.251 and .249<dy<.251):
  raise ValueError(f'Resolución {dx:.4f}° × {dy:.4f}°: se esperaba ERA5-Drought a 0,25°. No remuestrear silenciosamente.')
 west,south,east,north=_cv_bbox()
 selx=np.where((lons>=west-dx/2)&(lons<=east+dx/2))[0]
 sely=np.where((lats>=south-dy/2)&(lats<=north+dy/2))[0]
 if not len(selx) or not len(sely):raise ValueError('Sin celdas de la Comunitat Valenciana')
 return lats[sely],lons[selx],z[np.ix_(sely,selx)],dx,dy


def _cv_cell_mask(lats,lons,dx,dy):
 """Celdas con superficie de intersección real con el polígono autonómico.

 No se descartan celdas costeras que solo están parcialmente dentro de CV.
 """
 from shapely.geometry import box
 g=_cv_geometry()
 return np.array([[g.intersection(box(float(x-dx/2),float(y-dy/2),
                                float(x+dx/2),float(y+dy/2))).area>0
                   for x in lons] for y in lats], dtype=bool)


def _cv_web_mercator_map(rgba, lats, lons, dx, dy, factor=RASTER_EDGE_FACTOR):
 """Dibuja solo para pantalla en EPSG:3857, con vecino más próximo.

 La cuadrícula NUMÉRICA sigue intacta en EPSG:4326. Se reproyecta solo
 la visualización (sin interpolar valores) porque Leaflet imageOverlay
 usa Web Mercator y de otro modo desplazaría bordes y celdas.
 """
 from shapely.geometry import mapping
 from rasterio.features import rasterize
 from rasterio.transform import from_origin, from_bounds
 from rasterio.warp import reproject, transform_geom, transform_bounds, Resampling
 west,south,east,north=[float(lons[0]-dx/2),float(lats[-1]-dy/2),
                        float(lons[-1]+dx/2),float(lats[0]+dy/2)]
 westm,southm,eastm,northm=transform_bounds('EPSG:4326','EPSG:3857',west,south,east,north)
 height,width=rgba.shape[0]*factor,rgba.shape[1]*factor
 src_transform=from_origin(west,north,dx,dy)
 dst_transform=from_bounds(westm,southm,eastm,northm,width,height)
 out=np.zeros((height,width,4),dtype=np.uint8)
 for band in range(4):
  reproject(source=rgba[:,:,band], destination=out[:,:,band],
   src_transform=src_transform,src_crs='EPSG:4326',
   dst_transform=dst_transform,dst_crs='EPSG:3857',
   resampling=Resampling.nearest)
 cv3857=transform_geom('EPSG:4326','EPSG:3857',mapping(_cv_geometry()))
 alpha=rasterize([(cv3857,255)],out_shape=(height,width),
  transform=dst_transform,fill=0,dtype=np.uint8,all_touched=False)
 out[:,:,3]=np.minimum(out[:,:,3],alpha)
 return out


def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--entrada',type=Path,required=True,help='Archivo NetCDF .nc o GeoTIFF .tif local, sin descargas')
 p.add_argument('--indice',choices=KNOWN,required=True)
 p.add_argument('--mes',required=True,help='Mes REAL del producto YYYY-MM')
 p.add_argument('--variable',help='Nombre de variable NetCDF si hay varias')
 p.add_argument('--salida',type=Path,help='Directorio final (por defecto assets/indices/<indice>)')
 args=p.parse_args(argv)
 if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',args.mes):p.error('El mes debe escribirse YYYY-MM')
 if not args.entrada.is_file():p.error('Archivo de entrada inexistente')
 # En archivos oficiales, la fecha y el índice suelen figurar en el nombre.
 # Rechazar contradicciones en vez de etiquetar otra fecha como si fuera el mes solicitado.
 year_months=re.findall(r'(?<!\d)(20\d{4})(?!\d)',args.entrada.stem)
 if year_months and args.mes.replace('-','') not in year_months:
  p.error(f'El mes {args.mes} no coincide con la fecha del archivo: {year_months}')
 file_index=re.search(r'(?<![a-z])(spi|spei)0?(3|6|12)(?:[_-]|$)',args.entrada.stem,re.I)
 if file_index and (file_index.group(1).lower()+file_index.group(2))!=args.indice:
  p.error(f'El índice {args.indice} no coincide con el tipo de archivo: {file_index.group(0)}')
 if args.entrada.suffix.lower()=='.nc':lat,lon,z=_get_nc(args.entrada,args.variable)
 elif args.entrada.suffix.lower() in ('.tif','.tiff'):lat,lon,z=_get_tif(args.entrada)
 else:p.error('Solo se aceptan .nc y .tif/.tiff')
 lat,lon,z,dx,dy=_grid(lat,lon,z)
 valid=np.isfinite(z)&(z>=-8)&(z<=8)&_cv_cell_mask(lat,lon,dx,dy)
 if not valid.any():raise ValueError('Ninguna celda válida dentro de la Comunitat Valenciana; no se guardan productos')
 # Data validity and colour classification are computed from the exact same values.
 k=8-np.digitize(z,THRESHOLDS).astype(np.int16)
 rgba=np.zeros((*z.shape,4),dtype=np.uint8)
 for i,(_,color) in enumerate(CLASSES):
  rgb=bytes.fromhex(color[1:]);rgba[(k==i)&valid,:3]=tuple(rgb)
 # Únicamente la representación WEB se reproyecta a EPSG:3857,
 # sin interpolación: cada píxel recibe el color de su celda ERA5.
 # El borde autonómico se rasteriza en el mismo CRS de Leaflet.
 rgba[valid,3]=255
 highres=_cv_web_mercator_map(rgba,lat,lon,dx,dy)
 encoded=np.zeros_like(rgba)
 v=np.clip(np.rint((z[valid]+8)*4000),0,65535).astype(np.uint16)
 encoded[valid,0]=(v>>8).astype(np.uint8)
 encoded[valid,1]=(v&255).astype(np.uint8)
 encoded[valid,3]=255
 out=args.salida or OUT/args.indice
 out.mkdir(parents=True,exist_ok=True)
 Image.fromarray(highres,'RGBA').save(out/'map.png', optimize=True)
 Image.fromarray(encoded,'RGBA').save(out/'values.png', optimize=True)
 typeid,period=KNOWN[args.indice]
 name=('SPI' if typeid=='spi' else 'SPEI')+f' · {period} meses'
 legend=[{'label':label,'color':color} for label,color in CLASSES]
 bbox=[float(lon[0]-dx/2),float(lat[-1]-dy/2),float(lon[-1]+dx/2),float(lat[0]+dy/2)]
 m={'version':1,'id':args.indice,'status':'published', 'label':name,
 'source':'Copernicus Climate Change Service · ERA5-Drought v1.0',
 'source_url':'https://cds.climate.copernicus.eu/datasets/derived-drought-historical-monthly',
 'data_date':args.mes,'temporal_resolution':'monthly','reference_period':'1991–2020',
 'native_resolution_degrees':0.25,'image':'map.png','values_image':'values.png',
 'image_width':int(len(lon)*RASTER_EDGE_FACTOR),'image_height':int(len(lat)*RASTER_EDGE_FACTOR),
 'values_width':int(len(lon)),'values_height':int(len(lat)),
 'image_crs':'EPSG:3857','values_crs':'EPSG:4326',
 'bounds_wgs84':bbox,'encoding':{'type':'rg16','scale':4000,'offset':-8},
 'legend':legend,'decimals':2,'unit':'','valid_pixel_count':int(valid.sum()),
 'style_status':'paleta_usuario_9_clases','style_version':'paleta_referencia_2026_12_10',
 'clip_scope':'Comunitat Valenciana',
 'clip_geometry':'assets/comunitat_valenciana.geojson',
 'clip_method':'Máscara alfa exacta de límite autonómico derivado de SHP CV en Web Mercator (128 subpíxeles visuales por celda, vecino más próximo)',
 'notes':'Malla numérica original 0,25° EPSG:4326. Visualización EPSG:3857 por vecino más próximo, sin interpolación meteorológica. Bordes transparentes al límite autonómico. Consulta numérica solo dentro de CV.'}
 (out/'manifest.json').write_text(json.dumps(m,indent=2,ensure_ascii=False),encoding='utf-8')
 print(f'{name} {args.mes}: {valid.sum()} celdas válidas (con intersección CV) / {z.size} · {len(lon)}×{len(lat)} · {out}')
 return 0

if __name__=='__main__':raise SystemExit(main())
