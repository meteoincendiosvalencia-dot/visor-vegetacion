"""One manual request to the public ICV MetPif WFS. Never infer missing readings."""
import datetime as dt
import json
import math
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://terramapas.icv.gva.es/0508_METPIF"
OUT = Path("assets/metpif/observaciones.json")
UTC = dt.timezone.utc
MAX_BYTES = 10 * 1024 * 1024
MIN_STATIONS = 20
MAX_AGE_MINUTES = 90

FIELDS = {
    "temp": ("temperatura_c", -50, 60),
    "temp_min": ("temperatura_min_c", -50, 60),
    "temp_max": ("temperatura_max_c", -50, 60),
    "hrel": ("humedad_pct", 0, 100),
    "prec": ("precipitacion_dia_mm", 0, 2000),
    "vent": ("viento_kmh", 0, 300),
    "vent_dir": ("direccion_viento_deg", 0, 360),
    "vent_max": ("racha_max_kmh", 0, 350),
    "pres": ("presion_hpa", 500, 1100),
}
UNITS = {"temperatura_c":"°C","temperatura_min_c":"°C","temperatura_max_c":"°C",
         "humedad_pct":"%","precipitacion_dia_mm":"mm","viento_kmh":"km/h",
         "direccion_viento_deg":"°","racha_max_kmh":"km/h","presion_hpa":"hPa",
         "dpv_kpa":"kPa"}

def numeric(value, lo, hi):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
        if not value:
            return None
    try:
        n = float(value)
    except (ValueError, TypeError):
        return None
    return n if math.isfinite(n) and lo <= n <= hi else None

def timestamp(value):
    """Only offset-aware source dates can be converted to UTC."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)

def iso(value):
    return value.isoformat() if value is not None else None

def dpv(t, h):
    if t is None or h is None:
        return None
    return round(0.6108 * math.exp(17.27 * t / (t + 237.3)) * (1 - h / 100), 3)

def download():
    query = urllib.parse.urlencode({"service":"WFS","version":"2.0.0","request":"GetFeature",
        "typeNames":"ms:METPIF.Estaciones","outputFormat":"application/json; subtype=geojson",
        "srsName":"EPSG:4326"})
    req = urllib.request.Request(URL+"?"+query, headers={"Accept":"application/json",
                                "User-Agent":"MetVlc-MetPif-manual/1.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        raw = response.read(MAX_BYTES+1)
        print(f"SIGIF HTTP {response.status}; {len(raw):,} bytes")
    if len(raw) > MAX_BYTES:
        raise ValueError("Respuesta demasiado grande")
    return json.loads(raw)

def normalize(data, now):
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"),list):
        raise ValueError("No es un FeatureCollection")
    features = data["features"]
    if len(features) < MIN_STATIONS:
        raise ValueError("Número de estaciones insuficiente")
    matched = data.get("numberMatched")
    if matched is not None and (not str(matched).isdigit() or int(matched) != len(features)):
        raise ValueError("Respuesta WFS incompleta o recortada")
    stations, catalog = {}, []
    counts = {"total":len(features),"con_temperatura_hr":0,"con_fecha_verificada":0,"recientes":0,"sin_datos":0}
    samples = []
    for f in features:
        p = f.get("properties") or {}
        geom = f.get("geometry") or {}
        xy = geom.get("coordinates")
        if geom.get("type") != "Point" or not isinstance(xy,list) or len(xy) < 2:
            raise ValueError("Geometría no puntual")
        lon, lat = numeric(xy[0], -2.5, 1.8), numeric(xy[1], 37, 41.5)
        if lon is None or lat is None:
            raise ValueError("Coordenadas fuera de la cobertura esperada")
        ident = str(p.get("id","")).strip()
        if not re.fullmatch(r"[0-9]+", ident) or ident in stations:
            raise ValueError("ID de estación inválido o duplicado")
        name = str(p.get("nombre") or "").strip()
        if not name:
            raise ValueError("Estación sin nombre")
        link = "https://meteo.prevencionincendiosgva.es/DatosEstacion/Detalle/"+ident
        catalog.append({"id":ident,"code":p.get("cod_estacion") or None,"name":name,
                        "coordinates":[lon,lat],"altitude_m":numeric(p.get("altitud"),-100,3000),
                        "municipality":p.get("noms_mun") or None,"region":p.get("comarca") or None,
                        "province":p.get("provincia") or None,"station_url":link})
        observed_raw = p.get("fecha_observacion") or None
        observed = timestamp(observed_raw)
        sync = timestamp(p.get("fecha_sincronizacion"))
        row = {dst:numeric(p.get(src),lo,hi) for src,(dst,lo,hi) in FIELDS.items()}
        present = any(v is not None for v in row.values())
        if row["temperatura_c"] is not None and row["humedad_pct"] is not None:
            counts["con_temperatura_hr"] += 1
        if observed:
            counts["con_fecha_verificada"] += 1
        age = (now-observed).total_seconds()/60 if observed else None
        if not present:
            quality = "no_data"; counts["sin_datos"] += 1
        elif age is None:
            quality = "unknown_time"
        elif age < -5:
            quality = "future"
        elif age > MAX_AGE_MINUTES:
            quality = "stale"
        else:
            quality = "recent"; counts["recientes"] += 1
        row.update({"dpv_kpa":dpv(row["temperatura_c"],row["humedad_pct"]),
                    "measured_at_utc":iso(observed),"observed_at_raw":observed_raw,
                    "synchronized_at_utc":iso(sync),"quality":quality})
        stations[ident] = row
        if observed_raw and len(samples)<3:
            samples.append({"name":name,"fecha_observacion":observed_raw,"quality":quality,
                            "temp":row["temperatura_c"],"hrel":row["humedad_pct"]})
    if counts["con_temperatura_hr"] < 10:
        raise ValueError("Menos de 10 estaciones con temperatura y humedad; se mantiene la captura anterior")
    print("Resumen:", json.dumps(counts,ensure_ascii=False))
    print("Ejemplos de lectura:", json.dumps(samples,ensure_ascii=False))
    if counts["recientes"] == 0:
        print("::warning::Sin lecturas recientes con fecha verificable; no interpretar como observaciones actuales.")
    return {"version":1,"status":"published","source":"ICV / Generalitat Valenciana · SIGIF MetPif",
            "source_url":URL,"license":"CC BY 4.0 Generalitat","captured_at":iso(now),
            "max_age_minutes":MAX_AGE_MINUTES,"units":UNITS,"counts":counts,
            "catalog":catalog,"stations":stations}

def main():
    if OUT.exists():
        previous = json.loads(OUT.read_text(encoding="utf-8"))
        age = (dt.datetime.now(UTC)-dt.datetime.fromisoformat(previous["captured_at"])).total_seconds()
        if 0 <= age < 900:
            print("Última descarga hace menos de 15 minutos. No se repite.")
            return
    data = download()
    snapshot = normalize(data, dt.datetime.now(UTC))
    OUT.parent.mkdir(parents=True,exist_ok=True)
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    os.replace(temp,OUT)
    print("Captura validada preparada para publicar.")

if __name__ == "__main__":
    main()
