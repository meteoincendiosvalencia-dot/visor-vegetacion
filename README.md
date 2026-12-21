# Visor combinado del estado del combustible — Comunitat Valenciana / Valencia (v8, paquete local)

**Estado**: La geometría de SPI/SPEI ya usa la Comunitat Valenciana completa según el SHP CV (Alicante, Castellón y Valencia). Scott-Burgan 2021 y CBH 2024 incorporados con datos reales; AVAMET con estaciones reales, pero sin observaciones importadas; NDMI y NDVI con generador preparado, todavía sin productos publicados; SPI-3 y SPEI-3/6/12 con importador verificado mediante datos de ensayo, sin ningún NetCDF real importado. **Esta versión no se ha subido a GitHub ni se han ejecutado GitHub Actions.**

## Qué se ha completado

- Mapa Leaflet, selector a la derecha y leyenda a la izquierda; conserva el zoom al cambiar de capa.
- Modelos **Scott-Burgan 2021** con **46 mosaicos a 25 m**, 46 mosaicos de códigos originales, leyenda de 22 clases de la imagen del usuario y consulta por punto. La precisión de visualización no es la resolución original ICV de 10 m.
- **CBH 2024**: imagen de 1.800×2.200 px, consulta numérica en metros y leyenda propia; derivado del GeoTIFF ICV de 10 m mediante sus pirámides reducidas. Los valores cartográficos del mapa web son aproximados.
- **AVAMET**: 217 estaciones provinciales provenientes del GeoJSON ICV, convertidas a EPSG:4326; tarjetas que muestran únicamente temperatura y humedad. Sin cifras inventadas. La capa es independiente de los mapas temáticos.
- Botón AVAMET **«Comprobar captura publicada»** (solo relee JSON) y opción **«Importar JSON»** local. El código no consulta MeteoXarxa al hacer clic en una estación.
- Importador **SPI-3 y SPEI-3/6/12** para **ERA5-Drought** de Copernicus. Ahora recorta la imagen a las tres provincias de la **Comunitat Valenciana** mediante el SHP original `fuentes/CV_original.shp`, convertido a `assets/comunitat_valenciana.geojson`. La imagen tiene transparencia real fuera del polígono, no solo un rectángulo.
- Mantiene la malla numérica original **0,25° × 0,25°** en `values.png` (EPSG:4326). Solo la **imagen de presentación** se reproyecta por vecino más próximo a EPSG:3857 para encajar en Leaflet; el borde se renderiza a 128 subpíxeles por celda para evitar el serrado del contorno sin añadir detalle meteorológico. Los valores no se interpolan.
- En el navegador, al pulsar una celda de SPI/SPEI se consulta primero el **GeoJSON CV**; si el punto está fuera del polígono, devuelve sin datos aunque una celda meteorológica interseque parcialmente con el borde.
- Las nueve categorías proceden de las conversaciones. **Los umbrales y los colores son provisionales**, hasta recuperar una tabla exacta de la versión antigua; no se deben presentar como simbología histórica confirmada.
- Mejoras de caché y procedencia de datos: mes visible, fuente, intervalo, datos espaciales y fecha. No se activa un producto sin manifiesto publicado.

## SPI y SPEI: descarga manual desde Copernicus

Fuente **ERA5-Drought 1.0**, Copernicus Climate Data Store (CC-BY 4.0):

- https://cds.climate.copernicus.eu/datasets/derived-drought-historical-monthly
- Documentación de solicitudes: https://confluence.ecmwf.int/spaces/CKB/pages/505098252/Data+retrieval

La versión *consolidada* tiene un retraso de 2–3 meses respecto del presente; no debe mostrarse un mes más reciente si aún no está disponible. Es una cuadrícula climática de 0,25 grados, NO una malla de 28×28 km exactos (los kilómetros este-oeste dependen de la latitud).

El flujo **no realiza descargas automáticas**:

