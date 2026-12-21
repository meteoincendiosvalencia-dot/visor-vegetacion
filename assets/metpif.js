/* Captura centralizada SIGIF: leer únicamente el JSON publicado, nunca el WFS desde el mapa. */
(()=>{
 'use strict';
 const url='https://raw.githubusercontent.com/meteoincendiosvalencia-dot/visor-vegetacion/main/assets/metpif/observaciones.json';
 const el=id=>document.getElementById(id);
 const checkbox=el('metpif'), controls=el('metpif-controls'), status=el('metpif-info'), variable=el('metpif-variable'), reload=el('metpif-reload');
 let inFlight=null,snapshot=null,layer=null,serial=0;
 const metrics=[['temperatura_c','Temperatura','°C'],['temperatura_min_c','T. mínima','°C'],['temperatura_max_c','T. máxima','°C'],['humedad_pct','Humedad relativa','%'],['viento_kmh','Viento','km/h'],['direccion_viento_deg','Dirección del viento','°'],['racha_max_kmh','Racha máxima','km/h'],['precipitacion_dia_mm','Precipitación del día','mm'],['presion_hpa','Presión','hPa'],['dpv_kpa','DPV','kPa']];
 function recent(row){
  const age=(Date.now()-Date.parse(row?.measured_at_utc||''))/60000;
  return row?.quality==='recent'&&Number.isFinite(age)&&age>=-5&&age<=90;
 }
 function formatDate(s){const date=new Date(s||'');return Number.isFinite(date.getTime())?date.toLocaleString('es-ES',{timeZone:'Europe/Madrid',dateStyle:'short',timeStyle:'short'}):'sin fecha';}
 function num(v,d=1){return typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('es-ES',{maximumFractionDigits:d}):'—';}
 function validate(s){
  if(!s||s.version!==1||s.status!=='published'||!Number.isFinite(Date.parse(s.captured_at))||!Array.isArray(s.catalog)||!s.stations||typeof s.stations!=='object')throw Error('Captura SIGIF no válida');
  const ids=new Set();
  for(const a of s.catalog){
   if(!a||typeof a.id!=='string'||!/^\d+$/.test(a.id)||ids.has(a.id)||!Array.isArray(a.coordinates)||a.coordinates.length!==2||!a.coordinates.every(Number.isFinite)||a.coordinates[0]<-2.5||a.coordinates[0]>1.8||a.coordinates[1]<37||a.coordinates[1]>41.5||!s.stations[a.id])throw Error('Catálogo SIGIF no válido');
   ids.add(a.id);
  }
  return s;
 }
 function featureCollection(s){return {type:'FeatureCollection',features:s.catalog.map(a=>({type:'Feature',geometry:{type:'Point',coordinates:a.coordinates},properties:{codigo:a.id,nombre:a.name,station_url:a.station_url}}))};}
 async function load(){
  if(inFlight)return inFlight;
  inFlight=(async()=>{
   try{
    const r=await fetch(url+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('Captura no disponible (HTTP '+r.status+')');
    const data=validate(await r.json());
    document.dispatchEvent(new CustomEvent('metvlc:publication',{detail:{type:'metpif',capturedAt:data.captured_at}}));
    return data;
   }finally{inFlight=null;}
  })();
  return inFlight;
 }
 function add(parent,tag,text){const n=document.createElement(tag);n.textContent=text;parent.append(n);return n;}
 function popup(station,row,s){
  const wrap=document.createElement('div');wrap.className='metpif-station';
  add(wrap,'h3',station.name||'Estación SIGIF');
  add(wrap,'small',[station.municipality,station.province,station.altitude_m===null?null:num(station.altitude_m,0)+' m'].filter(Boolean).join(' · '));
  add(wrap,'small','Observación: '+formatDate(row.measured_at_utc));
  if(!recent(row))add(wrap,'p',row.quality==='no_data'?'Sin observaciones disponibles.':'Lectura antigua o fecha no verificada; no utilizar como dato actual.');
  for(const [k,name,unit] of metrics){const v=num(row[k],k==='dpv_kpa'?2:1);add(wrap,'p',name+': '+v+(v==='—'?'':' '+unit));}
  add(wrap,'small','Captura: '+formatDate(s.captured_at)+' · SIGIF / ICV · CC BY 4.0');
  if(/^\d+$/.test(station.id)){const a=add(wrap,'a','Ficha oficial de la estación');a.href='https://meteo.prevencionincendiosgva.es/DatosEstacion/Detalle/'+station.id;a.target='_blank';a.rel='noopener noreferrer';}
  return wrap;
 }
 function clear(){if(layer){map.removeLayer(layer);layer=null;}}
 function render(){
  clear();if(!checkbox.checked||checkbox.disabled||!snapshot)return;
  const key=variable.value;
  const current=snapshot.catalog.filter(a=>recent(snapshot.stations[a.id])).length;
  status.textContent=current+'/'+snapshot.catalog.length+' estaciones con fecha reciente · Captura '+formatDate(snapshot.captured_at)+'. «—»: sin dato reciente.';
  layer=L.layerGroup();
  for(const station of snapshot.catalog){
   const row=snapshot.stations[station.id],v=recent(row)?num(row[key]):'—';
   const cls='metpif-number'+(v==='—'?' missing':'');
   const icon=L.divIcon({className:cls,html:v,iconSize:[48,18],iconAnchor:[24,9],popupAnchor:[0,-9]});
   const marker=L.marker([station.coordinates[1],station.coordinates[0]],{icon,title:station.name,zIndexOffset:1000,riseOnHover:true,bubblingMouseEvents:false});
   marker.bindPopup(()=>popup(station,row,snapshot),{maxWidth:300});layer.addLayer(marker);
  }
  layer.addTo(map);
 }
 async function refresh(){
  const n=++serial;reload.disabled=true;status.textContent='Cargando captura SIGIF…';
  try{const s=await load();if(n!==serial)return;snapshot=s;render();}
  catch(e){if(n===serial)status.textContent=e.message+(snapshot?' · Se conserva la última captura.':'');}
  finally{if(n===serial)reload.disabled=false;}
 }
 function toggle(){controls.classList.toggle('active',checkbox.checked);if(!checkbox.checked){++serial;reload.disabled=false;clear();return;}if(snapshot)render();else refresh();}
 function suspend(){checkbox.disabled=true;clear();}
 function resume(){checkbox.disabled=false;if(checkbox.checked){if(snapshot)render();else refresh();}}
 checkbox.addEventListener('change',toggle);reload.addEventListener('click',refresh);variable.addEventListener('change',render);
 window.MetPif={load,recent,featureCollection,formatDate,suspend,resume};
})();
