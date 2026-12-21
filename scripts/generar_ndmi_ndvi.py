"""Genera NDMI y NDVI forestales como artefactos de prueba locales.

No activa automatizaciones ni escribe en la rama main de GitHub. Este script
requiere una sesión ADC con acceso a Earth Engine; pensado para el runner OIDC
una vez autorizada una única ejecución controlada. Sin claves JSON permanentes.

Resultados: output/indices/{ndmi,ndvi}/{map.png,values.png,manifest.json}
No se publican automáticamente.
"""

import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import ee
import google.auth
import requests
import numpy as np
from PIL import Image

PROJECT = "incendios-245615"
CV_PATH = Path("assets/comunitat_valenciana.geojson")
FUEL_PATH = Path("assets/scott/cv25")
MASK_SOURCE = "ICV · Modelos de combustible Scott-Burgan 2021 · códigos forestales 1–14"
OUT = Path("output/indices")
COORDS = [-1.56, 37.82, 0.72, 40.81]
WIDTH, HEIGHT = 1600, 2200
BLOCK_W, BLOCK_H = 800, 550
NODATA = -32768
BANDS = ["NDMI", "NDVI"]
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
     ]).toFloat().copyProperties(img, ["system:time_start"])


def forest_mask(path=FUEL_PATH):
    """Máscara autonómica derivada de los códigos originales ICV.

    1–14: pastos, matorral, arbolado y otros combustibles vegetales.
    Se excluyen cultivos (incluidos 201–219), agua, edificación, carreteras
    y suelo desnudo. Es una aproximación cartográfica, no un deslinde legal.
    """
    meta = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if meta.get("clip_scope") != "Comunitat Valenciana" or meta.get("web_crs") != "EPSG:3857":
        raise ValueError("La cartografía ICV no tiene cobertura autonómica verificable")
    x0, y0 = meta["origin_upper_left_m"]
    px, size = meta["pixel_size_m"], meta["tile_size_px"]
    west, south, east, north = COORDS
    lon = west + (np.arange(WIDTH) + .5) * (east-west) / WIDTH
    lat = north - (np.arange(HEIGHT) + .5) * (north-south) / HEIGHT
    mx = 6378137 * np.deg2rad(lon)
    my = 6378137 * np.arcsinh(np.tan(np.deg2rad(lat)))
    ix = np.floor((mx-x0)/px).astype(int)
    iy = np.floor((y0-my)/px).astype(int)
    mask = np.zeros((HEIGHT, WIDTH), dtype=bool)
    for tile in meta["tiles"]:
        row, col = tile["row"], tile["col"]
        yy = np.flatnonzero(iy // size == row)
        xx = np.flatnonzero(ix // size == col)
        if not yy.size or not xx.size:
            continue
        with Image.open(path / "code" / tile["file"]) as im:
            if im.size != (size, size):
                raise ValueError("Tesela ICV de dimensiones incorrectas")
            # Las teselas P codifican el valor original en el índice de paleta.
            rgba = np.asarray(im.convert("RGBA"))
            samples = rgba[np.ix_(iy[yy] % size, ix[xx] % size)]
            codes = samples[:, :, 0]
            mask[np.ix_(yy, xx)] = (samples[:, :, 3] > 0) & (codes >= 1) & (codes <= 14)
    return mask


def coverage(mask):
    _, south, _, north = COORDS
    lat = north - (np.arange(HEIGHT) + .5) * (north-south) / HEIGHT
    return {"total": int(mask.sum()),
            "norte": int(mask[lat > 40.45].sum()),
            "sur": int(mask[lat < 38.45].sum())}


class SplitBlock(Exception):
    """El cálculo excede los límites interactivos; reducir su área."""


def block_geometry(x, y, w, h):
    west, south, east, north = COORDS
    dx = (east - west) / WIDTH
    dy = (north - south) / HEIGHT
    left, top = west + x * dx, north - y * dy
    rectangle = ee.Geometry.Rectangle([left, top - h * dy, left + w * dx, top], geodesic=False)
    return rectangle, [dx, 0, left, 0, -dy, top]


def request_block(s2, cv_geometry, x, y, w, h):
    area, transform = block_geometry(x, y, w, h)
    # La misma colección y orden temporal para los dos índices. Filtrar por
    # bloque evita procesar escenas y polígonos exteriores a la petición.
    empty = ee.Image.constant([0, 0]).rename(BANDS).toFloat().updateMask(ee.Image(0))
    images = ee.ImageCollection([empty]).merge(s2.filterBounds(area).map(mask_clouds).map(add_indices).sort("system:time_start", True))
    mosaic = images.mosaic().clip(cv_geometry)
    packed = mosaic.clamp(-1, 1).multiply(10000).round().toInt16().unmask(NODATA, False).toInt16()
    params = {"bands": BANDS, "crs": "EPSG:4326", "crs_transform": transform,
              "dimensions": [w, h], "format": "NPY"}
    for attempt in range(2):
        try:
            url = packed.getDownloadURL(params)
            response = requests.get(url, timeout=(20, 150))
        except requests.exceptions.ReadTimeout:
            raise SplitBlock("Tiempo máximo de lectura superado") from None
        except requests.exceptions.RequestException:
            if attempt == 0:
                time.sleep(8)
                continue
            raise SplitBlock("Error de conexión persistente") from None
        except ee.EEException as exc:
            message = str(exc).lower()
            if any(word in message for word in ("timed out", "deadline", "memory", "too many pixels", "computation exceeded")):
                raise SplitBlock("Límite de cálculo Earth Engine") from None
            if attempt == 0 and any(word in message for word in ("429", "503", "502", "500", "unavailable", "internal error")):
                time.sleep(8)
                continue
            raise RuntimeError("Earth Engine rechazó la petición de un bloque; revisar permisos y configuración") from None
        if response.status_code in (408, 504):
            raise SplitBlock(f"HTTP {response.status_code}") from None
        if response.status_code in (429, 500, 502, 503):
            if attempt == 0:
                time.sleep(8)
                continue
            raise SplitBlock(f"HTTP {response.status_code} persistente") from None
        if response.status_code != 200:
            # La respuesta puede contener detalles útiles, pero no se registra
            # la URL firmada ni el cuerpo completo.
            message = response.text[:2000].lower()
            if any(word in message for word in ("memory limit", "timed out", "deadline exceeded", "computation exceeded", "too many pixels")):
                raise SplitBlock("Límite de cálculo Earth Engine") from None
            raise RuntimeError(f"Earth Engine HTTP {response.status_code} en bloque {x},{y}") from None
        try:
            arr = np.load(io.BytesIO(response.content), allow_pickle=False)
            if arr.shape != (h, w) or not arr.dtype.names or not all(b in arr.dtype.names for b in BANDS):
                raise ValueError("Cuadrícula inesperada")
            values = np.stack([arr[b] for b in BANDS])
            if not np.all((values == NODATA) | ((values >= -10000) & (values <= 10000))):
                raise ValueError("Valores fuera de rango")
            return values.astype(np.int16)
        except (ValueError, KeyError, TypeError):
            raise RuntimeError(f"Respuesta numérica inválida en bloque {x},{y}") from None
    raise RuntimeError("No se pudo completar la petición")


def collect_grid(s2, mask, cv_geometry):
    grid = np.full((2, HEIGHT, WIDTH), NODATA, dtype=np.int16)

    def visit(x, y, w, h):
        local_mask = mask[y:y+h, x:x+w]
        if not local_mask.any():
            print(f"Bloque {x},{y} sin combustible vegetal; omitido", flush=True)
            return
        print(f"Earth Engine: bloque {x},{y} ({w}x{h}), NDMI y NDVI", flush=True)
        try:
            values = request_block(s2, cv_geometry, x, y, w, h)
        except SplitBlock as exc:
            if max(w, h) <= 200:
                raise RuntimeError(f"Bloque mínimo {x},{y} no disponible: {exc}; se conservan los datos publicados") from None
            print(f"  {exc}; se divide solo este bloque", flush=True)
            if w >= h:
                half = w // 2
                visit(x, y, half, h)
                visit(x + half, y, w - half, h)
            else:
                half = h // 2
                visit(x, y, w, half)
                visit(x, y + half, w, h - half)
            return
        values[:, ~local_mask] = NODATA
        grid[:, y:y+h, x:x+w] = values
        print(f"  Bloque recibido: {np.count_nonzero(values != NODATA)} valores válidos", flush=True)

    for y in range(0, HEIGHT, BLOCK_H):
        for x in range(0, WIDTH, BLOCK_W):
            visit(x, y, min(BLOCK_W, WIDTH-x), min(BLOCK_H, HEIGHT-y))
    return grid


def web_mercator_rows():
    # Leaflet proyecta el PNG en EPSG:3857; la matriz de consulta permanece
    # en EPSG:4326. Reproyectamos por vecino más próximo los centros de píxel.
    south, north = COORDS[1], COORDS[3]
    bottom, top = np.arcsinh(np.tan(np.deg2rad([south, north])))
    merc_y = top - (np.arange(HEIGHT) + 0.5) * (top-bottom) / HEIGHT
    lat = np.rad2deg(np.arctan(np.sinh(merc_y)))
    return np.clip(np.floor((north-lat)*HEIGHT/(north-south)).astype(int), 0, HEIGHT-1)


def rgb(color):
    return [int(color[i:i+2], 16) for i in (1, 3, 5)]


def render_product(key, values, folder):
    valid = values != NODATA
    encoded = np.where(valid, values.astype(np.int32) + 10000, 0)
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    rgba[:, :, 0] = encoded >> 8
    rgba[:, :, 1] = encoded & 255
    rgba[:, :, 3] = valid.astype(np.uint8) * 255
    Image.fromarray(rgba).save(folder / "values.png", optimize=True)

    # Reutilizar la rejilla numérica evita otras dos peticiones a Earth Engine.
    projected = values[web_mercator_rows(), :]
    valid = projected != NODATA
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    if key == "ndmi":
        stops = [item["quantity"] * 10000 for item in NDMI_LEGEND]
        palette = np.array([rgb(item["color"]) for item in NDMI_LEGEND])
        for c in range(3):
            rgba[:, :, c] = np.rint(np.interp(projected, stops, palette[:, c])).astype(np.uint8)
    else:
        classes = np.searchsorted([0, 1500, 3000, 4500, 6000, 8000], projected, side="right")
        rgba[:, :, :3] = np.array([rgb(item["color"]) for item in NDVI_LEGEND], dtype=np.uint8)[classes]
    rgba[:, :, 3] = valid.astype(np.uint8) * 255
    rgba[~valid] = 0
    Image.fromarray(rgba).save(folder / "map.png", optimize=True)


def main():
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    ee.Initialize(credentials=creds, project=PROJECT)
    ee.data.setDeadline(240000)
    cv = json.loads(CV_PATH.read_text(encoding="utf-8"))
    province = ee.FeatureCollection([ee.Feature(ee.Geometry(f["geometry"])) for f in cv["features"]])
    cv_geometry = province.geometry()
    mask = forest_mask()
    mask_counts = coverage(mask)
    print(f"Máscara autonómica ICV: {mask_counts}", flush=True)
    if min(mask_counts['norte'], mask_counts['sur']) < 1000:
        raise ValueError("La máscara ICV no cubre los extremos de Castellón y Alicante")
    end = ee.Date(datetime.now(timezone.utc).isoformat())
    start = end.advance(-45, "day")
    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
          .filterBounds(cv_geometry)
          .filterDate(start, end)
          .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 30))
          .sort("system:time_start", True))
    count = s2.size().getInfo()
    if count < 1:
        raise RuntimeError("Sin escenas Sentinel-2: no se alteran productos anteriores")
    oldest = ee.Date(s2.aggregate_min("system:time_start")).format("YYYY-MM-dd'T'HH:mm:ss'Z'").getInfo()
    newest = ee.Date(s2.aggregate_max("system:time_start")).format("YYYY-MM-dd'T'HH:mm:ss'Z'").getInfo()
    now = datetime.now(timezone.utc).isoformat()
    # Primero se completa cada producto en una carpeta temporal; no se publica al ejecutarse.
    print(f"Sentinel-2: {count} escenas; iniciando descarga por bloques", flush=True)
    grid = collect_grid(s2, mask, cv_geometry)
    for i, (key, name, legend) in enumerate([
        ("ndmi", "NDMI · Humedad de la vegetación", NDMI_LEGEND),
        ("ndvi", "NDVI · Vigor de la vegetación", NDVI_LEGEND),
    ]):
        folder = OUT / key
        folder.mkdir(parents=True, exist_ok=True)
        render_product(key, grid[i], folder)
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
            "dimensions": [WIDTH, HEIGHT],
            "style_version": "grid-v3-icv",
            "forest_mask_source": MASK_SOURCE,
            "forest_mask_counts": mask_counts,
            "valid_pixel_counts": coverage(grid[i] != NODATA),
            "processing": "Bloques EPSG:4326; mapa EPSG:3857 por vecino más próximo",
            "clip_scope": "Comunitat Valenciana",
            "clip_geometry": str(CV_PATH),
            "image_crs": "EPSG:3857",
            "values_crs": "EPSG:4326",
            "encoding": {"type": "rg16", "offset": -1, "scale": 10000},
            "decimals": 4,
            "unit": "",
            "legend": legend,
            "status": "testing_not_published",
            "notes": "Escenas recientes superpuestas; los píxeles pueden proceder de fechas distintas. Máscara de combustible vegetal ICV 2021, aproximación y no deslinde forestal legal.",
            "style_status": "historic" if key == "ndmi" else "provisional",
        }
        (folder / "manifest.json").write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{key.upper()}: dos PNG y manifiesto de prueba generados ({count} escenas); no publicados")


if __name__ == "__main__":
    main()