```bash
# 1) Crear cuatro solicitudes JSON (sin internet), por ejemplo para septiembre de 2026:
python tools/preparar_solicitudes_copernicus.py --mes 2026-09

# 2) Acceder al CDS, aceptar la licencia, descargar los archivos .nc y descomprimirlos.
# 3) Convertir un archivo por producto (sin peticiones de red):
python tools/convertir_copernicus.py --entrada ruta/spi03_gamma_global_era5_moda_ref1991to2020_202609.nc --indice spi3 --mes 2026-09
python tools/convertir_copernicus.py --entrada ruta/spei03_loglogistic_global_era5_moda_ref1991to2020_202609.nc --indice spei3 --mes 2026-09
python tools/convertir_copernicus.py --entrada ruta/spei06_loglogistic_global_era5_moda_ref1991to2020_202609.nc --indice spei6 --mes 2026-09
python tools/convertir_copernicus.py --entrada ruta/spei12_loglogistic_global_era5_moda_ref1991to2020_202609.nc --indice spei12 --mes 2026-09
```

Los nombres anteriores son **ejemplos de nomenclatura**, comprueba el nombre real descargado. Si el NetCDF incluye más de una variable numérica, añade `--variable NOMBRE`, usando el nombre real que indique xarray. Dependencias: `numpy`, `Pillow`, `xarray`, `scipy`, `shapely` (y `rasterio` si importas GeoTIFF).

El script usa el archivo `assets/comunitat_valenciana.geojson`, generado desde el SHP `CV(1).shp` que aportaste. El límite original tiene **tres geometrías provinciales válidas**, sin simplificación. Las coordenadas parecen EPSG:4326, pero el SHP recibido no incluye `.prj` y esa identificación queda documentada como inferencia.

La selección de datos conserva las celdas de 0,25° que **intersectan con área positiva** el límite de la Comunitat Valenciana, incluidas las celdas de costa parcialmente dentro. Genera:

- `map.png`: representación Web Mercator EPSG:3857 con transparencia fuera del polígono, colores por vecino más próximo y 128 subpíxeles de borde por celda. La imagen sobre Leaflet se alinea correctamente con el mapa.
- `values.png`: valores numéricos originales sin interpolación, exactamente **un píxel por celda ERA5** (EPSG:4326).
- `manifest.json`: procedencia, mes, resolución, extensión geográfica, tipo de recorte y codificación de valores.

Una imagen más grande no significa una predicción de mayor resolución; la resolución meteorológica sigue siendo 0,25°.

Para regenerar el límite desde el SHP del paquete (se necesita `pyshp` y `shapely`):

```bash
python tools/preparar_limite_cv.py --shp fuentes/CV_original.shp
```

Esta transformación afecta exclusivamente a SPI/SPEI. **Scott-Burgan, CBH y las estaciones AVAMET continúan delimitadas a la provincia de Valencia**, según la configuración anterior.

## AVAMET: captura manual de dos variables

Fuente: https://www.avamet.org/mxo-meteoxarxaonline.html

```bash
# Sin acceder a internet si tienes el HTML capturado:
python tools/actualizar_avamet.py --html meteoxarxa.html

# Alternativa, UNA solicitud HTTP a la página general y filtrado provincial:
python tools/actualizar_avamet.py --descargar
```

Guarda `assets/avamet/observaciones.json` con `temperatura_c`, `humedad_pct` y, si figura en la tabla, metadato `age_minutes` para la antigüedad. No guarda viento, precipitaciones, rachas ni presiones. Una petición a la página completa suele incluir otras variables, aunque el extractor no las conserve; seleccionar dos columnas **no reduce por sí solo el número de peticiones HTTP ni los bytes descargados**.

**Estado de verificación**: analizador HTML probado con variantes sintéticas; no validado contra una captura real de AVAMET por falta de conectividad del entorno de desarrollo. Rechaza actualizaciones con menos de 10 estaciones válidas para proteger la captura anterior. Antes de redistribuir datos en un sitio público, comprobar las condiciones de reutilización de AVAMET. Nunca presentar el momento de descarga como hora exacta de cada observación.

## NDMI y NDVI

`scripts/generar_ndmi_ndvi.py` genera los dos índices desde Sentinel-2 a través de Earth Engine con autenticación temporal OIDC y los deja como artefactos de prueba. **No se ha ejecutado y no publica automáticamente en GitHub.** La leyenda NDVI de siete clases todavía no coincide necesariamente con la versión antigua; el NDMI sí conserva las paradas del script histórico.

