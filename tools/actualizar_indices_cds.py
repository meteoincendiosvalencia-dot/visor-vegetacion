#!/usr/bin/env python3
"""Descarga (opcional) y PUBLICA LOCALMENTE cuatro índices ERA5-Drought.

La transferencia CDS requiere cuenta y aceptación de licencia previa por la persona.
Nada se sube a GitHub ni se ejecutan GitHub Actions. No se fabrican datos.

Uso:
  python tools/actualizar_indices_cds.py --mes 2026-09 --descargar
  python tools/actualizar_indices_cds.py --mes 2026-09 --archivos /ruta/con/descargas

La publicación es transaccional: no se reemplaza un índice si falta otro.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = {
    'spi3': ('standardised_precipitation_index', '3'),
    'spei3': ('standardised_precipitation_evapotranspiration_index', '3'),
    'spei6': ('standardised_precipitation_evapotranspiration_index', '6'),
    'spei12': ('standardised_precipitation_evapotranspiration_index', '12'),
}
DATASET = 'derived-drought-historical-monthly'
AREA = [41.25, -2.25, 37.25, 1.25]  # N-W-S-E; margen sobre Comunitat Valenciana


def cds_request(index: str, month: str, dataset_type: str):
    var, period = PRODUCTS[index]
    year, m = month.split('-')
    return {
        'variable': [var],
        'accumulation_period': [period],
        'version': '1_0',
        'product_type': ['reanalysis'],
        'dataset_type': dataset_type,
        'year': [year], 'month': [m],
        'area': AREA,
    }


def download_products(directory: Path, month: str, dataset_type: str):
    try:
        import cdsapi
    except ImportError as exc:
        raise RuntimeError('Falta cdsapi. Ejecuta: pip install cdsapi') from exc
    # La clave SOLO la gestiona cdsapi desde ~/.cdsapirc o variables locales.
    client = cdsapi.Client()
    for id in PRODUCTS:
        target = directory / f'{id}_{month.replace("-", "")}.zip'
        if target.exists() and target.stat().st_size > 1000:
            print('Conservando descarga previa:', target)
            continue
        print(f'Descargando {id} de {month} desde CDS (solo una solicitud por índice)...', flush=True)
        client.retrieve(DATASET, cds_request(id, month, dataset_type), str(target))
        if not target.exists() or target.stat().st_size < 100:
            raise RuntimeError(f'La descarga de {id} no contiene datos: {target}')
        with target.open('rb') as f: magic=f.read(8)
        if magic.startswith(b'CDF\x01') or magic.startswith(b'CDF\x02') or magic.startswith(b'\x89HDF\r\n\x1a\n'):
            target.rename(directory/f'{id}_{month.replace("-", "")}.nc')
        elif not magic.startswith(b'PK\x03\x04'):
            raise RuntimeError(f'CDS devolvió un formato desconocido para {id}; comprueba los datos descargados.')
    return directory


def unpack_zip(archive: Path, target: Path):
    with zipfile.ZipFile(archive) as zipf:
        entries = [item for item in zipf.infolist() if not item.is_dir()]
        if not entries or len(entries) > 60:
            raise ValueError(f'ZIP de CDS sin contenido o con demasiadas entradas: {archive.name}')
        for item in entries:
            # Nunca seguir rutas ni enlaces provenientes del ZIP remoto.
            if item.filename.startswith(('/', '\\')) or '..' in Path(item.filename).parts:
                raise ValueError('Ruta insegura dentro del ZIP de CDS')
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('No se admiten enlaces simbólicos en ZIP')
            if not Path(item.filename).suffix.lower() in ('.nc', '.tif', '.tiff'):
                continue
            if item.file_size > 650_000_000:
                raise ValueError('Un archivo descomprimido excede 650 MB')
            dst = target / Path(item.filename).name
            if dst.exists(): raise ValueError(f'Entrada duplicada en ZIP: {dst.name}')
            with zipf.open(item) as s, dst.open('wb') as d:
                shutil.copyfileobj(s,d,1024*1024)


def candidate_score(index, path):
    stem = path.stem.lower()
    type_name, months = PRODUCTS[index]
    is_spei = index.startswith('spei')
    if is_spei and 'spi' in stem and 'spei' not in stem:
        return -100
    if not is_spei and 'spei' in stem:
        return -100
    rx = rf'(?<![a-z])(?:spei|spe|sp|spi)0?{months}(?!\d)'
    score = 0
    if re.search(rx, stem): score += 12
    if ('spei' if is_spei else 'spi') in stem: score += 5
    if 'moda' in stem: score += 3
    if 'ensemble' in stem or 'edmo' in stem: score -= 4
    if 'pzero' in stem or 'significance' in stem: score -= 20
    return score


def select_file(index: str, directory: Path) -> Path:
    candidates = [p for p in directory.rglob('*') if p.is_file() and p.suffix.lower() in ('.nc','.tif','.tiff')]
    if not candidates: raise FileNotFoundError(f'No hay NetCDF/GeoTIFF para {index} en {directory}')
    if len(candidates) == 1: return candidates[0]
    ranked = sorted(((candidate_score(index,p), p) for p in candidates), key=lambda x:x[0], reverse=True)
    if ranked[0][0] <= 0 or (len(ranked) > 1 and ranked[1][0]==ranked[0][0]):
        raise ValueError(f'No se puede identificar de forma inequívoca {index}: {[p.name for _,p in ranked[:7]]}')
    return ranked[0][1]



def verify_source_identity(index: str, filepath: Path):
    """No etiquetar una variable como SPI/SPEI de otra escala por error."""
    name=filepath.stem.lower()
    typ, months=PRODUCTS[index]
    prefix='spi' if index=='spi3' else 'spei'
    aliases=[rf'(?<![a-z]){prefix}0?{months}(?!\d)',rf'(?<![a-z]){prefix}[_-]?{months}(?!\d)']
    if any(re.search(pat,name) for pat in aliases):return
    # CDS puede usar nombres de archivo sin índice. La variable NetCDF debe entonces identificarlo.
    if filepath.suffix.lower()=='.nc':
        import xarray as xr
        with xr.open_dataset(filepath,decode_times=False) as ds:
            vars_=[k.lower() for k in ds.data_vars]
        if any(any(re.search(pat,v) for pat in aliases) for v in vars_):return
    raise ValueError(f'No está probado que {filepath.name} corresponda a {index}; se detiene para evitar mostrar un índice equivocado.')

def run_pipeline(month: str, downloaded: Path, output: Path, record: Path, dataset_type: str = 'consolidated_dataset'):
    spec = importlib.util.spec_from_file_location('convertir_copernicus', ROOT/'tools/convertir_copernicus.py')
    converter = importlib.util.module_from_spec(spec);spec.loader.exec_module(converter)
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cds_cv_') as td:
        stage=Path(td)
        prepared={}
        for index in PRODUCTS:
            # Preferir cuatro subdirectorios o cuatro ZIP por índice, impedir cruces.
            folder = downloaded/index
            archive = downloaded/f'{index}_{month.replace("-","")}.zip'
            if archive.is_file():
                folder=stage/'unpack'/index
                folder.mkdir(parents=True)
                unpack_zip(archive,folder)
            elif not folder.is_dir():
                # Solo aceptar un NC de nombre explícito en carpeta común.
                matches = [p for p in downloaded.glob(f'{index}_*.nc') if p.is_file()]
                if len(matches) != 1:
                    raise FileNotFoundError(f'Falta {archive.name} o la carpeta {downloaded/index}')
                folder=stage/'single'/index;folder.mkdir(parents=True)
                shutil.copyfile(matches[0],folder/matches[0].name)
            filepath=select_file(index,folder)
            verify_source_identity(index,filepath)
            dest=stage/'product'/index
            print(f'Procesando {index}: {filepath.name}',flush=True)
            converter.main(['--entrada',str(filepath),'--indice',index,'--mes',month,'--salida',str(dest)])
            meta_path=dest/'manifest.json'
            meta=json.loads(meta_path.read_text('utf-8'))
            meta['dataset_type']=dataset_type
            meta['data_status']='provisional' if dataset_type=='intermediate_dataset' else 'consolidado'
            if dataset_type=='intermediate_dataset':
                meta['source']+=' · ERA5T provisional'
                meta['notes']+=' Producto provisional ERA5T, puede revisarse después.'
            meta_path.write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf-8')
            if meta['status']!='published' or meta['data_date']!=month or meta['clip_scope']!='Comunitat Valenciana':
                raise RuntimeError(f'Manifiesto incorrecto para {index}')
            if meta['valid_pixel_count'] < 10:raise RuntimeError(f'{index} contiene menos de 10 celdas válidas')
            from PIL import Image
            for image_file in ['map.png','values.png']:
                with Image.open(dest/image_file) as img: img.verify()
            prepared[index]=(dest,filepath.name)
        # Relevar SOLO al tener los cuatro productos correctos.
        backups=stage/'backups';backups.mkdir()
        moved=[]
        try:
            for index in PRODUCTS:
                target=output/index
                prior=backups/index
                if target.exists(): target.rename(prior)
                try:
                    shutil.copytree(prepared[index][0],target)
                except Exception:
                    if target.exists():shutil.rmtree(target)
                    if prior.exists(): prior.rename(target)
                    raise
                moved.append(index)
        except Exception:
            for index in reversed(moved):
                target=output/index;old=backups/index
                if target.exists():shutil.rmtree(target)
                if old.exists():old.rename(target)
            raise
        log={
            'version':1,'mes_referencia':month,'fuente':DATASET,'dataset_type':dataset_type,
            'fecha_procesado_local':datetime.now().astimezone().isoformat(),
            'ambito':'Comunitat Valenciana','resolucion':'0,25°',
            'productos':{k:{'archivo_fuente':p,'celdas_validas':json.loads((output/k/'manifest.json').read_text('utf-8'))['valid_pixel_count']} for k,(d,p) in prepared.items()},
        }
        record.parent.mkdir(parents=True,exist_ok=True)
        record.write_text(json.dumps(log,indent=2,ensure_ascii=False),encoding='utf-8')
        print('PUBLICACIÓN LOCAL VALIDADA:', ', '.join(PRODUCTS),'mes',month)
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mes',required=True,help='AAAA-MM; debe existir en CDS')
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--descargar',action='store_true',help='Solicitar cuatro productos usando credenciales locales CDS')
    source.add_argument('--archivos',type=Path,help='Carpeta con cuatro ZIP CDS o subdirectorios spi3, spei3, spei6, spei12')
    p.add_argument('--tipo',choices=('consolidated_dataset','intermediate_dataset'),default='consolidated_dataset',help='Elegir únicamente si el mes está disponible en CDS')
    p.add_argument('--destino',type=Path,default=ROOT/'assets/indices')
    p.add_argument('--registro',type=Path,default=ROOT/'assets/indices/cds-actualizacion.json')
    args=p.parse_args(argv)
    if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',args.mes):p.error('Formato --mes incorrecto: AAAA-MM')
    if args.descargar:
        with tempfile.TemporaryDirectory(prefix='cds_down_') as td:
            path=download_products(Path(td),args.mes,args.tipo)
            return run_pipeline(args.mes,path,args.destino,args.registro,args.tipo)
    if not args.archivos.is_dir():p.error('La carpeta --archivos no existe')
    return run_pipeline(args.mes,args.archivos,args.destino,args.registro,args.tipo)

if __name__=='__main__':
    try: raise SystemExit(main())
    except Exception as e:
        print('ERROR: NO se publicaron cuatro nuevos índices:',e,file=sys.stderr)
        raise SystemExit(1)
