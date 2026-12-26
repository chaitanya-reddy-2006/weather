"use strict";
const $=id=>document.getElementById(id);
const put=(id,v)=>{$(id).textContent=v};
const valid=v=>typeof v==="number"&&Number.isFinite(v);
const fmt=(v,unit="",dp=1)=>valid(v)?v.toFixed(dp)+unit:"—";
const localDate=t=>valid(t)?new Date(t*1000).toLocaleString([],{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}):"—";
const dayText=s=>new Date(s+"T12:00:00").toLocaleDateString([],{month:"short",day:"numeric"});
const dayNum=s=>Date.parse(s+"T00:00:00Z")/1000;
const unit={temperature:"°C",humidity:"%",pressure:" hPa",wind_speed:" km/h",rainfall:" mm",air_quality:"",uv_index:""};
let current=null,page="home",forecast=null,forecastError="",source="api",logger=null,loggerFirst=true,loggerBusy=false,forecastBusy=false,trainBusy=false,portSignature="";
function clock(){put("clock",new Date().toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"}));put("date",new Date().toLocaleDateString([],{weekday:"short",day:"numeric",month:"short"}))}
clock();setInterval(clock,1000);
async function request(path,body){const res=await fetch(path,body===undefined?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const data=await res.json();if(!res.ok)throw Error(data.error||"Request failed");return data}
function status(id,text,good){put(id,text);$(id).className="status "+(good?"good":"bad")}
function weatherIcon(code){if(!valid(code))return "☁";if(code===0)return "☀";if(code<=2)return "⛅";if(code===3)return "☁";if(code<=48)return "≋";if(code>=95)return "ϟ";return (code>=71&&code<=77)||code===85||code===86?"❄":"☂"}
function weatherDescription(code){if(!valid(code))return "No data";if(code===0)return "Clear";if(code===1)return "Mostly clear";if(code===2)return "Partly cloudy";if(code===3)return "Overcast";if(code<=48)return "Fog";if(code<=57)return "Drizzle";if(code<=67)return "Rain";if(code<=77)return "Snow";if(code<=82)return "Showers";if(code<=86)return "Snow showers";return "Thunderstorm"}
function stationName(name){return !name||["WeatherCast station","WeatherCast","WeatherCast AI"].includes(name)?"Local weather station":name}
function chart(canvas,series,units,formatter=localDate){
 if(!canvas.clientWidth)return;
 const w=canvas.clientWidth,h=canvas.clientHeight,r=window.devicePixelRatio||1;
 canvas.width=w*r;canvas.height=h*r;
 const c=canvas.getContext("2d");c.scale(r,r);c.clearRect(0,0,w,h);
 const pad={l:47,r:12,t:12,b:22},points=series.flatMap(s=>s.points).filter(p=>valid(p.t)&&valid(p.v));
 c.font="10px system-ui";c.fillStyle="#adbed3";
 if(!points.length){c.textAlign="center";c.fillText("Waiting for valid measurements",w/2,h/2);return}
 let xmin=Math.min(...points.map(p=>p.t)),xmax=Math.max(...points.map(p=>p.t));
 let ymin=Math.min(...points.map(p=>p.v)),ymax=Math.max(...points.map(p=>p.v));
 if(xmin===xmax){xmin-=1800;xmax+=1800}if(ymin===ymax){ymin-=1;ymax+=1}
 const extra=(ymax-ymin)*.12;ymin-=extra;ymax+=extra;
 const X=t=>pad.l+(t-xmin)/(xmax-xmin)*(w-pad.l-pad.r);
 const Y=v=>pad.t+(ymax-v)/(ymax-ymin)*(h-pad.t-pad.b);
 c.textAlign="right";
 for(let i=0;i<3;i++){
   const y=ymin+i*(ymax-ymin)/2;c.strokeStyle="#2b435e";c.lineWidth=1;c.beginPath();c.moveTo(pad.l,Y(y));c.lineTo(w-pad.r,Y(y));c.stroke();
   c.fillStyle="#a9bbd0";c.fillText(y.toFixed(1),pad.l-5,Y(y)+3)
 }
 c.textAlign="left";c.fillText(units.trim(),2,9);
 c.fillText(formatter(xmin),pad.l,h-3);c.textAlign="right";c.fillText(formatter(xmax),w-pad.r,h-3);c.textAlign="left";
 for(const s of series){
   const groups=[];let group=[];
   for(const p of s.points){
     if(!valid(p.t)||!valid(p.v)){if(group.length)groups.push(group);group=[];continue}
     if(group.length&&s.maxGap&&p.t-group[group.length-1].t>s.maxGap){groups.push(group);group=[]}
     group.push(p)
   }
   if(group.length)groups.push(group);
   c.strokeStyle=s.color;c.lineWidth=2.2;c.lineCap="round";c.lineJoin="round";
   for(const group of groups){
     if(series.length===1&&group.length>1){
       const grad=c.createLinearGradient(0,pad.t,0,h-pad.b);grad.addColorStop(0,s.color+"35");grad.addColorStop(1,s.color+"03");
       c.fillStyle=grad;c.beginPath();c.moveTo(X(group[0].t),h-pad.b);for(const p of group)c.lineTo(X(p.t),Y(p.v));c.lineTo(X(group[group.length-1].t),h-pad.b);c.closePath();c.fill()
     }
     c.setLineDash(s.dash||[]);c.beginPath();group.forEach((p,i)=>i?c.lineTo(X(p.t),Y(p.v)):c.moveTo(X(p.t),Y(p.v)));c.stroke();c.setLineDash([]);
     if(group.length===1||s.points.length<=10){c.fillStyle=s.color;for(const p of group){c.beginPath();c.arc(X(p.t),Y(p.v),2.8,0,2*Math.PI);c.fill()}}
   }
 }
}
function renderHome(){
 if(!current)return;const l=current.local.latest||{},a=current.weather.current||{},p=current.location||{};
 put("station",stationName(current.station));put("location-name",p.latitude!=null?p.name:"Select place");put("api-location",p.latitude!=null?p.name:"Choose an Open-Meteo location");
 status("sensor-status",current.sensor_stale?"Sensor readings stale":"Sensors live",!current.sensor_stale);put("latest-time",l.t?"Updated "+localDate(l.t):"Waiting for readings");
 for(const [prefix,r] of [["local",l],["api",a]]){put(prefix+"-temp",fmt(r.temperature,"°C"));put(prefix+"-humidity",fmt(r.humidity,"%"));put(prefix+"-pressure",fmt(r.pressure," hPa"))}
 put("weather-symbol",weatherIcon(a.weather_code));put("weather-description",weatherDescription(a.weather_code));put("api-state",!current.weather.current?"Open-Meteo · offline":current.weather_stale?"Open-Meteo · cached":"Open-Meteo · live");put("local-error",current.local.error||(current.sensor_stale?"Check Mega logger":""));put("api-error",current.weather.error||(current.weather_stale?"Cached model data":"Model update "+localDate(a.t)));
 put("air",fmt(l.air_quality));put("wind",fmt(l.wind_speed," km/h"));put("rain",fmt(l.rainfall," mm"));put("uv",fmt(l.uv_index));
 chart($("home-chart"),[{points:current.local.history.slice(-24).map(r=>({t:r.t,v:r.temperature})),color:"#90e5cc",maxGap:3600}],"°C");
}
function renderAnalysis(){if(!current)return;const k=$("metric").value,p=current.local.history.map(r=>({t:r.t,v:r[k]})),v=p.filter(r=>valid(r.v)).map(r=>r.v),u=unit[k];put("min",v.length?fmt(Math.min(...v),u):"—");put("avg",v.length?fmt(v.reduce((a,b)=>a+b,0)/v.length,u):"—");put("max",v.length?fmt(Math.max(...v),u):"—");put("count",String(v.length));chart($("analysis-chart"),[{points:p,color:"#90e5cc",maxGap:3600}],u)}
function setSource(s){source=s;for(const [id,active] of [["api-tab",s==="api"],["model-tab",s==="model"]]){$(id).classList.toggle("selected",active);$(id).setAttribute("aria-pressed",String(active))}renderForecast()}
function renderForecast(){
 if(!current)return;const loc=current.location?.name||"No place selected",t=current.training||{};
 put("forecast-location",source==="api"?"Open-Meteo · "+loc:"Local station · "+stationName(current.station));
 $("train").disabled=t.running||trainBusy;$("train").textContent=t.running?"Training…":"Train LSTM";
 $("run").disabled=!current.model_ready||forecastBusy||t.running;$("run").textContent=forecastBusy?"Running…":"Run LSTM";
 const model=source==="model",root=$("predictions"),field=$("forecast-metric").value,fieldName=$("forecast-metric").selectedOptions[0].textContent;root.replaceChildren();
 const comparable=["temperature","humidity","pressure","wind_speed","uv_index"].includes(field);
 put("rain-header",model?"Rain mean":"Precip. total");
 put("forecast-heading",model?"Daily LSTM "+fieldName.toLowerCase():"Daily "+fieldName.toLowerCase());
 const label=field==="uv_index"?"daily peak":field==="rainfall"?(model?"sensor mean":"daily total"):field==="air_quality"?"raw sensor value":"daily mean";
 put("forecast-legend",model?(comparable?"Local LSTM · API "+loc:"Local LSTM · "+label):"Open-Meteo · "+label);
 put("forecast-units",model?"Swipe for all fields. Rain is the mean recorded mm reading, not a daily total; air quality is the raw sensor scale. UV is peak hourly mean. Status is derived by rules.":"Swipe for all fields. Rain is daily precipitation total, wind is daily mean, UV is daily maximum. Air quality is not supplied by this weather endpoint.");
 if(!forecastBusy){
   const modelMessage=t.running?t.message:forecastError||(forecast?("Based on station measurements through "+dayText(forecast.based_on)+". Remote API location is a separate forecast source."):t.message||"Train the LSTM after sufficient complete history.");
   put("forecast-message",model?modelMessage:(field==="air_quality"?"Air quality is not available from this weather API. Use local LSTM for the sensor's air-quality scale.":current.weather.error||(current.weather_stale?"Cached API forecast":"")));
 }
 const api=current.weather.daily||[],apiByDate=new Map(api.map(d=>[d.date,d]));
 const data=model?(forecast?.predictions||[]):api;
 for(const d of data){
   const tr=document.createElement("tr"),r=model?d.values:d;
   for(const v of [dayText(d.date),fmt(r.temperature,"°C"),fmt(r.humidity,"%"),fmt(r.pressure," hPa"),fmt(r.wind_speed," km/h"),fmt(r.rainfall," mm"),fmt(r.air_quality),fmt(r.uv_index),model?(r.weather_status||"—"):weatherDescription(r.weather_code)]){
     const td=document.createElement("td");td.textContent=v;tr.append(td);
   }
   root.append(tr);
 }
 if(!data.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=9;td.textContent=model?"No local LSTM forecast yet.":"No Open-Meteo forecast yet. Search for a place.";tr.append(td);root.append(tr)}
 const points=data.map(d=>({t:dayNum(d.date),v:(model?d.values:d)[field]})),series=[{points,color:model?"#90e5cc":"#8bc5ff"}];
 if(model&&forecast&&comparable)series.push({points:data.map(d=>({t:dayNum(d.date),v:apiByDate.get(d.date)?.[field]})),color:"#8bc5ff",dash:[4,3]});
 chart($("forecast-chart"),series,unit[field]||"",t=>dayText(new Date(t*1000).toISOString().slice(0,10)));
 if(model&&forecast){const m=forecast.metadata?.metrics?.["10"]?.[field];put("evaluation",m?"Day 10 "+fieldName.toLowerCase()+" holdout: MAE "+fmt(m.mae,unit[field])+" · RMSE "+fmt(m.rmse,unit[field])+" · persistence MAE "+fmt(m.baseline_mae,unit[field])+". Experimental model; selected city may differ from sensor station.":"No evaluation available for this metric.")}
 else put("evaluation",model?"All seven parameters need at least 18 valid hours per day, seven complete days for prediction and several months for training. Missing data is never fabricated.":"Source: Open-Meteo weather models. Forecasts can change.");

}
function renderLogger(){
 if(!logger)return;const p=$("serial-port"),signature=JSON.stringify(logger.ports),selected=p.value;
 if(portSignature!==signature||loggerFirst){p.replaceChildren();const empty=document.createElement("option");empty.value="";empty.textContent="Select USB serial port";p.append(empty);for(const x of logger.ports){const o=document.createElement("option");o.value=x.device;o.textContent=x.device+" · "+x.description;p.append(o)}p.value=logger.ports.some(x=>x.device===selected)?selected:logger.settings?.device||logger.device|| (logger.ports.length===1?logger.ports[0].device:"");portSignature=signature}
 if(loggerFirst){$("baud").value=String(logger.baud);loggerFirst=false}
 if(logger.enabled){p.value=logger.device;$("baud").value=String(logger.baud)}
 p.disabled=logger.enabled||loggerBusy;$("baud").disabled=logger.enabled||loggerBusy;$("logger-toggle").disabled=loggerBusy||(!logger.enabled&&!p.value);
 $("logger-toggle").textContent=logger.enabled?"Stop logging":"Start logging";
 status("logger-status",logger.connection,logger.connection==="Connected");put("rows-written",String(logger.rows_written));put("last-write",localDate(logger.last_write));put("last-raw",localDate(logger.last_raw));put("csv-path",logger.csv_path);
 put("logger-error",logger.error||logger.warning||(logger.enabled?(logger.rows_written?"Saving complete readings to local CSV.":"Check serial monitor. If characters are unreadable, stop and try a different baud rate."):"Close any other Arduino serial logger before starting."));
 const monitor=$("serial-raw");const raw=logger.raw.length?logger.raw.join("\n"):"Waiting for Arduino output…";if(monitor.textContent!==raw){monitor.textContent=raw;monitor.scrollTop=monitor.scrollHeight}
}
async function refresh(){try{current=await request("/api/snapshot");renderHome();if(page==="analysis")renderAnalysis();if(page==="prediction")renderForecast()}catch(e){status("sensor-status","Backend offline",false);put("local-error",e.message)}}
async function refreshLogger(){try{logger=await request("/api/logger");if(page==="logger")renderLogger()}catch(e){put("logger-error",e.message)}}
document.querySelectorAll("nav button").forEach(b=>b.addEventListener("click",()=>{if(page===b.dataset.page)return;page=b.dataset.page;document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!==page);document.querySelectorAll("nav button").forEach(x=>{x.classList.toggle("active",x===b);if(x===b)x.setAttribute("aria-current","page");else x.removeAttribute("aria-current")});window.scrollTo(0,0);if(page==="home")renderHome();if(page==="analysis")renderAnalysis();if(page==="prediction")renderForecast();if(page==="logger")refreshLogger()}));
$("forecast-metric").addEventListener("change",renderForecast);$("metric").addEventListener("change",renderAnalysis);$("api-tab").addEventListener("click",()=>setSource("api"));$("model-tab").addEventListener("click",()=>setSource("model"));
$("run").addEventListener("click",async()=>{forecastError="";forecastBusy=true;setSource("model");put("forecast-message","Running 10-day prediction…");try{forecast=await request("/api/predict",{});forecastBusy=false;renderForecast()}catch(e){forecastBusy=false;forecast=null;forecastError=e.message;renderForecast()}});
$("train").addEventListener("click",async()=>{forecastError="";forecast=null;trainBusy=true;setSource("model");put("forecast-message","Starting daily LSTM training…");try{await request("/api/train",{});await refresh()}catch(e){forecastError=e.message}finally{trainBusy=false;renderForecast()}});
$("serial-port").addEventListener("change",()=>{$("logger-toggle").disabled=!$("serial-port").value});$("logger-toggle").addEventListener("click",async()=>{if(!logger)return;loggerBusy=true;renderLogger();try{logger=await request("/api/logger",{enabled:!logger.enabled,device:$("serial-port").value,baud:Number($("baud").value)})}catch(e){put("logger-error",e.message);alert(e.message)}finally{loggerBusy=false;renderLogger()}});
$("location-button").addEventListener("click",()=>{$("place-dialog").showModal();$("place-query").focus()});$("close-place").addEventListener("click",()=>$("place-dialog").close());
$("place-form").addEventListener("submit",async e=>{e.preventDefault();const q=$("place-query").value.trim();put("place-message","Searching…");$("place-results").replaceChildren();try{const data=await request("/api/places?q="+encodeURIComponent(q));put("place-message",data.results.length?"Select the correct place.":"No matching places. Try a nearby city.");for(const v of data.results){const b=document.createElement("button");b.className="place-result";const group=document.createElement("div"),name=document.createElement("b"),desc=document.createElement("small"),arrow=document.createElement("span");name.textContent=v.name;desc.textContent=[v.admin1,v.country].filter(Boolean).join(", ");arrow.textContent="›";group.append(name,desc);b.append(group,arrow);b.addEventListener("click",async()=>{b.disabled=true;try{await request("/api/location",{id:v.id});$("place-dialog").close();await refresh()}catch(err){put("place-message",err.message);b.disabled=false}});$("place-results").append(b)}}catch(err){put("place-message",err.message)}});
window.addEventListener("resize",()=>{if(page==="home")renderHome();if(page==="analysis")renderAnalysis();if(page==="prediction")renderForecast()});
refresh();setInterval(refresh,5000);setInterval(()=>{if(page==="logger")refreshLogger()},1500);

$("exit-button").addEventListener("click",()=>{put("exit-message","");$("exit-dialog").showModal()});
for(const id of ["cancel-exit","stay-button"])$(id).addEventListener("click",()=>$("exit-dialog").close());
$("confirm-exit").addEventListener("click",async()=>{$("confirm-exit").disabled=true;put("exit-message","Closing Weather Forecasting…");try{await request("/api/exit-kiosk",{})}catch(e){put("exit-message",e.message)}finally{$("confirm-exit").disabled=false}});

$("touch-test").addEventListener("pointerdown",e=>put("touch-feedback","Browser detected: "+(e.pointerType||"unknown")+" input. If using a finger, touch should be reported."));
$("touch-test").addEventListener("click",()=>{if(!$("touch-feedback").textContent.startsWith("Browser detected:"))put("touch-feedback","Button activated (keyboard or compatibility input).")});
