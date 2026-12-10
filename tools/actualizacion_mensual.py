#!/usr/bin/env python3
"""Ejecuta a lo sumo una actualización mensual ERA5-Drought (sin datos inventados).

El día 22 pide el mes natural anterior, con margen para la publicación
mensual de ERA5-Drought (sin día exacto garantizado). Descarga los 4 productos *provisionales*
con el mismo mes y solo publica cuando todos se han validado.

Uso:
    python tools/actualizacion_mensual.py --mostrar-mes
    python tools/actualizacion_mensual.py --ejecutar

No publica GitHub por sí mismo: esa acción corresponde al workflow.
"""
from __future__ import annotations
import argparse
import json
from datetime import date
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/'assets/indices/cds-actualizacion.json'
PRODUCTS=('spi3','spei3','spei6','spei12')


def expected_month(day: date, months_back: int = 1) -> str:
    if months_back < 1:
        raise ValueError('El mes objetivo debe estar cerrado')
    n=day.year * 12 + day.month - 1 - months_back
    return f'{n//12:04d}-{n%12+1:02d}'


def is_already_published(month: str, root: Path = ROOT) -> bool:
    registry=root/'assets/indices/cds-actualizacion.json'
    try:
        payload=json.loads(registry.read_text('utf-8'))
    except (OSError,ValueError):
        return False
    if payload.get('mes_referencia')!=month or payload.get('dataset_type')!='intermediate_dataset':
        return False
    for index in PRODUCTS:
        try:
            path=root/f'assets/indices/{index}/manifest.json'
            meta=json.loads(path.read_text('utf-8'))
        except (OSError,ValueError):
            return False
        if meta.get('data_date')!=month or meta.get('status')!='published' or meta.get('dataset_type')!='intermediate_dataset':
            return False
        for artifact in ('map.png','values.png'):
            if not (root/f'assets/indices/{index}/{artifact}').is_file():
                return False
    return True


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--mostrar-mes',action='store_true')
    mode.add_argument('--ejecutar',action='store_true')
    p.add_argument('--fecha',help='AAAA-MM-DD para pruebas; por defecto hoy UTC')
    p.add_argument('--mes',help='Sobrescribir objetivo manualmente (AAAA-MM)')
    args=p.parse_args(argv)
    try: day=date.fromisoformat(args.fecha) if args.fecha else date.today()
    except ValueError:p.error('Fecha inválida')
    month=args.mes or expected_month(day)
    if args.mes:
        import re
        if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',month):p.error('Mes inválido')
    if args.mostrar_mes:
        print(month)
        return 0
    if is_already_published(month):
        print(f'SIN CAMBIOS: Los cuatro índices provisionales de {month} ya están publicados.')
        return 0
    print('Solicitando cuatro indicadores Copernicus para',month,flush=True)
    command=[sys.executable,str(ROOT/'tools/actualizar_indices_cds.py'),
             '--mes',month,'--tipo','intermediate_dataset','--descargar']
    # No pasar credenciales por CLI ni imprimirlas.
    return subprocess.call(command,cwd=ROOT)


if __name__=='__main__':
    raise SystemExit(main())
