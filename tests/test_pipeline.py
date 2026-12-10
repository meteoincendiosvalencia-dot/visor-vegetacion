"""Pruebas sin solicitudes de red ni productos publicados ficticios."""
import importlib.util
import json
from pathlib import Path
import sys
import numpy as np
import xarray as xr
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]

def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);obj=importlib.util.module_from_spec(spec);sys.modules[name]=obj;spec.loader.exec_module(obj);return obj

ava=module('ava',ROOT/'tools/actualizar_avamet.py')
cop=module('cop',ROOT/'tools/convertir_copernicus.py')

def test_avamet_parser_temperatura_humedad_y_antiguedad():
 code='c24m004e01'
 html='''<html><table><tbody><tr>
 <td><a href="/mxo_i.php?id=c24m004e01">Agullent</a></td><td>440 <small>+12</small></td>
 <td>23,6</td><td>20,1</td><td>28,4</td><td>15,4</td><td>25</td><td>60</td><td>0,0</td><td>3</td></tr>
 <tr><td><a href="https://www.avamet.org/mxo_i.php?id=c24m004e01">Agullent duplicada</a></td>
 <td>440</td><td>+59</td><td>21,0</td><td>19</td><td>27</td><td>10</td><td>21</td><td>70</td></tr>
 <tr><td><a href="/mxo_i.php?id=unauthorized">Otra</a></td><td>540</td><td>22</td><td>20</td><td>25</td><td>12</td><td>22</td><td>44</td></tr>
 </tbody></table></html>'''
 records=ava.parse_html(html,{code})
 assert set(records)=={code}
 assert records[code]=={'temperatura_c':23.6,'humedad_pct':60.0,'age_minutes':12}


def test_era5_netcdf_025_lons_0360_clipping(tmp_path):
 latitude=np.arange(41.125,37.125,-.25)
 longitude=np.r_[np.arange(357.75,360,.25),np.arange(0,1.25,.25)]
 arr=np.tile(np.linspace(-2.6,2.6,len(longitude)),(len(latitude),1)).astype('float32')
 file=tmp_path/'spi03_gamma_global_era5_moda_ref1991to2020_202609.nc'
 xr.Dataset({'spi03':(('latitude','longitude'),arr)},coords={'latitude':latitude,'longitude':longitude}).to_netcdf(file, engine='scipy')
 lat,lon,z=cop._get_nc(file,None)
 lat,lon,z,dx,dy=cop._grid(lat,lon,z)
 assert len(lat)>=12 and len(lon)>=9
 assert lat.min()<=37.875 and lat.max()>=40.75  # Alicante + Castellón
 assert lon.min()<=-1.5 and lon.max()>=.5
 assert dx==.25 and dy==.25
 mask=cop._cv_cell_mask(lat,lon,dx,dy)
 assert 0<mask.sum()<mask.size


def test_era5_legend_9_clases_y_mascara():
 assert len(cop.CLASSES)==9
 assert [color for _,color in cop.CLASSES]==['#0419FE','#2998FD','#71E1FD','#AFFBD9','#DDF9A6','#FEF172','#FC971F','#FB5F10','#E8090E']
 vals=np.array([-2.3,-1.7,-1.3,-.7,0.,.7,1.3,1.7,2.3])
 indexes=8-np.digitize(vals,cop.THRESHOLDS)
 assert indexes.tolist()==[8,7,6,5,4,3,2,1,0]


def test_cbh_real_product_y_scott_legend_integridad():
 scott=json.loads((ROOT/'assets/scott/manifest.json').read_text())
 cbh=json.loads((ROOT/'assets/indices/cbh/manifest.json').read_text())
 assert len(scott['tiles'])==46
 assert len(scott['legend'])==22
 assert cbh['status']=='published'
 img=Image.open(ROOT/'assets/indices/cbh/map.png')
 raw=Image.open(ROOT/'assets/indices/cbh/values.png')
 assert img.size==raw.size==(1800,2200)


