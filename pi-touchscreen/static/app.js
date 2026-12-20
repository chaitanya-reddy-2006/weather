"use strict";
const $=id=>document.getElementById(id);
const put=(id,value)=>{$(id).textContent=value};
const valid=x=>typeof x==="number"&&Number.isFinite(x);
const fmt=(x,unit="",digits=1)=>valid(x)?x.toFixed(digits)+unit:"—";
const date=t=>valid(t)?new Date(t*1000).toLocaleString([], {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}):"—";
const UNITS={temperature:"°C",humidity:"%",pressure:" hPa",air_quality:"",wind_speed:"",rainfall:" mm",uv_index:""};
let current=null,active="home",forecast=null;
function clock(){put("clock",new Date().toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"}))}
clock();setInterval(clock,1000);
function chart(canvas, series, unit){
  if(!canvas.clientWidth)return;
  const w=canvas.clientWidth,h=canvas.clientHeight,r=devicePixelRatio||1;
  canvas.width=w*r;canvas.height=h*r;
  const c=canvas.getContext("2d");c.scale(r,r);
  const pad={l:42,r:10,t:8,b:20};
  const pts=series.flatMap(s=>s.points).filter(p=>valid(p.t)&&valid(p.v));
  c.clearRect(0,0,w,h);c.font="11px system-ui";c.fillStyle="#a6b9cc";
  if(!pts.length){c.fillText("No valid samples yet",12,h/2);return}
  let xmin=Math.min(...pts.map(p=>p.t)),xmax=Math.max(...pts.map(p=>p.t));
  let ymin=Math.min(...pts.map(p=>p.v)),ymax=Math.max(...pts.map(p=>p.v));
  if(xmin===xmax){xmin-=1800;xmax+=1800}if(ymin===ymax){ymin-=1;ymax+=1}
  const ypad=(ymax-ymin)*.08;ymin-=ypad;ymax+=ypad;
  const X=t=>pad.l+(t-xmin)/(xmax-xmin)*(w-pad.l-pad.r);
  const Y=v=>pad.t+(ymax-v)/(ymax-ymin)*(h-pad.t-pad.b);
  for(let i=0;i<3;i++){const y=ymin+i*(ymax-ymin)/2;c.strokeStyle="#29425b";c.beginPath();c.moveTo(pad.l,Y(y));c.lineTo(w-pad.r,Y(y));c.stroke();c.fillText(y.toFixed(1),0,Y(y)+3)}
  c.fillText(unit,0,10);
  c.fillText(date(xmin),pad.l,h-2);c.textAlign="right";c.fillText(date(xmax),w-pad.r,h-2);c.textAlign="left";
  for(const s of series){c.strokeStyle=s.color;c.fillStyle=s.color;c.lineWidth=2;c.setLineDash(s.dash||[]);c.beginPath();let prev=null;
    for(const p of s.points){if(!valid(p.v)){prev=null;continue}if(!prev||(s.maxGap&&p.t-prev.t>s.maxGap))c.moveTo(X(p.t),Y(p.v));else c.lineTo(X(p.t),Y(p.v));prev=p}c.stroke();c.setLineDash([]);
    if(s.points.length<8)for(const p of s.points.filter(p=>valid(p.v))){c.beginPath();c.arc(X(p.t),Y(p.v),3,0,2*Math.PI);c.fill()}
  }
}
function renderHome(){
  if(!current)return;
  const l=current.local.latest||{},a=current.weather.current||{};
  put("station",current.station);put("latest-time",l.t?"Sensor update "+date(l.t):"Waiting for readings");
  put("sensor-status",current.sensor_stale?"Sensors stale / offline":"Sensors live");
  $("sensor-status").className="status "+(current.sensor_stale?"bad":"good");
  for(const [id,r] of [["local",l],["api",a]]){
    put(id+"-temp",fmt(r.temperature,"°C"));put(id+"-humidity",fmt(r.humidity,"%"));put(id+"-pressure",fmt(r.pressure," hPa"));
  }
  put("local-error",current.local.error||(current.sensor_stale?"Last reading is stale. Check logger.":""));
  put("api-error",current.weather.error?"API: "+current.weather.error:(current.weather_stale?"Cached data is stale":"Model update "+date(a.t)));
  put("air",fmt(l.air_quality));put("wind",fmt(l.wind_speed));put("rain",fmt(l.rainfall," mm"));put("uv",fmt(l.uv_index));
  chart($("home-chart"),[{points:current.local.history.slice(-24).map(p=>({t:p.t,v:p.temperature})),color:"#8bd2ff",maxGap:3600}],"°C");
  put("model-state",current.model_ready?"Trained model available":"Model not trained yet");
  $("run").disabled=!current.model_ready||$("run").dataset.running==="1";
}
function renderAnalysis(){if(!current)return;const k=$("metric").value,pts=current.local.history.map(p=>({t:p.t,v:p[k]})),v=pts.filter(p=>valid(p.v)).map(p=>p.v),u=UNITS[k];
  put("min",v.length?fmt(Math.min(...v),u):"—");put("avg",v.length?fmt(v.reduce((s,x)=>s+x,0)/v.length,u):"—");put("max",v.length?fmt(Math.max(...v),u):"—");put("count",String(v.length));chart($("analysis-chart"),[{points:pts,color:"#8bd2ff",maxGap:3600}],u);
}
function renderForecast(){if(!forecast)return;
  const root=$("predictions");root.replaceChildren();
  for(const p of forecast.predictions){const el=document.createElement("article");el.className="forecast-card";
    const title=document.createElement("b");title.textContent=p.hours+"h horizon";const val=document.createElement("strong");val.textContent=fmt(p.values.temperature,"°C");el.append(title,val);
    for(const line of [date(p.t)+" hourly mean", "Humidity: "+fmt(p.values.humidity,"%"),"Pressure: "+fmt(p.values.pressure," hPa"),"Open-Meteo: "+fmt(p.open_meteo?.temperature,"°C")]){const item=document.createElement("p");item.textContent=line;el.append(item)}root.append(el)
  }
  const ev=$("evaluation");ev.replaceChildren();
  for(const [h,values] of Object.entries(forecast.metadata.metrics)){const p=document.createElement("p"),m=values.temperature;p.textContent=h+"h: LSTM "+fmt(m.mae,"°C")+" · persistence "+fmt(m.baseline_mae,"°C");ev.append(p)}
  chart($("forecast-chart"),[{points:forecast.predictions.map(p=>({t:p.t,v:p.values.temperature})),color:"#8bd2ff"},
    {points:forecast.predictions.map(p=>({t:p.t,v:p.open_meteo?.temperature})),color:"#5bd8b8",dash:[5,4]}],"°C");
}
async function refresh(){try{const r=await fetch("/api/snapshot",{cache:"no-store"});if(!r.ok)throw Error("Backend offline");current=await r.json();renderHome();if(active==="analysis")renderAnalysis()}catch(e){put("sensor-status","Backend offline");$("sensor-status").className="status bad";put("local-error",e.message)}}
document.querySelectorAll("nav button").forEach(button=>button.addEventListener("click",()=>{active=button.dataset.page;document.querySelectorAll(".page").forEach(p=>p.classList.toggle("hidden",p.id!==active));document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("active",b===button));if(active==="home")renderHome();if(active==="analysis")renderAnalysis();if(active==="prediction")renderForecast();window.scrollTo(0,0)}));
$("metric").addEventListener("change",renderAnalysis);
$("run").addEventListener("click",async()=>{$("run").disabled=true;$("run").dataset.running="1";put("forecast-message","Running LSTM model…");$("forecast-result").classList.add("hidden");try{const response=await fetch("/api/predict",{method:"POST"});const data=await response.json();if(!response.ok)throw Error(data.error||"Prediction failed");forecast=data;$("forecast-result").classList.remove("hidden");put("forecast-message","Based on completed hourly history through "+date(data.based_on+3600)+". "+(data.api_error?"Open-Meteo comparison may be unavailable or cached.":""));renderForecast()}catch(e){forecast=null;put("forecast-message",e.message)}finally{$("run").dataset.running="0";$("run").disabled=!current?.model_ready}});
window.addEventListener("resize",()=>{if(active==="home")renderHome();else if(active==="analysis")renderAnalysis();else renderForecast()});
refresh();setInterval(refresh,5000);