Los activos publicados se detectarían automáticamente en `assets/indices/{ndmi,ndvi,spi3,spei3,spei6,spei12,cbh}/manifest.json` siempre que declaren `status: published`.

## Validaciones locales

```bash
pip install pytest numpy Pillow xarray scipy shapely beautifulsoup4 rasterio pyshp
python -m pytest -q tests/test_pipeline.py
node --check /ruta/al/js-extraido-de-index.html
python -m http.server 8000
```

**Resultados de v6:** ocho pruebas automatizadas locales correctas, incluida conversión de NetCDF de ejemplo a PNG cartográfico y rejilla numérica, máscara autonómica, presencia de las tres capitales y transparencia exterior. Comprobación adicional del selector espacial de JavaScript frente a Shapely con **1.005 puntos de prueba: 0 discrepancias**. Sintaxis JavaScript comprobada con `node --check`.

**No se ha podido completar una prueba interactiva del mapa en el navegador ni descargar datos reales de Copernicus.** Los NetCDF de las pruebas son sintéticos y **no forman parte de los productos publicados**. La validación local no sustituye la comprobación visual en GitHub Pages.

## Publicación y seguridad

- El ZIP **no incluye workflows de GitHub** para evitar introducir ejecuciones nuevas inadvertidamente. Al publicar, conservar los workflows OIDC ya existentes del repositorio, pero no ejecutarlos hasta acordarlo.
- No subir `.cdsapirc`, credenciales de Google, HTML completo privado, tokens ni archivos NetCDF globales innecesarios.
- Publicar los datos cartográficos ligeros y el código, idealmente en un único commit, **solo cuando se hayan validado las capas pendientes**.
- Mantener copias de seguridad fuera de la cuenta GitHub.

## v7 · Descarga integrada de los cuatro índices desde el CDS (sin GitHub Actions)

**Estado actual de los datos:** todavía no hay NetCDF real importado en el paquete. Hemos confirmado el acceso oficial a los cuatro productos, pero **la descarga necesita credenciales personales CDS** y el entorno de este asistente no permite realizarla. No se han creado mapas inventados ni se han activado los botones de los índices.

Hemos añadido `tools/actualizar_indices_cds.py`, que realiza una única operación local completa:

1. Solicita SPI-3, SPEI-3, SPEI-6 y SPEI-12 de la misma versión ERA5-Drought, mismo mes y misma referencia climática 1991–2020.
2. Descarga (si se usa `--descargar`) con **cuatro peticiones CDS**, o lee los archivos reales descargados previamente desde una carpeta local (`--archivos`).
3. Solicita únicamente un rectángulo que abarca la Comunitat Valenciana, con margen, mediante `area: [41.25, -2.25, 37.25, 1.25]` en la petición CDS. Este rectángulo **no** es el recorte final.
4. Procesa con `convertir_copernicus.py`, conservando los valores originales de la malla de 0,25°, y aplica el contorno exacto `assets/comunitat_valenciana.geojson` derivado del SHP CV.
5. Valida las cuatro imágenes, rejillas numéricas, fechas y manifiestos. **Solo si todas están correctas**, sustituye los cuatro productos en `assets/indices` (con restauración si alguna copia falla).
6. Guarda `assets/indices/cds-actualizacion.json` para conocer mes de referencia, producto y fecha de procesamiento.

**Uso con cuenta CDS:**

```bash
pip install cdsapi numpy Pillow xarray scipy shapely rasterio h5netcdf
# Configura tus credenciales CDS exclusivamente en TU ordenador siguiendo:
# https://cds.climate.copernicus.eu/how-to-api
# Acepta primero la licencia CC-BY de ERA5-Drought en su ficha del portal CDS.
python tools/actualizar_indices_cds.py --mes 2026-09 --descargar
```

La versión consolidada de ERA5-Drought tiene un retraso habitual de 2–3 meses. `2026-09` es un **ejemplo de solicitud, no un mes confirmado como disponible**. Para un mes más reciente, confirma la disponibilidad y selecciona `--tipo intermediate_dataset` **solo si el CDS lo ofrece**.

**Uso sin claves, si ya descargaste los archivos desde el portal CDS:**

```bash
python tools/actualizar_indices_cds.py --mes 2026-09 --archivos ./mis-descargas
```

