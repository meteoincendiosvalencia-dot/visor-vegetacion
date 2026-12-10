"""Exportación de prueba NDMI forestal de Valencia desde Earth Engine.

Requiere credenciales ADC temporales de GitHub OIDC; no utiliza secretos JSON.
Genera un PNG y un JSON con metadatos. No modifica assets.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import ee
import google.auth
import requests

PROJECT = "incendios-245615"
VALENCIA = f"projects/{PROJECT}/assets/provincia_valencia"
FORESTAL = f"projects/{PROJECT}/assets/terreno_forestal"
OUTPUT = Path("output")
OUTPUT.mkdir(exist_ok=True)
BOUNDS_COORDS = [-1.679271175927163, 38.534098589468, 0.1249959139165868, 40.363559526968]
SCL_EXCLUDE = [3, 8, 9, 10, 11]
STYLE = (
    '<RasterSymbolizer><ColorMap type="ramp" extended="true">'
    '<ColorMapEntry color="#800000" quantity="-0.800" label="Muy seco"/>'
    '<ColorMapEntry color="#ff0000" quantity="-0.240" label="Seco"/>'
    '<ColorMapEntry color="#ffff00" quantity="-0.032" label="Transición seca"/>'
    '<ColorMapEntry color="#00ffff" quantity="0.032" label="Humedad baja-media"/>'
    '<ColorMapEntry color="#0000ff" quantity="0.240" label="Húmedo"/>'
    '<ColorMapEntry color="#000080" quantity="0.800" label="Muy húmedo"/>'
    "</ColorMap></RasterSymbolizer>"
)


def mask_clouds(image):
    scl = image.select("SCL")
    mask = scl.remap(SCL_EXCLUDE, [0] * len(SCL_EXCLUDE), 1).eq(1)
    return image.updateMask(mask).copyProperties(image, ["system:time_start"])


def add_ndmi(image):
    return image.normalizedDifference(["B8A", "B11"]).rename("NDMI").copyProperties(
        image, ["system:time_start"]
    )


def main():
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    ee.Initialize(credentials=credentials, project=PROJECT)
    bounds = ee.Geometry.Rectangle(BOUNDS_COORDS, geodesic=False)
    province = ee.FeatureCollection(VALENCIA)
    forest = ee.FeatureCollection(FORESTAL).filterBounds(province.geometry())
    mask = ee.Image(0).byte().paint(forest, 1).clip(province.geometry())

    end = ee.Date(datetime.now(timezone.utc).isoformat())
    start = end.advance(-45, "day")
    collection = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(province.geometry())
        .filterDate(start, end)
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 30))
        .map(mask_clouds)
        .map(add_ndmi)
        .sort("system:time_start", True)
    )
    count = collection.size().getInfo()
    print(f"Imágenes Sentinel-2 seleccionadas: {count}")
    if not count:
        raise RuntimeError("Sin imágenes válidas en los últimos 45 días.")

    result = collection.mosaic().clip(province.geometry()).updateMask(mask)
    visual = result.sldStyle(STYLE).updateMask(result.mask())
    url = visual.getThumbURL({
        "region": bounds,
        "dimensions": "1009x1024",
        "format": "png",
    })
    response = requests.get(url, timeout=180)
    response.raise_for_status()
    if not response.content.startswith(bytes.fromhex("89504e470d0a1a0a")):
        raise RuntimeError("La descarga no parece un PNG válido")
    (OUTPUT / "ndmi-valencia.png").write_bytes(response.content)
    image_dates = collection.aggregate_array("system:time_start")
    date_values = image_dates.getInfo()
    times = sorted(date_values)
    metadata = {
        "index": "NDMI",
        "method": "(B8A-B11)/(B8A+B11)",
        "source": "COPERNICUS/S2_SR_HARMONIZED",
        "days_search": 45,
        "scene_cloud_percent_lt": 30,
        "scene_count": count,
        "oldest_scene_utc": datetime.fromtimestamp(times[0]/1000, tz=timezone.utc).isoformat(),
        "newest_scene_utc": datetime.fromtimestamp(times[-1]/1000, tz=timezone.utc).isoformat(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "bounds_wgs84": [-1.679271175927163, 38.534098589468, 0.1249959139165868, 40.363559526968],
        "image_dimensions": [1009, 1024],
        "forest_asset": FORESTAL,
        "province_asset": VALENCIA,
        "status": "testing_not_published",
    }
    (OUTPUT / "ndmi-metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("PNG NDMI y metadatos creados para revisión; todavía no publicados.")


if __name__ == "__main__":
    main()
