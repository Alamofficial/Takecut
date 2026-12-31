"use strict";
let takes=[], decisions=[],focusTake=0,visible=[],filter="all",speaker,stream,revision=0;
$("recognizer").onchange=async()=>{
  await change({recognizer:$("recognizer").value})
  if(state.options.recognizer==="tara"&&!state.tara)settings()
}
on("engineSettings",settings)
for(const b of all("[data-speed]"))b.onclick=()=>change({speed:b.dataset.speed})
on("clearSpeechCache",async()=>{
 const n=await request(api.clearSpeechCache())
 $("clearSpeechCache").textContent=n?"Saved transcripts cleared":"No saved transcripts"
})
on("largeFolder",()=>request(api.models()))
on("installTara",async()=>{
 $("installTara").disabled=true
 try{
  state=await request(api.install())
  if(state.tara)await change({recognizer:"tara"})
  $("taraState").textContent=state.tara?"Tara installed. Select Accuracy+ in Studio.":"Download cancelled."
  sync()
 }finally{$("installTara").disabled=false}
})
function showTakes(rows){
 cancelAnimationFrame(raf);view("takes")
 takes=rows;decisions=rows.map(t=>t.keep);$("find").value=""
 filter=rows.some(t=>t.review)?"review":"all";focusTake=-1
 renderTakes()
}
function updateTotals(){
 const count=decisions.filter(Boolean).length
 $("takeInfo").textContent=count+" of "+takes.length+" takes kept   ·   "+(takes.length-count)+" removed   ·   "+takes.filter(t=>t.review).length+" flagged"
 $("exportChoice").disabled=count===0
}
function renderTakes(){
 updateTotals()
 const search=$("find").value.trim().toLowerCase()
 visible=takes.filter(t=>(filter==="all"||(filter==="review"&&t.review)||(filter==="remove"&&!decisions[t.i])||(filter==="keep"&&decisions[t.i]))&&[t.text,t.expected,t.second].join(" ").toLowerCase().includes(search))
 all("[data-filter]").forEach(b=>b.classList.toggle("on",b.dataset.filter===filter))
 const box=$("rows");box.replaceChildren()
 for(const t of visible){
   const line=document.createElement("button");line.id="tr"+t.i;line.className="takeRow"
   for(const text of [time(t.a),t.text||"No clear words",decisions[t.i]?"Keep":"Remove"]){
     const tag=document.createElement("span");tag.textContent=text;line.append(tag)
   }
   line.classList.toggle("dropTake",!decisions[t.i]);line.classList.toggle("flagTake",t.review)
   line.onclick=()=>selectTake(t.i);line.ondblclick=()=>playSource(t.i)
   box.append(line)
 }
 if(!visible.length)box.textContent="No takes match this filter."
 document.querySelector(".inspector").hidden=!visible.length
 if(visible.length)selectTake(visible.some(t=>t.i===focusTake)?focusTake:visible[0].i)
 else stopSource()
}
function stopSource(){
 revision++
 if(stream){stream.onended=null;stream.stop();stream=null}
 $("audition").textContent="Play take"
}
let buffer
async function selectTake(index){
 stopSource();const stamp=revision
 if($("tr"+focusTake))$("tr"+focusTake).classList.remove("activeTake")
 const row=$("tr"+index)
 if(row){row.classList.add("activeTake");row.scrollIntoView({block:"nearest"})}
 focusTake=index
 const t=takes[index];buffer=null
 $("selectedTake").textContent="TAKE "+(index+1)+"  ·  "+(t.b-t.a).toFixed(1)+"s"
 $("spoken").textContent=t.text||"No words recognized. Listen for a soft word or breath."
 $("expected").textContent=t.expected||"No reliable script anchor"
 $("second").textContent=t.second;$("alternate").hidden=!t.second
 $("reason").textContent=t.reason
 $("compare").hidden=t.partner<0
 $("compare").textContent="Hear take "+(t.partner+1)
 $("keepOne").disabled=decisions[index];$("removeOne").disabled=!decisions[index]
 const pcm=await request(api.listenTake(index))
 if(stamp!==revision)return
 buffer=new Float32Array(pcm)
 const cv=$("scope"),c=cv.getContext("2d")
 c.clearRect(0,0,cv.width,cv.height);c.fillStyle=decisions[index]?"#64e7c2":"#ff9e91"
 const step=Math.max(1,Math.floor(buffer.length/175))
 for(let i=0;i<175;i++){
  let high=0;for(let j=i*step;j<(i+1)*step&&j<buffer.length;j++)high=Math.max(high,Math.abs(buffer[j]))
  const h=Math.max(3,Math.min(95,Math.sqrt(high)*106));c.fillRect(i*4,50-h/2,2.7,h)
 }
}
async function playSource(index){
 const playing=!!stream&&stream.take===index;stopSource();if(playing)return
 const stamp=revision
 if(!speaker)speaker=new AudioContext()
 await speaker.resume()
 const pcm=index===focusTake&&buffer?buffer:new Float32Array(await request(api.listenTake(index)))
 if(stamp!==revision||page!=="takes"||!pcm.length)return
 stream=speaker.createBufferSource();stream.take=index;stream.buffer=speaker.createBuffer(1,pcm.length,16000)
 stream.buffer.copyToChannel(pcm,0);stream.connect(speaker.destination)
 stream.onended=()=>{if(stamp===revision){stream=null;$("audition").textContent="Play take"}}
 stream.start();$("audition").textContent="Stop · "+(index+1)
}
function decideTake(yes){
 if(!visible.length)return
 const next=visible[visible.findIndex(t=>t.i===focusTake)+1]
 decisions[focusTake]=yes
 if(next)focusTake=next.i
 renderTakes()
}
for(const b of all("[data-filter]"))b.onclick=()=>{filter=b.dataset.filter;renderTakes()}
$("find").oninput=renderTakes
on("audition",()=>stream?stopSource():playSource(focusTake))
on("compare",()=>playSource(takes[focusTake].partner))
on("resetTakes",()=>{decisions=takes.map(t=>t.keep);renderTakes()})
on("keepOne",()=>decideTake(true))
on("removeOne",()=>decideTake(false))
on("abortTakes",async()=>{stopSource();view("busy");await request(api.cancel());stopping()})
on("exportChoice",async()=>{
 stopSource()
 await request(api.decide(decisions))
 view("busy");motion()
})
window.addEventListener("keydown",e=>{
 if(page!=="takes"||e.target.tagName==="INPUT"||!visible.length)return
 const i=visible.findIndex(t=>t.i===focusTake)
 if(e.key==="ArrowDown"||e.key==="ArrowUp"){
   const r=visible[i+(e.key==="ArrowDown"?1:-1)];if(r)selectTake(r.i)
 }else if(e.code==="Space")$("audition").click()
 else if(e.code==="KeyK")decideTake(true)
 else if(e.code==="KeyR")decideTake(false)
 else return
 e.preventDefault()
})
