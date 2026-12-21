"""Genera NDMI y NDVI forestales como artefactos de prueba locales.

No activa automatizaciones ni escribe en la rama main de GitHub. Este script
requiere una sesión ADC con acceso a Earth Engine; pensado para el runner OIDC
una vez autorizada una única ejecución controlada. Sin claves JSON permanentes.

Resultados: output/indices/{ndmi,ndvi}/{map.png,values.png,manifest.json}
No se publican automáticamente.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import ee
import google.auth
import requests

PROJECT = "incendios-245615"
CV_PATH = Path("assets/comunitat_valenciana.geojson")
FOREST = f"projects/{PROJECT}/assets/terreno_forestal"
OUT = Path("output/indices")
COORDS = [-1.56, 37.82, 0.72, 40.81]
DIMENSIONS = "1600x2200"
CLOUD_EXCLUDE = [3, 8, 9, 10, 11]

NDMI_LEGEND = [
    {"label": "Muy seco", "color": "#800000", "quantity": -0.800},
    {"label": "Seco", "color": "#ff0000", "quantity": -0.240},
    {"label": "Transición seca", "color": "#ffff00", "quantity": -0.032},
    {"label": "Humedad baja-media", "color": "#00ffff", "quantity": 0.032},
    {"label": "Húmedo", "color": "#0000ff", "quantity": 0.240},
    {"label": "Muy húmedo", "color": "#000080", "quantity": 0.800},
]
# NDVI: escala provisional de siete clases, NO recuperada de la antigua web.
NDVI_LEGEND = [
    {"label": "Valores negativos / sin vigor", "color": "#6d4c41"},
    {"label": "Vigor muy bajo (0–0,15)", "color": "#e5cdb8"},
    {"label": "Vigor bajo (0,15–0,30)", "color": "#f6ed91"},
    {"label": "Vigor medio-bajo (0,30–0,45)", "color": "#bde08d"},
    {"label": "Vigor medio (0,45–0,60)", "color": "#7fc86b"},
    {"label": "Vigor alto (0,60–0,80)", "color": "#3d9b51"},
    {"label": "Vigor muy alto (≥ 0,80)", "color": "#0a5b33"},
]


def mask_clouds(img):
    scl = img.select("SCL")
    clear = scl.remap(CLOUD_EXCLUDE, [0] * len(CLOUD_EXCLUDE), 1).eq(1)
    return img.updateMask(clear).copyProperties(img, ["system:time_start"])


def add_indices(img):
    return ee.Image.cat([
        img.normalizedDifference(["B8A", "B11"]).rename("NDMI"),
        img.normalizedDifference(["B8", "B4"]).rename("NDVI"),
    ]).copyProperties(img, ["system:time_start"])


def ndmi_style(img):
    entries = "".join(
        f'<ColorMapEntry color="{item["color"]}" quantity="{item["quantity"]}" label="{item["label"]}"/>'
        for item in NDMI_LEGEND
    )
    sld = '<RasterSymbolizer><ColorMap type="ramp" extended="true">' + entries + '</ColorMap></RasterSymbolizer>'
    return img.sldStyle(sld).updateMask(img.mask())


def ndvi_style(img):
    values = ee.Image(1)
    for threshold, cls in [(0, 2), (0.15, 3), (0.3, 4), (0.45, 5), (0.6, 6), (0.8, 7)]:
        values = values.where(img.gte(threshold), cls)
    return values.updateMask(img.mask()).visualize(
        min=1, max=7, palette=[x["color"] for x in NDVI_LEGEND]
    )


def numeric_style(img):
    """Empaqueta índices [-1,1] en R,G con precisión 0,0001 (16 bits)."""
    v = img.clamp(-1, 1).add(1).multiply(10000).round().toUint16()
    r = v.divide(256).floor().toUint8().rename("R")
    g = v.mod(256).toUint8().rename("G")
    b = ee.Image(0).toUint8().updateMask(img.mask()).rename("B")
    return ee.Image.cat([r, g, b]).visualize(bands=["R", "G", "B"], min=0, max=255)


def get_png(img, region, crs):
    # La capa cartográfica sigue la proyección de Leaflet (Web Mercator);
    # la rejilla numérica se guarda en lat/lon para consultas por punto.
    url = img.getThumbURL({"region": region, "dimensions": DIMENSIONS, "format": "png", "crs": crs})
    result = requests.get(url, timeout=180)
    result.raise_for_status()
    if not result.content.startswith(bytes.fromhex("89504e470d0a1a0a")):
        raise ValueError("La respuesta de Earth Engine no contiene un PNG válido")
    return result.content


def main():
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    ee.Initialize(credentials=creds, project=PROJECT)
    region = ee.Geometry.Rectangle(COORDS, geodesic=False)
    cv = json.loads(CV_PATH.read_text(encoding="utf-8"))
    province = ee.FeatureCollection([ee.Feature(ee.Geometry(f["geometry"])) for f in cv["features"]])
    forest = ee.FeatureCollection(FOREST).filterBounds(province.geometry())
    forestmask = ee.Image(0).byte().paint(forest, 1).clip(province.geometry())
    end = ee.Date(datetime.now(timezone.utc).isoformat())
    start = end.advance(-45, "day")
    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
          .filterBounds(province.geometry())
          .filterDate(start, end)
          .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 30))
          .map(mask_clouds).map(add_indices).sort("system:time_start", True))
    count = s2.size().getInfo()
    if count < 1:
        raise RuntimeError("Sin escenas Sentinel-2: no se alteran productos anteriores")
    mosaic = s2.mosaic().clip(province.geometry()).updateMask(forestmask)
    oldest = ee.Date(s2.aggregate_min("system:time_start")).format("YYYY-MM-dd'T'HH:mm:ss'Z'").getInfo()
    newest = ee.Date(s2.aggregate_max("system:time_start")).format("YYYY-MM-dd'T'HH:mm:ss'Z'").getInfo()
    now = datetime.now(timezone.utc).isoformat()
    # Primero se completa cada producto en una carpeta temporal; no se publica al ejecutarse.
    for key, name, legend, style in [
        ("ndmi", "NDMI · Humedad de la vegetación", NDMI_LEGEND, ndmi_style),
        ("ndvi", "NDVI · Vigor de la vegetación", NDVI_LEGEND, ndvi_style),
    ]:
        index = mosaic.select(key.upper())
        png_map = get_png(style(index), region, "EPSG:3857")
        png_values = get_png(numeric_style(index), region, "EPSG:4326")
        folder = OUT / key
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "map.png").write_bytes(png_map)
        (folder / "values.png").write_bytes(png_values)
        m = {
            "version": 1,
            "id": key,
            "label": name,
            "source": "Sentinel-2 SR Harmonized · Google Earth Engine",
            "data_date": newest[:10],
            "oldest_scene_utc": oldest,
            "newest_scene_utc": newest,
            "generated_utc": now,
            "scene_count": count,
            "image": "map.png",
            "values_image": "values.png",
            "bounds_wgs84": COORDS,
            "dimensions": [1600, 2200],
            "clip_scope": "Comunitat Valenciana",
            "clip_geometry": str(CV_PATH),
            "image_crs": "EPSG:3857",
            "values_crs": "EPSG:4326",
            "encoding": {"type": "rg16", "offset": -1, "scale": 10000},
            "decimals": 4,
            "unit": "",
            "legend": legend,
            "status": "testing_not_published",
            "notes": "Escenas recientes superpuestas; los píxeles pueden proceder de fechas distintas.",
            "style_status": "historic" if key == "ndmi" else "provisional",
        }
        (folder / "manifest.json").write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{key.upper()}: dos PNG y manifiesto de prueba generados ({count} escenas); no publicados")


if __name__ == "__main__":
    main()
