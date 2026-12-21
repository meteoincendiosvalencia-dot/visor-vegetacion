/* DPV observado en estaciones de Valencia.
   Calculado a partir de temperatura y humedad relativa de la última
   captura AVAMET publicada. No interpola, no prevé y no ejecuta crons. */
(()=>{
 'use strict';
 const dpvRadio=document.getElementById('dpv');
 const dpvControls=document.getElementById('dpv-controls');
 const dpvRefresh=document.getElementById('dpv-reload');
 const bands=[
  {max:.5,label:'Menos de 0,5 kPa',color:'#397fc1'},
  {max:1,label:'0,5–1,0 kPa',color:'#65b99c'},
  {max:1.5,label:'1,0–1,5 kPa',color:'#e2cc58'},
  {max:2,label:'1,5–2,0 kPa',color:'#e99a37'},
  {max:3,label:'2,0–3,0 kPa',color:'#d65339'},
  {max:Infinity,label:'3,0 kPa o más',color:'#852c49'}
 ];
 let layer=null,serial=0;
 function calc(temp,rh){
  if(typeof temp!=='number'||typeof rh!=='number'||
     !Number.isFinite(temp)||!Number.isFinite(rh)||
     temp< -40||temp>55||rh<0||rh>100)return null;
  const es=0.6108*Math.exp(17.27*temp/(temp+237.3));
  return Math.max(0,es*(1-rh/100));
 }
 function color(value){return bands.find(b=>value<b.max)?.color||bands[bands.length-1].color;}
 function captured(snapshot){
  const date=new Date(snapshot.captured_at||'');
  return Number.isFinite(date.getTime())?
   date.toLocaleString('es-ES',{timeZone:'Europe/Madrid',dateStyle:'short',timeStyle:'short'}):
   'sin fecha';
 }
 function stale(snapshot){
  const time=Date.parse(snapshot.captured_at||'');
  return !Number.isFinite(time)||Date.now()-time>2*3600*1000;
 }
 function note(parent,message){
  const el=document.createElement('small');el.textContent=message;
  parent.append(el);return el;
 }
 function popup(feature,snapshot){
  const props=feature.properties||{};
  const row=snapshot.stations[props.codigo];
  const value=calc(row.temperatura_c,row.humedad_pct);
  const wrap=document.createElement('div');wrap.className='dpv-popup';
  const heading=document.createElement('h3');
  heading.textContent=props.nombre||'Estación AVAMET';wrap.append(heading);
  const metric=document.createElement('p');
  const strong=document.createElement('strong');
  strong.textContent='DPV: '+value.toLocaleString('es-ES',{
   minimumFractionDigits:2,maximumFractionDigits:2
  })+' kPa';
  metric.append(strong);wrap.append(metric);
  const t=document.createElement('p');
  t.textContent='Temperatura: '+row.temperatura_c.toLocaleString('es-ES',{maximumFractionDigits:1})+' °C';wrap.append(t);
  const h=document.createElement('p');
  h.textContent='Humedad relativa: '+row.humedad_pct.toLocaleString('es-ES',{maximumFractionDigits:1})+' %';wrap.append(h);
  note(wrap,'Fuente: AVAMET · captura: '+captured(snapshot)+'. La captura no equivale necesariamente a la hora de observación.');
  if(Number.isFinite(row.age_minutes))note(wrap,'Antigüedad aproximada de la observación al capturar: '+row.age_minutes+' min.');
  if(stale(snapshot))note(wrap,'Datos antiguos: no interpretar como observaciones meteorológicas actuales.');
  const link=document.createElement('a');
  link.href='https://www.avamet.org/mxo_i.php?id='+encodeURIComponent(props.codigo||'');
  link.target='_blank';link.rel='noopener noreferrer';
  link.textContent='Consultar estación en AVAMET';wrap.append(link);
  return wrap;
 }
 function renderLegend(snapshot,count){
  legend.replaceChildren();
  const intro=document.createElement('p');intro.className='legend-expl';
  intro.textContent='DPV: demanda evaporativa atmosférica calculada con temperatura y humedad (FAO-56). No es una medición directa de humedad del combustible.';
  legend.append(intro);
  const source=document.createElement('p');source.className='legend-expl';
  source.textContent='Fuente: AVAMET · '+count+' estaciones · captura '+captured(snapshot)+(stale(snapshot)?' · DATOS ANTIGUOS':'');
  legend.append(source);
  for(const band of bands){
   const el=document.createElement('div');el.className='legend-row';
   const sw=document.createElement('i');sw.style.background=band.color;
   const txt=document.createElement('span');txt.textContent=band.label;
   el.append(sw,txt);legend.append(el);
  }
  const disclaimer=document.createElement('p');disclaimer.className='legend-expl';
  disclaimer.textContent='Clases visuales, no umbrales oficiales de peligro. Valores puntuales, sin interpolación espacial ni previsión AROME.';
  legend.append(disclaimer);
 }
 function cleanup(){
  ++serial;
  dpvControls.classList.remove('active');
  if(layer){map.removeLayer(layer);layer=null;}
  avametSwitch.disabled=false;
  if(avametSwitch.checked){
   if(stationLayer && !map.hasLayer(stationLayer))stationLayer.addTo(map);
   else if(!stationLayer)toggleAvamet(true);
  }
 }
 async function view(){
  const id=++serial;
  currentTheme='dpv';
  dpvControls.classList.add('active');
  stationLoadSeq++;
  avametSwitch.disabled=true;
  if(stationLayer && map.hasLayer(stationLayer))map.removeLayer(stationLayer);
  if(layer){map.removeLayer(layer);layer=null;}
  map.closePopup();
  clearOwn();
  if(wms){map.removeLayer(wms);wms=null;}
  if(indexOverlay){map.removeLayer(indexOverlay);indexOverlay=null;}
  tell('DPV: cargando datos publicados de AVAMET…');
  try{
   const [geo,response]=await Promise.all([
    getStationCatalog(),
    fetch(avametJsonPath+'?v='+Date.now(),{cache:'no-store'})
   ]);
   if(!response.ok)throw Error('No existe una captura AVAMET publicada');
   const snapshot=await response.json();
   if(!validStationSnapshot(snapshot))throw Error('Captura AVAMET no válida');
   if(id!==serial||currentTheme!=='dpv')return;
   const features=geo.features.filter(f=>{
    const row=snapshot.stations[f.properties?.codigo];
    return !!row&&calc(row.temperatura_c,row.humedad_pct)!==null;
   });
   layer=L.geoJSON({type:'FeatureCollection',features},{
    pointToLayer:(feature,ll)=>{
     const row=snapshot.stations[feature.properties.codigo];
     return L.circleMarker(ll,{radius:7,weight:1.3,color:'#253a42',
      fillColor:color(calc(row.temperatura_c,row.humedad_pct)),
      fillOpacity:opacity,bubblingMouseEvents:false});
    },
    onEachFeature:(feature,marker)=>marker.on('click',ev=>{
     if(ev.originalEvent)L.DomEvent.stopPropagation(ev.originalEvent);
     marker.bindPopup(popup(feature,snapshot),{maxWidth:310}).openPopup();
    })
   }).addTo(map);
   renderLegend(snapshot,features.length);
   document.dispatchEvent(new CustomEvent('metvlc:publication',{detail:{type:'avamet',capturedAt:snapshot.captured_at}}));
   tell('DPV: '+features.length+' estaciones con temperatura y humedad · captura '+captured(snapshot)+
    (stale(snapshot)?' · ATENCIÓN: datos antiguos':'')+'. Pulsa una estación para consultar el valor.');
  }catch(error){
   if(id!==serial||currentTheme!=='dpv')return;
   legend.replaceChildren();
   tell('DPV no disponible: '+error.message);
  }
 }
 document.querySelectorAll('input[name="theme"]').forEach(radio=>{
  radio.addEventListener('change',()=>{
   if(!radio.checked)return;
   if(radio===dpvRadio)view();
   else if(dpvControls.classList.contains('active'))cleanup();
  });
 });
 dpvRefresh.addEventListener('click',()=>{if(dpvRadio.checked)view();});
 document.getElementById('opacity').addEventListener('input',()=>{
  if(layer)layer.eachLayer(item=>{if(item.setStyle)item.setStyle({fillOpacity:opacity});});
 });
})();
