#!/usr/bin/env python3
"""Publica solamente un par NDMI/NDVI real, íntegro y coherente.

Lee output/indices generado por Earth Engine. Se ejecuta después del cálculo
y antes del commit. Nunca crea observaciones meteorológicas de prueba.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from shutil import copy2

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = ("ndmi", "ndvi")
IMAGE_SIZE = (1600, 2200)


def check_product(key: str, root: Path = ROOT) -> dict:
    src = root / "output" / "indices" / key
    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("id") != key or manifest.get("status") != "testing_not_published":
        raise ValueError(f"{key}: manifiesto de prueba incompatible")
    if manifest.get("source") != "Sentinel-2 SR Harmonized · Google Earth Engine":
        raise ValueError(f"{key}: fuente inesperada")
    if manifest.get("scene_count", 0) < 1:
        raise ValueError(f"{key}: sin imágenes Sentinel-2")
    if manifest.get("image_crs") != "EPSG:3857" or manifest.get("values_crs") != "EPSG:4326":
        raise ValueError(f"{key}: proyecciones cartográfica y numérica incorrectas")
    if len(manifest.get("legend", [])) < 5:
        raise ValueError(f"{key}: leyenda incompleta")
    if len(manifest.get("bounds_wgs84", [])) != 4:
        raise ValueError(f"{key}: falta extensión geográfica")
    if manifest.get("clip_scope") != "Comunitat Valenciana" or manifest.get("clip_geometry") != "assets/comunitat_valenciana.geojson":
        raise ValueError(f"{key}: ámbito autonómico no confirmado")
    if not manifest.get("forest_mask_source", "").startswith("ICV · Modelos de combustible Scott-Burgan 2021"):
        raise ValueError(f"{key}: falta la máscara autonómica ICV")
    expected = manifest.get("forest_mask_counts", {})
    if any(not isinstance(expected.get(k), int) or expected[k] < 1000 for k in ("total", "norte", "sur")):
        raise ValueError(f"{key}: cobertura de la máscara ICV insuficiente")
    when = datetime.fromisoformat(manifest["newest_scene_utc"].replace("Z", "+00:00"))
    if not (datetime(2017, 1, 1, tzinfo=timezone.utc) <= when <= datetime.now(timezone.utc) + timedelta(days=1)):
        raise ValueError(f"{key}: fecha Sentinel-2 inválida")
    for filename in ("map.png", "values.png"):
        with Image.open(src / filename) as im:
            if im.format != "PNG" or im.size != IMAGE_SIZE:
                raise ValueError(f"{key}: {filename} no es un PNG de tamaño válido")
            # Una capa forestal debe conservar transparencia en zonas sin dato.
            alpha = im.convert("RGBA").getchannel("A").getextrema()
            if alpha[0] != 0 or alpha[1] == 0:
                raise ValueError(f"{key}: {filename} sin máscara forestal/valores válidos")
            if filename == "values.png":
                west, south, east, north = manifest["bounds_wgs84"]
                channel = im.convert("RGBA").getchannel("A")
                # Mismos centros de píxel que en la máscara ICV.
                bounds = [north - (i + .5) * (north-south) / im.height for i in range(im.height)]
                regions = [("Castellón", "norte", [i for i, lat in enumerate(bounds) if lat > 40.45]),
                           ("Alicante", "sur", [i for i, lat in enumerate(bounds) if lat < 38.45])]
                total = sum(channel.histogram()[1:])
                if total != manifest.get("valid_pixel_counts", {}).get("total") or total > expected["total"]:
                    raise ValueError(f"{key}: recuento de píxeles incoherente")
                for name, region, rows in regions:
                    if not rows:
                        raise ValueError(f"{key}: extensión sin {name}")
                    counts = channel.crop((0, rows[0], im.width, rows[-1]+1)).histogram()
                    valid_count = sum(counts[1:])
                    if valid_count != manifest.get("valid_pixel_counts", {}).get(region) or valid_count > expected[region]:
                        raise ValueError(f"{key}: recuento incoherente en {name}")
                    fraction = valid_count / expected[region]
                    print(f"{key.upper()} · {name}: {valid_count}/{expected[region]} celdas válidas ({fraction:.1%})")
                    if valid_count < 100 or fraction < .10:
                        raise ValueError(f"{key}: cobertura Sentinel-2 insuficiente en {name}; se conserva la publicación anterior")
    return manifest


def run(root: Path = ROOT) -> int:
    manifests = {key: check_product(key, root) for key in PRODUCTS}
    a, b = [manifests[key] for key in PRODUCTS]
    if (a["newest_scene_utc"], a["oldest_scene_utc"], a["scene_count"]) != (
        b["newest_scene_utc"], b["oldest_scene_utc"], b["scene_count"]
    ):
        raise ValueError("NDMI/NDVI no corresponden al mismo mosaico Sentinel-2")
    for key in PRODUCTS:
        src = root / "output" / "indices" / key
        dest = root / "assets" / "indices" / key
        dest.mkdir(parents=True, exist_ok=True)
        for filename in ("map.png", "values.png"):
            copy2(src / filename, dest / filename)
        manifest = {**manifests[key], "status": "published"}
        (dest / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{key.upper()}: producto Sentinel-2 validado y preparado para publicar ({manifest['data_date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