def test_no_observaciones_falsas_en_avamet():
 data=json.loads((ROOT/'assets/avamet/observaciones.json').read_text())
 assert data.get('status')=='pending'
 assert not data.get('stations')


def test_limite_cv_tres_provincias_y_fuente_shp():
 from shapely.geometry import shape, Point
 obj=json.loads((ROOT/'assets/comunitat_valenciana.geojson').read_text())
 assert obj['features'][0]['properties']['geometrias_provinciales']==3
 assert obj['features'][0]['properties']['fuente_sha256']
 geom=shape(obj['features'][0]['geometry'])
 assert geom.is_valid
 for lat,lon in [(38.345,-.483),(39.470,-.376),(39.985,-.047)]:
  assert geom.covers(Point(lon,lat))
 for lat,lon in [(38.993,-1.858),(39.5,.6),(40.343,-1.106)]:
  assert not geom.covers(Point(lon,lat))


def test_spi_spei_recorte_autonomico_alpha_y_valores_nativos(tmp_path):
 from shapely.geometry import Point
 latitudes=np.arange(41.125,37.125,-.25)
 longitudes=np.r_[np.arange(357.75,360,.25),np.arange(0,1.25,.25)]
 arr=np.ones((len(latitudes),len(longitudes)),dtype='float32')*.75
 source=tmp_path/'spi03_gamma_global_era5_moda_ref1991to2020_202609.nc'
 xr.Dataset({'spi03':(('latitude','longitude'),arr)},coords={'latitude':latitudes,'longitude':longitudes}).to_netcdf(source,engine='scipy')
 out=tmp_path/'salida_spi'
 assert cop.main(['--entrada',str(source),'--indice','spi3','--mes','2026-09','--salida',str(out)])==0
 man=json.loads((out/'manifest.json').read_text(encoding='utf-8'))
 assert man['clip_scope']=='Comunitat Valenciana'
 assert man['clip_geometry']=='assets/comunitat_valenciana.geojson'
 assert man['native_resolution_degrees']==.25
 assert man['image_crs']=='EPSG:3857' and man['values_crs']=='EPSG:4326'
 col=Image.open(out/'map.png').convert('RGBA')
 raw=Image.open(out/'values.png').convert('RGBA')
 assert col.size==(raw.width*cop.RASTER_EDGE_FACTOR,raw.height*cop.RASTER_EDGE_FACTOR)
 assert col.size==(man['image_width'],man['image_height'])
 assert raw.size==(man['values_width'],man['values_height'])
 west,south,east,north=man['bounds_wgs84']
 def sample(im,lat,lon,mercator=False):
  from math import radians, pi, log, tan
  def merc_y(y):return log(tan(pi/4 + radians(y)/2))
  x=int((lon-west)/(east-west)*im.width)
  y=(merc_y(north)-merc_y(lat))/(merc_y(north)-merc_y(south)) if mercator else (north-lat)/(north-south)
  return im.getpixel((x,int(y*im.height)))
 for lat,lon in [(38.345,-.483),(39.470,-.376),(39.985,-.047)]:
  assert sample(col,lat,lon,mercator=True)[3]==255
  r,g,_,a=sample(raw,lat,lon)
  assert a==255 and abs((r*256+g)/4000.-8.-.75)<.0003
 # Mar, dentro de la extensión rectangular, debe ser transparente.
 for lat,lon in [(39.5,.6),(38.55,.65),(40.5,-1.4)]:
  assert sample(col,lat,lon,mercator=True)[3]==0
 # Hay realmente píxeles transparentes fuera del polígono, no solo un recorte BBOX.
 alpha=np.asarray(col)[:,:,3]
 assert np.any(alpha==0) and np.any(alpha==255)
 assert 0<man['valid_pixel_count']<raw.width*raw.height


