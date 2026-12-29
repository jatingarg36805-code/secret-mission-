let roomCode=null, playerToken=null, gmPin=null, role=null, poller=null, lastEventKey="";
const $=id=>document.getElementById(id);
function toast(msg){$("toast").textContent=msg;$("toast").classList.remove("hidden");setTimeout(()=>$("toast").classList.add("hidden"),2800)}
function show(id){["home","playerView","gmView"].forEach(x=>$(x).classList.add("hidden"));$(id).classList.remove("hidden")}
async function api(path,method="GET",body=null,headers={}){
  const opts={method,headers:{...headers}};
  if(body){opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(body)}
  const r=await fetch(path,opts);let data={};try{data=await r.json()}catch{}
  if(!r.ok)throw new Error(data.detail||"Something went wrong");return data;
}
function gmHeaders(){return {"X-GM-PIN":gmPin}}
function playerHeaders(){return {"X-Player-Token":playerToken}}
function stopPoll(){if(poller)clearInterval(poller);poller=null}
function startPoll(){stopPoll();refresh();poller=setInterval(refresh,2500)}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
$("showCreate").onclick=()=>{$("createBox").classList.toggle("hidden");$("joinBox").classList.add("hidden")};
$("showJoin").onclick=()=>{$("joinBox").classList.toggle("hidden");$("createBox").classList.add("hidden")};
$("createGame").onclick=async()=>{
 try{const d=await api("/api/games","POST",{gm_name:$("gmName").value});roomCode=d.code;gmPin=d.gm_pin;role="gm";
 $("createdInfo").innerHTML=`<div class="taskbox"><b>Room code:</b> ${esc(roomCode)}<br><b>GM PIN:</b> ${esc(gmPin)}<p class="tiny">Save this PIN. Share only the room code with players.</p></div>`;
 $("gmTitle").textContent="Room "+roomCode;show("gmView");startPoll();toast("Game room created")}
 catch(e){$("homeMessage").textContent=e.message}
};
$("joinGame").onclick=async()=>{
 try{const d=await api("/api/games/join","POST",{code:$("roomCode").value.trim().toUpperCase(),name:$("playerName").value.trim()});
 roomCode=$("roomCode").value.trim().toUpperCase();playerToken=d.player_token;role="player";
 $("playerTitle").textContent="Room "+roomCode;show("playerView");startPoll();toast(d.rejoined?"Welcome back!":"Joined game")}
 catch(e){$("homeMessage").textContent=e.message}
};
async function refresh(){
 if(!roomCode||!role)return;
 try{
  if(role==="gm"){
   const d=await api(`/api/games/${roomCode}/gm`,"GET",null,gmHeaders());renderGM(d);
  }else{
   const d=await api(`/api/games/${roomCode}/state`,"GET",null,playerHeaders());renderPlayer(d);
  }
 }catch(e){if(e.message.includes("session"))toast("Session expired. Please join the room again.");}
}
function renderEvents(el,events){
 const key=events.map(e=>e.created_at+e.message).join("|");
 if(key!==lastEventKey && events.length){const newest=events[0];if(lastEventKey && newest.kind==="completed")toast(newest.message);lastEventKey=key}
 $(el).innerHTML=events.map(e=>`<div class="event"><span>${esc(e.message)}</span><span class="tiny muted">${new Date(e.created_at*1000).toLocaleTimeString()}</span></div>`).join("")||'<p class="muted">No activity yet.</p>';
}
function renderPlayer(d){
 $("myName").textContent=d.me.name;$("myScore").textContent=d.me.score;$("playerPhase").textContent=d.phase==="before"?"Before Dinner":d.phase==="after"?"After Dinner Served":"Waiting";
 $("playerStatus").textContent=d.status==="ended"?"Game ended":d.active_player?`${d.active_player.name}'s turn`:"Waiting for GM to start a turn";
 const t=d.my_task;
 $("myTask").textContent=t?(t.status==="submitted"?"Your completion was reported. Waiting for GM review.":t.description):"Waiting for the Game Master to start your turn.";
 $("taskDone").classList.toggle("hidden",!t||t.status!=="active");$("taskDone").disabled=!!(t&&t.status==="submitted");
 $("taskNote").textContent=t&&t.deadline?"A timer is running. The server controls the deadline.":"";
 $("playerList").innerHTML=d.players.map(p=>`<div class="playerrow"><div><span class="playername">${esc(p.name)}</span> <span class="muted tiny">${p.score} points</span></div>${p.id!==d.me.id&&d.active_player&&p.id===d.active_player.id&&d.me.caught_attempts<2?`<button class="caughtbtn" onclick="caught(${p.id})">Caught</button>`:""}</div>`).join("");
 renderEvents("playerEvents",d.events);
}
function renderGM(d){
 $("gmStatus").textContent=d.status;$("gmTitle").textContent="Room "+roomCode;
 $("activeMission").textContent=d.active_player?(d.active_player.name+"'s turn"+(d.active_task?" — Mission: "+d.active_task.description:"")+(d.active_task?" ("+d.active_task.status+")":"") ):"No active turn.";
 $("gmPlayers").innerHTML=d.players.map(p=>`<div class="playerrow"><div><b>${esc(p.name)}</b><div class="tiny muted">${p.score} points · ${p.caught_attempts}/2 caught attempts · ${p.wrong_catches} wrong reports</div></div></div>`).join("")||'<p class="muted">Waiting for players.</p>';
 $("reports").innerHTML=d.pending_reports.map(r=>`<div class="reportrow"><div><b>${esc(r.reporter_name)}</b> reported <b>${esc(r.target_name)}</b><div class="tiny muted">Caught report #${r.id}</div></div><div class="actions"><button class="approve" onclick="resolveReport(${r.id},true)">Approve</button><button class="reject" onclick="resolveReport(${r.id},false)">Reject</button></div></div>`).join("")||'<p class="muted">No pending caught reports.</p>';
 const sub=d.active_task&&d.active_task.status==="submitted";
 $("completionReview").innerHTML=sub?`<div class="taskbox">${esc(d.active_player.name)} reported the mission complete. Resolve caught reports first, then confirm completion if no approved catch applies.</div><div class="actions"><button class="approve" onclick="resolveTurn(false)">Confirm +1 point</button><button class="reject" onclick="resolveTurn(true)">Mark caught (0 points)</button></div>`:'<p class="muted">No completion waiting for review.</p>';
 renderEvents("gmEvents",d.events);
}
$("taskDone").onclick=async()=>{try{await api(`/api/games/${roomCode}/task/done`,"POST",{},playerHeaders());toast("Completion sent to GM");refresh()}catch(e){toast(e.message)}};
window.caught=async id=>{try{await api(`/api/games/${roomCode}/caught?target_id=${id}`,"POST",{},playerHeaders());toast("Caught report sent to GM");refresh()}catch(e){toast(e.message)}};
window.resolveReport=async(id,approved)=>{try{await api(`/api/games/${roomCode}/reports/${id}/resolve`,"POST",{approved},gmHeaders());toast(approved?"Caught report approved":"Caught report rejected");refresh()}catch(e){toast(e.message)}};
window.resolveTurn=async(caught)=>{try{await api(`/api/games/${roomCode}/turn/resolve`,"POST",{caught},gmHeaders());toast(caught?"Turn marked caught":"1 point awarded");refresh()}catch(e){toast(e.message)}};
$("phaseBefore").onclick=()=>startPhase("before");$("phaseAfter").onclick=()=>startPhase("after");
async function startPhase(phase){try{await api(`/api/games/${roomCode}/phase`,"POST",{phase},gmHeaders());toast("Phase started");refresh()}catch(e){toast(e.message)}}
$("startTurn").onclick=async()=>{try{const mins=Number($("duration").value)||10;const d=await api(`/api/games/${roomCode}/turn/start`,"POST",{duration_seconds:mins*60},gmHeaders());toast("Turn started for "+d.player);refresh()}catch(e){toast(e.message)}};
$("endGame").onclick=async()=>{if(!confirm("End this game?"))return;try{await api(`/api/games/${roomCode}/end`,"POST",{},gmHeaders());toast("Game ended");refresh()}catch(e){toast(e.message)}};
$("addTask").onclick=async()=>{try{await api(`/api/games/${roomCode}/tasks`,"POST",{phase:$("newTaskPhase").value,description:$("newTaskDescription").value,category:$("newTaskCategory").value},gmHeaders());$("newTaskDescription").value="";toast("Mission added");refresh()}catch(e){toast(e.message)}};
$("gmRefresh").onclick=refresh;$("playerRefresh").onclick=refresh;
$("leaveGM").onclick=()=>{stopPoll();roomCode=null;gmPin=null;role=null;show("home")};
$("leavePlayer").onclick=()=>{stopPoll();roomCode=null;playerToken=null;role=null;show("home")};