La carpeta `mis-descargas` debe contener los cuatro ZIP `spi3_202609.zip`, `spei3_202609.zip`, `spei6_202609.zip`, `spei12_202609.zip`, o cuatro subcarpetas (`spi3/`, `spei3/`, `spei6/`, `spei12/`) con el NetCDF correspondiente. Si los ZIP vienen con otros nombres, renómbralos sin alterar su contenido. CDS en ocasiones entrega NetCDF directo: también se admiten cuatro `.nc` llamados `spi3_...nc`, `spei3_...nc`, etc.

El HTML del visor detecta automáticamente los cuatro manifiestos cuando se han producido. No se cambia el diseño ni se alteran Scott-Burgan, CBH, AVAMET ni los índices NDMI/NDVI.

**Seguridad:** nunca introducir la clave CDS en archivos de GitHub, ni compartirla por chat. Las operaciones de descarga, cálculo y recorte son locales. No hay ninguna ejecución programada.

Fuentes oficiales:
- https://cds.climate.copernicus.eu/datasets/derived-drought-historical-monthly
- https://confluence.ecmwf.int/spaces/CKB/pages/505098252/Data+retrieval
- https://cds.climate.copernicus.eu/how-to-api

## v8 · Actualización mensual automática SPI/SPEI (22 de cada mes)

**Cadencia acordada para el paquete**: una revisión mensual el día **22 a las 08:23 UTC**, con una única ejecución programada. En invierno son las 09:23 hora peninsular; en verano, las 10:23. No se repiten descargas todos los días ni se usa un cron quincenal.

**Producto**: ERA5-Drought *intermediate_dataset* (ERA5T, provisional), que Copernicus publica mensualmente aproximadamente un mes después del mes observado. Para minimizar consultas anticipadas se pide el **mes natural anterior** al de la ejecución. Copernicus no garantiza un día fijo: el día 22 deja un margen prudente tras el cierre del mes. Ejemplo: el 22/12/2026 se intentaría publicar **noviembre de 2026** si el CDS ya lo ofrece; de lo contrario, se mantienen las imágenes anteriores. Si todavía no está disponible, falla la actualización y se mantienen los mapas previos; no hay mapas ficticios ni publicación parcial. Los mapas identifican su mes y su condición provisional. La versión consolidada es posterior (2–3 meses de retraso). Si se prioriza exclusivamente información consolidada, habrá que cambiar tanto el tipo de producto como la estrategia del mes objetivo.

Archivos de automatización incluidos:

- `.github/workflows/actualizar-sequia-mensual.yml`: cron mensual y publicación directa de GitHub Pages cuando hay datos nuevos. Se puede lanzar manualmente con `workflow_dispatch`, o marcar `solo_publicar` para la primera publicación sin contactar al CDS.
- `tools/actualizacion_mensual.py`: determina el mes objetivo, verifica si ya está completo y evita nuevas descargas cuando no hay cambios.
- `tools/actualizar_indices_cds.py`: procesa los cuatro índices, publica solo si las cuatro descargas y comprobaciones son correctas y marca la procedencia provisional.
- `requirements-copernicus.txt`: dependencias de ejecución.

**Requisitos para activarla en el repositorio de GitHub (una sola vez):**

1. Subir **el contenido descomprimido** de este paquete al repositorio `meteoincendiosvalencia-dot/visor-vegetacion`, respetando `index.html`, `assets/`, `tools/`, `requirements-copernicus.txt` y `.github/workflows/`. No publicar el ZIP como archivo de la web. Usar un solo commit local y `git push` para evitar despliegues repetidos. El paquete contiene más de 100 archivos, por lo que la subida web de GitHub no es la opción más práctica.
2. Crear una cuenta personal en https://cds.climate.copernicus.eu/, entrar en `derived-drought-historical-monthly`, aceptar la licencia y copiar la clave de acceso de https://cds.climate.copernicus.eu/how-to-api **sin enviarla al chat**.
3. En GitHub → repositorio → Settings → Secrets and variables → Actions → New repository secret, crear **`CDS_API_KEY`** con el token personal CDS. El secreto nunca se escribe en el código ni se incluye en el paquete.
4. En Settings → Pages → Build and deployment → Source seleccionar **GitHub Actions**. Es necesario porque los commits hechos con `GITHUB_TOKEN` no generan por sí solos otro despliegue. El mismo workflow incluye `actions/deploy-pages` para actualizar la web.
5. En Actions → «Actualizar SPI y SPEI de Copernicus (mensual)» → Run workflow → marcar **solo_publicar**, ejecutar una sola vez si hace falta desplegar inmediatamente los mapas existentes sin llamar a CDS. Para producir los primeros índices reales, ejecutar el workflow **sin** `solo_publicar` cuando la clave esté configurada, o esperar al siguiente día 22. No lanzar pruebas repetidas.