def test_spatial_clip_alp_wms_separados():
 # Una capa de sequía no se anuncia disponible si no garantiza el polígono CV.
 html=(ROOT/'index.html').read_text(encoding='utf-8')
 assert 'pointInsideCV(latlng)' in html
 assert "droughtProducts=new Set(['spi3','spei3','spei6','spei12'])" in html
 assert 'assets/provincia_valencia.geojson' in html
 assert 'assets/comunitat_valenciana.geojson' in html


def test_cds_solicitudes_y_publicacion_cuatro_indices_sin_red(tmp_path):
 from zipfile import ZipFile
 pipeline=module('pipeline',ROOT/'tools/actualizar_indices_cds.py')
 assert pipeline.cds_request('spei12','2026-09','consolidated_dataset')['area']==[41.25,-2.25,37.25,1.25]
 assert pipeline.cds_request('spi3','2026-09','consolidated_dataset')['accumulation_period']==['3']
 base=tmp_path/'descargas'
 base.mkdir()
 latitude=np.arange(41.125,37.125,-.25)
 longitude=np.arange(-2.125,1.375,.25)
 for i,index in enumerate(pipeline.PRODUCTS):
  period=pipeline.PRODUCTS[index][1]
  prefix='spi' if index=='spi3' else 'spei'
  name=f'{prefix}0{period}_gamma_era5_moda_202609.nc'
  data=np.full((len(latitude),len(longitude)), .25+i*.15, dtype=np.float32)
  path=tmp_path/name
  xr.Dataset({f'{prefix}0{period}':(('latitude','longitude'),data)},
   coords={'latitude':latitude,'longitude':longitude}).to_netcdf(path,engine='scipy')
  with ZipFile(base/f'{index}_202609.zip','w') as archive:archive.write(path,arcname=path.name)
 dest=tmp_path/'indice_output'
 registry=tmp_path/'registro.json'
 assert pipeline.run_pipeline('2026-09',base,dest,registry)==0
 for index in pipeline.PRODUCTS:
  meta=json.loads((dest/index/'manifest.json').read_text('utf-8'))
  assert meta['data_date']=='2026-09' and meta['status']=='published'
  assert (dest/index/'values.png').is_file()
 assert json.loads(registry.read_text('utf-8'))['mes_referencia']=='2026-09'


def test_programacion_mensual_y_omitir_mes_existente(tmp_path):
 from datetime import date
 auto=module('auto',ROOT/'tools/actualizacion_mensual.py')
 assert auto.expected_month(date(2026,12,22))=='2026-11'
 assert auto.expected_month(date(2027,1,22))=='2026-12'
 assert auto.expected_month(date(2027,3,22))=='2027-02'
 assert not auto.is_already_published('2026-10', tmp_path)
 root=tmp_path
 data=root/'assets/indices';data.mkdir(parents=True)
 (data/'cds-actualizacion.json').write_text(json.dumps({'mes_referencia':'2026-10','dataset_type':'intermediate_dataset'}))
 for id in auto.PRODUCTS:
  (data/id).mkdir()
  (data/id/'manifest.json').write_text(json.dumps({'data_date':'2026-10','status':'published','dataset_type':'intermediate_dataset'}))
  for name in ['map.png','values.png']:(data/id/name).write_bytes(b'png')
 assert auto.is_already_published('2026-10', root)
 (data/'spei6'/'values.png').unlink()
 assert not auto.is_already_published('2026-10', root)


def test_workflow_una_vez_mes_sin_publicar_si_no_cambia():
 import yaml
 workflow=ROOT/'.github/workflows/actualizar-sequia-mensual.yml'
 obj=yaml.safe_load(workflow.read_text('utf-8'))
 # PyYAML YAML 1.1 interpreta 'on' como True, por eso admitir ambos.
 trigger=obj.get('on',obj.get(True))
 assert trigger['schedule'][0]['cron']=='23 8 22 * *'
 steps=obj['jobs']['actualizar-y-publicar']['steps']
 assert any('git diff --cached --quiet' in step.get('run','') for step in steps)
 assert any(step.get('uses','').startswith('actions/deploy-pages@') for step in steps)
 assert obj['permissions']['pages']=='write'
