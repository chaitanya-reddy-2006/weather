"use strict";
// Independent of the operating-system keyboard; physical keyboard input still works.
(function(){
 const MAX=100;
 function editText(value,start,end,key){
   start=Math.max(0,Math.min(value.length,start));end=Math.max(start,Math.min(value.length,end));
   if(key==="clear")return {value:"",caret:0};
   if(key==="backspace"){
     if(start===end&&start>0)start--;
     return {value:value.slice(0,start)+value.slice(end),caret:start};
   }
   if(key==="enter")return {value,caret:end};
   const add=key==="space"?" ":key;
   const allowed=Math.max(0,MAX-(value.length-(end-start))),text=add.slice(0,allowed);
   return {value:value.slice(0,start)+text+value.slice(end),caret:start+text.length};
 }
 if(typeof module==="object"&&module.exports){module.exports={editText};return}
 const input=document.getElementById("place-query"),board=document.getElementById("touch-keyboard"),toggle=document.getElementById("keyboard-toggle"),form=document.getElementById("place-form");
 if(!input||!board||!toggle||!form)return;
 let shift=false,numeric=false,selection=[0,0];
 function remember(){selection=[input.selectionStart??input.value.length,input.selectionEnd??input.value.length]}
 function visible(show){board.hidden=!show;toggle.setAttribute("aria-expanded",String(show));toggle.textContent=show?"Hide keyboard":"Keyboard"}
 function keyButton(label,key,extra=""){
   const b=document.createElement("button");b.type="button";b.textContent=label;b.className="touch-key "+extra;b.dataset.key=key;
   if(key==="backspace")b.setAttribute("aria-label","Backspace");
   if(key==="shift")b.setAttribute("aria-pressed",String(shift));
   if(key==="enter")b.setAttribute("aria-label","Search places");
   b.addEventListener("pointerdown",e=>e.preventDefault());
   b.addEventListener("click",()=>press(key));return b;
 }
 function render(){
   board.replaceChildren();
   const rows=numeric?["1234567890","-.,'()&/:","@+!?_#%"].map(r=>r.split("")):["qwertyuiop","asdfghjkl","zxcvbnm"].map(r=>r.split(""));
   rows.forEach((letters,i)=>{const row=document.createElement("div");row.className="touch-key-row";
     if(i===2&&!numeric)row.append(keyButton("⇧","shift","wide"+(shift?" key-active":"")));
     for(const ch of letters){const v=shift&&!numeric?ch.toUpperCase():ch;row.append(keyButton(v,v))}
     if(i===2)row.append(keyButton("⌫","backspace","wide"));board.append(row);
   });
   const last=document.createElement("div");last.className="touch-key-row";
   last.append(keyButton(numeric?"ABC":"123","numeric","wide"),keyButton("Clear","clear","wide"),keyButton("Space","space","space"),keyButton("Search","enter","wide search-key"));board.append(last);
 }
 function press(key){
   if(key==="shift"){shift=!shift;render();return}
   if(key==="numeric"){numeric=!numeric;shift=false;render();return}
   if(key==="enter"){form.requestSubmit();return}
   const edited=editText(input.value,selection[0],selection[1],key);input.value=edited.value;input.focus({preventScroll:true});input.setSelectionRange(edited.caret,edited.caret);remember();
   input.dispatchEvent(new Event("input",{bubbles:true}));
   if(shift&&key.length===1){shift=false;render()}
 }
 for(const event of ["input","select","click","keyup","focus"])input.addEventListener(event,remember);
 input.addEventListener("pointerdown",()=>visible(true));
 toggle.addEventListener("click",()=>{visible(board.hidden);if(!board.hidden){input.focus({preventScroll:true});remember()}});
 document.getElementById("location-button").addEventListener("click",()=>{shift=false;numeric=false;render();visible(true);selection=[input.value.length,input.value.length]});
 form.addEventListener("submit",()=>visible(false));
 render();visible(true);
})();
