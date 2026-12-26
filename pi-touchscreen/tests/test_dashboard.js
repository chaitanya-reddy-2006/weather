"use strict";
// Headless DOM contract + data binding smoke test; no browser or internet required.
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const html=fs.readFileSync(require("node:path").join(__dirname,"../static/index.html"),"utf8");
class Element {
 constructor(id=""){this.id=id;this.children=[];this.textContent="";this.value="";this.events={};this.dataset={};this.style={};this.classList={toggle(){}};this.clientWidth=400;this.clientHeight=140;this.selectedOptions=[{textContent:"Temperature"}]}
 addEventListener(event,callback){this.events[event]=callback}
 append(...values){this.children.push(...values)}
 replaceChildren(...values){this.children=values}
 setAttribute(){} removeAttribute(){}
 getContext(){return new Proxy({}, {get:(_,key)=>key==="createLinearGradient"?()=>({addColorStop(){}}):()=>{},set:()=>true})}
}
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,ids.length);
const elements=Object.fromEntries(ids.map(id=>[id,new Element(id)]));
elements.metric.value="temperature";elements["forecast-metric"].value="temperature";
const pages=["home","analysis","prediction","logger"].map(id=>elements[id]);
const nav=pages.map(p=>{const el=new Element();el.dataset.page=p.id;return el});
const current={station:"WeatherCast station",local:{latest:{t:1790000000,temperature:30.8,humidity:86,pressure:1007,air_quality:92,wind_speed:7.6,rainfall:0,uv_index:1.2},history:[{t:1790000000,temperature:30.8}]},weather:{current:{t:1790000000,temperature:29,humidity:70,pressure:1010,weather_code:2},daily:[{date:"2026-12-20",temperature:29,humidity:70,pressure:1010,rainfall:0}]},location:{name:"Rajahmundry",latitude:17},sensor_stale:false,weather_stale:false,training:{running:false},model_ready:true};
const sandbox={console,Date,Math,Number,window:{devicePixelRatio:1,addEventListener(){},scrollTo(){}},document:{getElementById(id){assert(elements[id],"Missing element: "+id);return elements[id]},createElement(){return new Element()},querySelectorAll(selector){return selector==="nav button"?nav:pages}},fetch:async(path)=>({ok:true,json:async()=>path==="/api/predict"?{based_on:"2026-12-19",metadata:{metrics:{"10":{air_quality:{mae:1,rmse:2,baseline_mae:3}}}},predictions:[{date:"2026-12-20",values:{temperature:30,humidity:80,pressure:1008,wind_speed:5,rainfall:.1,air_quality:90,uv_index:4,weather_status:"Rain indicated"}}]}:current}),setInterval(){}};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync(require("node:path").join(__dirname,"../static/app.js"),"utf8"),sandbox);
(async()=>{
 await new Promise(setImmediate);
 assert.equal(elements["local-temp"].textContent,"30.8°C");
 assert.equal(elements["station"].textContent,"Local weather station");
 assert.equal(elements["weather-description"].textContent,"Partly cloudy");
 assert.equal(elements.sky.dataset.scene,"cloud");assert.equal(sandbox.sceneFor(95),"storm");assert.equal(sandbox.sceneFor(71),"snow");assert.equal(sandbox.sceneFor(null),"idle");elements.motion.events.click();assert.equal(elements.stage.dataset.motion,"off");
 assert.equal(elements["api-state"].textContent,"Open-Meteo · live");
 nav[1].events.click();
 assert.equal(elements["sensor-trends"].children.length,7);
 assert.equal(elements["hour-map"].children.length,168);
 nav[2].events.click();
 assert.equal(elements["forecast-trends"].children.length,6);
 assert.equal(elements["forecast-heading"].textContent,"Daily temperature");
 assert.equal(elements.predictions.children.length,1);
 elements["forecast-metric"].value="humidity";elements["forecast-metric"].selectedOptions=[{textContent:"Humidity"}];elements["forecast-metric"].events.change();
 assert.equal(elements["forecast-heading"].textContent,"Daily humidity");
 await elements.run.events.click();
 assert.equal(elements["forecast-trends"].children.length,7);
 assert.equal(elements["day-strip"].children.length,1);
 assert.equal(elements["day-strip"].children[0].children[3].textContent,"Rain indicated");
 assert.equal(elements.predictions.children[0].children.length,9);
 assert.equal(elements.predictions.children[0].children[8].textContent,"Rain indicated");
 elements["forecast-metric"].value="air_quality";elements["forecast-metric"].selectedOptions=[{textContent:"Air quality"}];elements["forecast-metric"].events.change();
 assert.match(elements.evaluation.textContent,/MAE 1/);
 elements["touch-test"].events.pointerdown({pointerType:"touch"});
 assert.match(elements["touch-feedback"].textContent,/detected: touch/);
 console.log("Dashboard seven-parameter forecast and pointer test passed.");
})().catch(e=>{console.error(e);process.exitCode=1});
