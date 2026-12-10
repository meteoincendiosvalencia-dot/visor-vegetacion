#!/usr/bin/env python3
"""Convertir el SHP CV aportado por el usuario a GeoJSON sin cambiar límites.

El archivo recibido es un SHP aislado, sin .prj; sus coordenadas
(-1,53..0,69, 37,84..40,79) son coherentes con longitud/latitud WGS84.
No se reproyecta ni simplifica el polígono. Requiere pyshp y shapely.
"""
import argparse
import hashlib
import json
from pathlib import Path


def convert(shp: Path, dest: Path):
    import shapefile
    from shapely.geometry import shape, mapping
    from shapely.ops import unary_union
    source = shapefile.Reader(shp=str(shp))
    geometries = [shape(s.__geo_interface__) for s in source.shapes()]
    if len(geometries) != 3 or not all(g.is_valid for g in geometries):
        raise ValueError('Esperábamos las tres geometrías provinciales válidas del SHP CV')
    combined = unary_union(geometries)
    xmin, ymin, xmax, ymax = combined.bounds
    if not (-2 < xmin < 0 and 0 < xmax < 1 and 37 < ymin < 39 and 40 < ymax < 42):
        raise ValueError('Las coordenadas no parecen estar en WGS84 lon/lat; hace falta el archivo .prj')
    data = {
        'type': 'FeatureCollection',
        'name': 'Límite de la Comunitat Valenciana',
        'bbox': [xmin, ymin, xmax, ymax],
        'features': [{
            'type': 'Feature',
            'properties': {
                'nombre': 'Comunitat Valenciana',
                'fuente': shp.name,
                'fuente_sha256': hashlib.sha256(shp.read_bytes()).hexdigest(),
                'nota_crs': 'EPSG:4326 inferido de coordenadas; falta .prj en el archivo aportado',
                'geometrias_provinciales': len(geometries),
            },
            'geometry': mapping(combined),
        }],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'Escrito {dest} con {len(geometries)} polígonos de origen y bbox {data["bbox"]}')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shp', required=True, type=Path)
    parser.add_argument('--salida', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'assets/comunitat_valenciana.geojson')
    args = parser.parse_args()
    convert(args.shp, args.salida)
