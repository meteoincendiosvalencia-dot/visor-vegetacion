#!/usr/bin/env python3
"""Captura manual de temperatura y humedad AVAMET a partir de MeteoXarxaOnline.

No se ejecuta automáticamente, no se conecta a GitHub y no solicita datos
por estación. Una ejecución --descargar realiza como máximo UNA solicitud HTTP
a la página general y filtra contra los códigos del GeoJSON provincial.

La estructura HTML de AVAMET puede cambiar; el análisis del HTML real debe
validarse antes de dar esta herramienta por operativa con datos actuales.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SOURCE = 'https://www.avamet.org/mxo-meteoxarxaonline.html'
ROOT = Path(__file__).resolve().parents[1]
STATIONS = ROOT / 'assets' / 'avamet' / 'estaciones-valencia.geojson'
OUTPUT = ROOT / 'assets' / 'avamet' / 'observaciones.json'


def number(text):
    s = str(text).replace('\xa0', ' ').strip().replace('−', '-').replace(',', '.')
    s = re.sub(r'\s*(?:°C|%|°)\s*$', '', s, flags=re.I)
    if not re.fullmatch(r'[+-]?\d+(?:\.\d+)?', s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def station_code(href):
    parsed = urlparse(href)
    if 'avamet.org' not in parsed.netloc and parsed.netloc:
        return None
    if not re.search(r'mxo(?:_i)?\.php', parsed.path, flags=re.I):
        return None
    value = parse_qs(parsed.query).get('id')
    return value[0] if value else None


def parse_html(html, allowed_codes):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, 'html.parser')
    result = {}
    for tr in soup.find_all('tr'):
        cells = tr.find_all(['td', 'th'], recursive=False)
        if len(cells) < 8:
            continue
        for index, cell in enumerate(cells):
            code = next((station_code(a.get('href', '')) for a in cell.find_all('a', href=True)
                         if station_code(a.get('href', '')) in allowed_codes), None)
            if not code:
                continue
            # Columnas del listado MXO (orden documentado): altitud; antigüedad;
            # temperatura actual, min, max; punto de rocío; sensación térmica;
            # humedad relativa; precipitación... Solo se retienen T y HR.
            tail = [c.get_text(' ', strip=True) for c in cells[index + 1:]]
            if len(tail) < 7:
                continue
            # Altitud antes de los datos. El aviso +N de antigüedad puede
            # figurar dentro de la celda del nombre, de altitud o como TD propio.
            station_text=cell.get_text(' ',strip=True)
            meta_text=station_text+' '+tail[0]
            age_match=re.search(r'(?<![\d.])\+\s*(\d{1,4})(?![\d.])',meta_text)
            age_minutes=int(age_match.group(1)) if age_match else None
            data = tail[1:]
            if data and re.fullmatch(r'\+\s*\d+(?:\s*min)?', data[0], re.I):
                age_minutes=int(re.search(r'\d+',data[0]).group(0))
                data = data[1:]
            if len(data) < 6:
                continue
            temp = number(data[0])
            humidity = number(data[5])
            if temp is None and humidity is None:
                continue
            if temp is not None and not -40 <= temp <= 55:
                temp = None
            if humidity is not None and not 0 <= humidity <= 100:
                humidity = None
            if temp is None and humidity is None:
                continue
            # Se permiten valores parciales, pero no se inventan los ausentes.
            record={'temperatura_c':temp, 'humedad_pct':humidity}
            if age_minutes is not None:
                record['age_minutes']=age_minutes
            # No reemplazar una observación reciente por un duplicado más antiguo.
            if code not in result or (age_minutes is not None and age_minutes < result[code].get('age_minutes',999999)):
                result[code]=record
            break
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--html', type=Path, help='Archivo HTML de AVAMET descargado previamente')
    source.add_argument('--descargar', action='store_true', help='Hacer UNA solicitud manual a AVAMET')
    parser.add_argument('--salida', type=Path, default=OUTPUT, help='Ruta JSON de salida')
    parser.add_argument('--min-estaciones', type=int, default=10,
                        help='Número mínimo de estaciones reconocidas antes de guardar (default 10)')
    args = parser.parse_args(argv)

    index = json.loads(STATIONS.read_text(encoding='utf-8'))
    codes = {f['properties']['codigo'] for f in index['features']}
    if args.html:
        html = args.html.read_text(encoding='utf-8', errors='replace')
    else:
        try:
            import requests
            response = requests.get(SOURCE, timeout=30,
                headers={'User-Agent':'Mozilla/5.0 (compatible; Consulta puntual de datos meteorologicos)'})
            response.raise_for_status()
            if len(response.content) > 8_000_000:
                raise RuntimeError('La respuesta supera el tamaño máximo esperado.')
            response.encoding = response.apparent_encoding or response.encoding
            html = response.text
        except Exception as exc:
            print('No se pudo consultar AVAMET: ' + str(exc), file=sys.stderr)
            return 1

    found = parse_html(html, codes)
    # Protección ante cambios HTML: la tabla puede seguir siendo visible pero
    # desplazar las columnas de temperatura/humedad sin avisar.
    if len(found) < args.min_estaciones:
        print(f'No se guarda: solo {len(found)} estaciones interpretadas. '
              'Revisar el HTML de AVAMET y los códigos del catálogo provincial.', file=sys.stderr)
        return 2
    captured_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    obj = {
        'version': 1, 'status': 'published', 'source': 'AVAMET · MeteoXarxaOnline',
        'source_url': SOURCE, 'captured_at': captured_at,
        'observation_at': None,  # no confundir captura con observación individual
        'stations': found,
    }
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    temp_path = args.salida.with_name(args.salida.name + '.tmp')
    temp_path.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temp_path.replace(args.salida)
    print(f'Captura manual procesada: {len(found)} estaciones de {len(codes)} en Valencia. '
          f'Guardado en {args.salida}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