**Precauciones:**

- No hay una ejecución real ni una conexión a CDS verificadas desde este entorno. Hay once pruebas locales correctas, pero la primera descarga automática real debe comprobarse con el token personal.
- Al no encontrar la clave CDS, el job no solicita datos y lo registra como aviso. Si la descarga falla o falta algún producto, no se hace commit ni se despliega una capa incompleta.
- El workflow crea como máximo un commit por mes de referencia, si hay datos nuevos, y publica el sitio **en ese mismo workflow**. El servicio GitHub Pages debe estar autorizado y el `GITHUB_TOKEN` debe poder escribir en la rama principal.
- GitHub puede desactivar los cron en repositorios públicos tras **60 días sin actividad**. Conviene revisar que el workflow sigue habilitado después de periodos prolongados sin commits; una cuenta en desarrollo activo normalmente evita este problema, pero no se garantiza continuidad indefinida.
- Todo el raster se recorta poligonalmente al **SHP de la Comunitat Valenciana**, sin falsear la resolución ERA5 de 0,25°. Las estaciones AVAMET y las capas Scott/CBH conservan su delimitación a la provincia de Valencia.
- Es un calendario operativo propuesto, no un compromiso de que Copernicus publique precisamente el día 22. El mes se comprueba por manifiesto y nunca se representa un mes más reciente que el descargado.

Verificar la determinación de fechas sin acceder a Copernicus:

```bash
python tools/actualizacion_mensual.py --mostrar-mes --fecha 2026-12-22
# -> 2026-11
pytest -q tests/test_pipeline.py
```

## Captación meteorológica SIGIF compartida

El único workflow de captación de estaciones SIGIF/MetPif es [actualizar-metpif-manual.yml](https://github.com/meteoincendiosvalencia-dot/visor-vegetacion/actions/workflows/actualizar-metpif-manual.yml), del repositorio `visor-vegetacion`. Hace una consulta puntual al WFS del ICV (`0508_METPIF`), valida la respuesta y publica `assets/metpif/observaciones.json`. El script evita nuevas descargas si la captura anterior tiene menos de 15 minutos. No hay cron SIGIF.

Vegetación (incluido DPV), puntos calientes e hidrología leen la misma [captura JSON](https://raw.githubusercontent.com/meteoincendiosvalencia-dot/visor-vegetacion/main/assets/metpif/observaciones.json). Sus botones de actualización apuntan a la misma ruta del Worker, `POST /api/update/metpif`, que debe despachar exclusivamente ese workflow. «Cargar última captura» relee el JSON, no consulta el WFS. Los rayos SIGIF constituyen otro producto (KMZ/KML) y mantienen su workflow independiente.

No trasladar la captura ni crear otro workflow WFS para nuevos visores: reutilizar el JSON y la misma ruta de actualización. La configuración desplegada del Worker no se modifica al editar estas instrucciones.


## Workflows de diagnóstico archivados (21/12/2026)

Los siguientes YAML se conservan en [`.github/workflow-archive/`](.github/workflow-archive/) fuera de la ruta que activa GitHub Actions:

- `diagnostico-metpif-manual.yml`
- `generar-ndmi-prueba.yml`

Son pruebas iniciales ya sustituidas por captaciones validadas. No se eliminan sus scripts ni sus datos. Para recuperar un diagnóstico, revisar su contenido y mover el YAML a `.github/workflows/` mediante un commit. La restauración no implica activar actualizaciones periódicas.

Se mantienen `verificar-earth-engine.yml` y `verificar-google-cloud.yml` para resolver problemas de permisos/autenticación sin recalcular los índices.
