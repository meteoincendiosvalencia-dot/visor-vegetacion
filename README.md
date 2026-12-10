# Visor de vegetación · Provincia de Valencia

Primera versión del visor cartográfico del proyecto INCENDIOS Y METEO.

## Estado actual
- Mapa interactivo Leaflet con fondo OpenStreetMap.
- Selector de capas, control de opacidad, posición y consulta de coordenadas.
- Estaciones AVAMET: servicio WMS ICV `0508_AVAMET`, capa `AVAMET.Estaciones`. Su funcionamiento depende de la disponibilidad del servidor externo.
- NDMI/NDVI, sequía Copernicus, combustibles Scott-Burgan y CBH **pendientes de conectar**. No se muestran valores ficticios.

## Fuentes previstas
- **NDMI/NDVI**: Google Earth Engine, proyecto `incendios-245615` de la cuenta del titular. El acceso a esa cuenta NO se obtiene mediante la conexión a GitHub.
- **Sequía**: Copernicus European Drought Observatory; confirmar producto, escala temporal y servicio.
- **Combustibles Scott-Burgan**: ICV WMS `https://terramapas.icv.gva.es/0509_ModelosCombustible`, identificar nombre de capa a partir de GetCapabilities antes de activarla.
- **Altura base de copa**: GeoTIFF ICV, pendiente de conversión/publicación.
- **Ámbito**: provincia de Valencia; integrar límite provincial tras convertir correctamente el shapefile completo (SHP/SHX/DBF/PRJ).

## Uso
Abrir `index.html` desde un servidor HTTP estático o habilitar GitHub Pages desde Settings → Pages → Deploy from a branch → main / (root).

## Seguridad y validación
No subir claves, tokens de GEE, archivos de cuentas de servicio ni datos privados al repositorio público.
Validar la nomenclatura, disponibilidad y simbología de cada servicio antes de habilitar sus capas.
