/* METVLC: extension del Worker existente de Cloudflare.
Preservar TODO el codigo existente de AVAMET (/, /health, /snapshot).
En el inicio de export default.fetch(request,env,...), insertar:
  if (new URL(request.url).pathname.startsWith('/api/update/')) {
    return handleMetVlcPublicUpdate(request,env);
  }
Guardar token fine-grained en secret METVLC_GITHUB_TOKEN.
Reutiliza el binding KV AVAMET_RATE_LIMIT ya existente.
CORS no es autenticacion. KV es eventualmente consistente.
*/
async function handleMetVlcPublicUpdate(request,env){
  const origin=request.headers.get('Origin')||'';
  const allowed='https://meteoincendiosvalencia-dot.github.io';
  const headers={
    'Access-Control-Allow-Origin':allowed,
    'Access-Control-Allow-Methods':'POST, OPTIONS',
    'Access-Control-Allow-Headers':'Content-Type',
    'Access-Control-Max-Age':'600',
    'Cache-Control':'no-store','Vary':'Origin'
  };
  const respond=(status,obj,extra={})=>new Response(JSON.stringify(obj),
    {status,headers:{'Content-Type':'application/json; charset=utf-8',...headers,...extra}});
  if(origin!==allowed)return new Response('Origen no permitido',{status:403});
  if(request.method==='OPTIONS')return new Response(null,{status:204,headers});
  if(request.method!=='POST')return respond(405,{ok:false,message:'Solo POST manual'});
  const operations={
    '/api/update/avamet':{name:'avamet',repo:'visor-vegetacion',file:'actualizar-avamet-manual.yml'},
    // Captación meteorológica única, compartida por todos los visores.
    '/api/update/metpif':{name:'metpif',repo:'visor-vegetacion',file:'actualizar-metpif-manual.yml'},
    '/api/update/viirs':{name:'viirs',repo:'visor-hotspots-viirs-incendios',file:'actualizar-hotspots.yml'},
    // SIGIF 24h: endpoint verificado desde GitHub Actions. No se publica
    // una captura vacía salvo confirmación explícita desde Actions.
    '/api/update/rayos':{name:'rayos',repo:'visor-hotspots-viirs-incendios',
      file:'actualizar-rayos-manual.yml',
      inputs:{source_urls:'https://prevencionincendiosgva.es/Meteorologia/GetRayos24hKML',
              allow_empty:'false'}}
  };
  const op=operations[new URL(request.url).pathname];
  if(!op)return respond(404,{ok:false,message:'Operación desconocida'});
  const kv=env.AVAMET_RATE_LIMIT,token=env.METVLC_GITHUB_TOKEN;
  if(!kv||!token)return respond(503,{ok:false,message:'Servicio sin configurar'});
  const cooldownSeconds=1800,dailyLimit=12,now=Date.now();
  const day=new Date(now).toISOString().slice(0,10);
  const lastKey='metvlc:dispatch:'+op.name+':last';
  const dayKey='metvlc:dispatch:'+op.name+':day:'+day;
  try {
    const [last,dayCount]=await Promise.all([kv.get(lastKey),kv.get(dayKey)]);
    const ms=Number(last||0),elapsed=now-ms;
    if(ms&&elapsed<cooldownSeconds*1000){
      const seconds=Math.ceil((cooldownSeconds*1000-elapsed)/1000);
      return respond(429,{ok:false,message:'Actualización reciente',retry_after_seconds:seconds},
        {'Retry-After':String(seconds)});
    }
    const count=Math.max(0,Number(dayCount)||0);
    if(count>=dailyLimit)return respond(429,{ok:false,message:'Límite diario alcanzado'});
    await Promise.all([
      kv.put(lastKey,String(now),{expirationTtl:cooldownSeconds+60}),
      kv.put(dayKey,String(count+1),{expirationTtl:172800})
    ]);
    const url='https://api.github.com/repos/meteoincendiosvalencia-dot/'+op.repo+
      '/actions/workflows/'+op.file+'/dispatches';
    let github;
    try {
      github=await fetch(url,{
        method:'POST',
        headers:{
          Accept:'application/vnd.github+json',
          Authorization:'Bearer '+token,
          'Content-Type':'application/json',
          'X-GitHub-Api-Version':'2022-11-28',
          'User-Agent':'MetVlc-Forestal-Updates'
        },
        body:JSON.stringify({ref:'main',...(op.inputs?{inputs:op.inputs}:{})})
      });
    } catch(_error){
      return respond(502,{ok:false,message:'GitHub no está disponible'});
    }
    if(!github.ok)return respond(502,{ok:false,message:'GitHub ha rechazado la petición',upstream_status:github.status});
    return respond(202,{ok:true,status:'solicitada',product:op.name,
      message:'Solicitud enviada. Los datos se publicarán si la captura finaliza correctamente.',
      cooldown_seconds:cooldownSeconds});
  }catch(_error){
    return respond(503,{ok:false,message:'Protección de uso temporalmente no disponible'});
  }
}
