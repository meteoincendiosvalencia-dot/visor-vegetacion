# Botones públicos de actualización AVAMET, VIIRS y rayos SIGIF

## Objetivo
Los dos visores están alojados en GitHub Pages y sus usuarios NO deben acceder a una cuenta GitHub. Cada botón público enviará un POST a un Cloudflare Worker autorizado. Solo ese Worker podrá emitir el workflow_dispatch de los scripts existentes. No hay cron ni descargas automáticas.

## Worker previo que debe mantenerse
El proyecto ya dispone de un Worker llamado metvlc-avamet-update, históricamente publicado en:
https://metvlc-avamet-update.miguegolas.workers.dev

IMPORTANTE: el Worker existente ejecuta funciones directas de AVAMET y mantiene /snapshot en KV. Para no perderlas, NO reemplazar por completo su código. Solo añadir la función de cloudflare/worker-actualizaciones.js y una condición en el fetch existente.

## Pasos de puesta en producción (solo una vez)
1. Accede a Cloudflare Dashboard > Workers & Pages > metvlc-avamet-update > Edit code. Guarda una copia de seguridad del código actual.
2. Copia al FINAL del archivo JavaScript del Worker la función completa handleMetVlcPublicUpdate del archivo cloudflare/worker-actualizaciones.js.
3. Al INICIO de su actual export default.fetch(request,env,...), antes de otras condiciones de métodos y rutas, añade:

    if (new URL(request.url).pathname.startsWith('/api/update/')) {
      return handleMetVlcPublicUpdate(request, env);
    }

4. Verifica que el binding KV AVAMET_RATE_LIMIT siga conectado (sin sustituir el código o los valores existentes).
5. En GitHub crea, desde la cuenta meteoincendiosvalencia-dot, un Fine-grained Personal Access Token con acceso SOLO a los repositorios visor-vegetacion y visor-hotspots-viirs-incendios, permiso Actions: Read and write; sin acceso a contenidos, issues, secrets o administración (Metadata: Read implícito).
6. En Cloudflare, Worker > Settings > Variables and Secrets, crea un SECRET (no variable visible) con nombre METVLC_GITHUB_TOKEN y pega el token allí. No publicarlo en GitHub, en el navegador o en el chat.
7. Deploy y verificar que las rutas / y /snapshot de AVAMET siguen respondiendo como antes.
8. Pulsar el botón de actualización en cada visor. Si el Worker devuelve HTTP 202, GitHub ha aceptado iniciar el workflow. Comprueba después el historial de Actions con tu cuenta de administración y que los ficheros JSON han cambiado. Los visitantes no necesitan entrar.
9. Comprueba el límite: un segundo clic antes de 30 minutos devuelve HTTP 429. Si la página informa de error de CORS, verifica el origen permitido en el Worker: https://meteoincendiosvalencia-dot.github.io

## Rutas, permisos y seguridad
POST /api/update/avamet -> cuenta meteoincendiosvalencia-dot, repo visor-vegetacion, workflow actualizar-avamet-manual.yml, branch main.
POST /api/update/viirs -> cuenta meteoincendiosvalencia-dot, repo visor-hotspots-viirs-incendios, workflow actualizar-hotspots.yml, branch main.

El Worker implementa por producto un cooldown de 30 minutos y un límite normal de 12 solicitudes por día UTC, guardados en el KV AVAMET_RATE_LIMIT. No arranca trabajos periódicos ni actualiza datos por sí solo. La solicitud HTTP 202 significa DISPATCH ACEPTADO; no garantiza ejecución ni publicación correcta.

ADVERTENCIA: la comprobación Origin/CORS no constituye control de autenticación; las cabeceras HTTP pueden falsificarse. Cloudflare KV tiene consistencia eventual, por lo que su limitación no es un bloqueo transaccional ante varias solicitudes concurrentes. Si el servicio se publica ampliamente o se espera tráfico hostil, añadir Cloudflare Turnstile/WAF o Durable Object para exclusión mutua sólida. Desactivar el token en GitHub revoca los permisos del puente si hubiera abuso.

No hemos podido desplegar en Cloudflare desde la conexión de GitHub. La extensión y los botones están preparados, pero no se puede afirmar que lancen realmente workflows desde el visor hasta completar el paso de Deploy anterior.

## Actualización de datos sin iniciar sesión
- Los usuarios acceden al visor de vegetación o puntos calientes.
- Pulsan Actualizar datos AVAMET o Actualizar datos VIIRS.
- El botón informa de Solicitud enviada o del bloqueo temporal.
- La captura se publica en la web al finalizar GitHub Actions y GitHub Pages, sin acciones del visitante.

La clave privada NASA FIRMS continúa en el secret FIRMS_MAP_KEY del repositorio VIIRS y nunca se envía al navegador.


## Incorporación de rayos SIGIF (15/12/2026)
El archivo `cloudflare/worker-actualizaciones.js` incluye ahora la tercera operación:
`POST /api/update/rayos` → `visor-hotspots-viirs-incendios` → `actualizar-rayos-manual.yml`,
con `inputs.source_urls` apuntando al KMZ oficial `https://prevencionincendiosgva.es/Meteorologia/GetRayos24hKML` y `inputs.allow_empty = "false"`.

**Acción necesaria en Cloudflare** (GitHub no puede actualizar por sí solo el Worker desplegado):
1. Abrir **Workers & Pages → metvlc-avamet-update → Edit code** y guardar copia del código actualmente desplegado.
2. En la función de gestión de `/api/update/*`, añadir la operación `rayos` con los datos anteriores.
3. En el envío `workflow_dispatch` a GitHub, pasar el campo `inputs` cuando la operación lo contenga: 
   `body: JSON.stringify({ref:'main', ...(op.inputs ? {inputs: op.inputs} : {})})`.
4. Publicar (Deploy). Preservar el resto del Worker: `/`, `/snapshot`, `/health`, y operaciones AVAMET/VIIRS. Preservar secret `METVLC_GITHUB_TOKEN` y KV `AVAMET_RATE_LIMIT`.
5. En `/rayos/`, pulsar «Actualizar datos de rayos» y verificar HTTP 202. Esperar la ejecución manual SIGIF. Si no hay impactos, la tarea finaliza sin error, sin borrar datos antiguos. La aceptación de la solicitud no equivale a datos actualizados.

**Atención**: El JS de este repositorio es una función de referencia, no sustituye al código completo del Worker. Si Cloudflare aloja una versión diferente, realizar una modificación equivalente, evitando duplicar funciones o reemplazar el Worker completo. La ruta debe tener límites de uso. No se programa ninguna actualización periódica.

## SIGIF/MetPif: ruta única de actualización meteorológica

`POST /api/update/metpif` → `visor-vegetacion/.github/workflows/actualizar-metpif-manual.yml`, rama `main`. Todos los visores con estaciones SIGIF usan esta ruta y el JSON compartido del repositorio de vegetación. No crear un despacho por visor ni otro capturador WFS. La descarga de rayos es independiente.

La plantilla del repositorio incluye esta operación como referencia; no sustituir el código del Worker desplegado por la plantilla completa, ya que el Worker puede contener otras rutas añadidas posteriormente. Si hace falta mantenerlo, integrar únicamente la entrada MetPif en su tabla de operaciones y conservar las restantes rutas, credenciales y límites existentes.
