/* Actualización pública bajo demanda: no contiene tokens ni crea tareas periódicas.
   Sólo se consulta al Worker cuando se pulsa el botón expresamente. */
(()=>{
 'use strict';
 const WORKER='https://metvlc-avamet-update.miguegolas.workers.dev';
 const operations=[
  {id:'public-update-avamet',statusId:'public-update-avamet-status',type:'avamet'},
  {id:'public-update-viirs',statusId:'public-update-viirs-status',type:'viirs'}
 ];
 for(const op of operations){
  const button=document.getElementById(op.id);
  const info=document.getElementById(op.statusId);
  if(!button||!info)continue;
  button.addEventListener('click',async()=>{
   if(button.disabled)return;
   button.disabled=true;
   info.hidden=false;
   info.textContent='Enviando solicitud de actualización…';
   try{
    const response=await fetch(WORKER+'/api/update/'+op.type,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:'{}',
      cache:'no-store'
    });
    let payload={};
    try{payload=await response.json();}catch(_error){/* Respuesta desconocida */ }
    if(response.status===202 && payload.ok===true){
     info.textContent='Solicitud aceptada. Los nuevos datos aparecerán cuando termine la captura. No se actualizarán periódicamente.';
    }else if(response.status===429){
     const seconds=Number(payload.retry_after_seconds);
     info.textContent=Number.isFinite(seconds)&&seconds>0
      ?'Actualización reciente. Inténtalo en '+Math.ceil(seconds/60)+' min.'
      :'Límite de actualizaciones alcanzado. Inténtalo más tarde.';
    }else if(response.status===404||response.status===405){
     info.textContent='Falta activar esta función en el Worker de Cloudflare.';
    }else if(response.status===403){
     info.textContent='El Worker no admite el origen de este visor. Revisa su configuración.';
    }else{
     info.textContent=typeof payload.message==='string' && payload.message.length<160
       ?payload.message:'No se pudo iniciar la actualización ('+response.status+').';
    }
   }catch(_error){
    info.textContent='No hay conexión con el servicio de actualización. Comprueba Cloudflare y vuelve a intentarlo.';
   }finally{
    button.disabled=false;
   }
  });
 }
})();
