#!/usr/bin/env python3
"""Crea las 4 solicitudes ERA5-Drought para CDS. NO realiza ninguna petición.

Requiere que el usuario acepte las condiciones de uso del CDS antes de descargar.
La disponibilidad de cada mes y la sintaxis de CDS deben verificarse en el portal.
"""
import argparse
import json
import re
from pathlib import Path

VARIABLES={
 'spi3':('standardised_precipitation_index','3'),
 'spei3':('standardised_precipitation_evapotranspiration_index','3'),
 'spei6':('standardised_precipitation_evapotranspiration_index','6'),
 'spei12':('standardised_precipitation_evapotranspiration_index','12')}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--mes',required=True,help='YYYY-MM')
 p.add_argument('--salida',type=Path,default=Path('solicitudes-copernicus'))
 args=p.parse_args()
 if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',args.mes):p.error('Mes inválido')
 year,month=args.mes.split('-')
 args.salida.mkdir(parents=True,exist_ok=True)
 for id,(var,period) in VARIABLES.items():
  request={'variable':[var],'accumulation_period':[period],
    'version':'1_0','product_type':['reanalysis'],
    'dataset_type':'consolidated_dataset','year':[year],'month':[month]}
  path=args.salida/(id+'.json')
  path.write_text(json.dumps({'dataset':'derived-drought-historical-monthly','request':request},indent=2),encoding='utf8')
  print('Preparada (sin descargar):',path)
 print('Consultar disponibilidad del mes en CDS; si aún no existe usar un mes anterior, no sustituir por datos inventados.')
if __name__=='__main__':main()
