(function(){
"use strict";

var ws,tok,me,myData={},curTarget,curConv;
var pc,localStream,screenStream,callTgt,callTp,camOn=false;
var EMO="😀😂😍🥰😎🤔😢😡👍👎❤️🔥🎉💯✅❌⭐💬👋🙏💪🤝😇🥳😏🤗😴🤯🥺😱💀👻🤖🐱🐶🦊🐼🦄🌈☀️🌙⚡💎🎵🎮📸💻📱🔒🚀🏆🍕🍔☕🌍✈️😤🫡🫠".match(/./gu)||[];
var ICE=[{urls:"stun:stun.l.google.com:19302"},{urls:"stun:stun1.l.google.com:19302"}];

var $=function(i){return document.getElementById(i)};
var sb=$("sb"),cl=$("cl"),si=$("si"),sr=$("sr");
var msgs=$("msgs"),mi=$("mi"),fi=$("fi"),ebox=$("ebox"),typ=$("typ");
var callBg=$("call-bg"),callSt=$("call-st"),vl=$("vl"),vr=$("vr");
var inc=$("inc"),incT=$("inc-t");

// emoji grid
EMO.forEach(function(e){var s=document.createElement("span");s.textContent=e;s.onclick=function(){mi.value+=e;ebox.style.display="none";mi.focus()};ebox.appendChild(s)});

function setTh(t){document.documentElement.setAttribute("data-theme",t);localStorage.setItem("ntheme",t)}
setTh(localStorage.getItem("ntheme")||"dark");

function esc(s){var d=document.createElement("div");d.textContent=s||"";return d.innerHTML}

// ── AUTH ──
function auth(ep){
 var u=$("au").value.trim(),p=$("ap").value.trim();
 if(!u||!p){$("ae").textContent="Fill both fields";return}
 $("ae").textContent="...";
 fetch("/api/"+ep,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:u,password:p})})
 .then(function(r){return r.json().then(function(d){return{ok:r.ok,d:d}})})
 .then(function(r){
  if(!r.ok){$("ae").textContent=r.d.detail||"Error";return}
  tok=r.d.token;me=r.d.username;myData=r.d;
  setTh(r.d.theme||"dark");
  updateMyBar();
  $("pg-auth").style.display="none";$("pg-app").style.display="block";
  wsConnect();loadConvos();
 }).catch(function(){$("ae").textContent="Network error"});
}
$("b-login").onclick=function(){auth("login")};
$("b-reg").onclick=function(){auth("register")};
$("ap").onkeydown=function(e){if(e.key==="Enter")auth("login")};

function updateMyBar(){
 $("my-un").textContent=myData.display_name||myData.username||me;
 $("my-bio").textContent=myData.bio||"";
 if(myData.avatar)$("my-av").src=myData.avatar;
 else $("my-av").src="";
}

// ── WS ──
function wsConnect(){
 var p=location.protocol==="https:"?"wss":"ws";
 ws=new WebSocket(p+"://"+location.host+"/ws?token="+tok);
 ws.onclose=function(){setTimeout(wsConnect,2500)};
 ws.onmessage=function(e){handle(JSON.parse(e.data))};
}
function tx(o){if(ws&&ws.readyState===1)ws.send(JSON.stringify(o))}

function handle(d){
 switch(d.type){
  case"msg":
   var m=d.m;
   if((m.sender===me&&m.receiver===curTarget)||(m.sender===curTarget&&m.receiver===me))addMsg(m);
   loadConvos();
   break;
  case"typing":if(d.from===curTarget)showTyp();break;
  case"pong":if(d.user===curTarget)$("p-st").textContent=d.on?"online":"offline";break;
  case"call":callTgt=d.from;callTp=d.call_type||"audio";incT.textContent=d.from+" calling...";inc.classList.add("on");break;
  case"accept":startPC(true);break;
  case"reject":case"hangup":endCall();break;
  case"offer":onOffer(d);break;
  case"answer":onAnswer(d);break;
  case"ice":onIce(d);break;
 }
}

// ── SEARCH ──
var sT;
si.oninput=function(){
 clearTimeout(sT);var q=si.value.trim();
 if(!q){sr.classList.remove("open");sr.innerHTML="";return}
 sT=setTimeout(function(){
  fetch("/api/search?token="+tok,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({q:q})})
  .then(function(r){return r.json()})
  .then(function(d){
   sr.innerHTML="";
   if(d.results&&d.results.length){
    d.results.forEach(function(u){
     var div=document.createElement("div");div.className="sr-i";
     if(u.avatar){var im=document.createElement("img");im.className="av-s";im.src=u.avatar;div.appendChild(im)}
     var sp=document.createElement("span");sp.innerHTML=esc(u.display_name||u.username)+" <small>@"+esc(u.username)+"</small>";
     div.appendChild(sp);
     div.onclick=function(){openChat(u.username);sr.classList.remove("open");si.value=""};
     sr.appendChild(div);
    });sr.classList.add("open");
   }else{sr.innerHTML='<div class="sr-i"><span style="color:var(--t2)">Not found</span></div>';sr.classList.add("open")}
  });
 },250);
};
document.addEventListener("click",function(e){if(!sr.contains(e.target)&&e.target!==si)sr.classList.remove("open")});

// ── CONVOS ──
function loadConvos(){
 fetch("/api/convos?token="+tok).then(function(r){return r.json()}).then(function(d){
  cl.innerHTML="";
  (d.convos||[]).forEach(function(c){
   var li=document.createElement("li");
   if(c.username===curTarget)li.classList.add("act");
   // fetch avatar for convo user
   var avImg=document.createElement("img");avImg.className="av-s";avImg.src="";
   fetch("/api/user/"+encodeURIComponent(c.username)).then(function(r){return r.json()}).then(function(u){
    if(u.avatar)avImg.src=u.avatar;
   }).catch(function(){});
   li.appendChild(avImg);
   var info=document.createElement("div");info.className="c-info";
   var t="";if(c.ts){var dt=new Date(c.ts);t=dt.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
   info.innerHTML='<div class="cn"><span>'+esc(c.username)+'</span><span class="ctime">'+t+'</span></div><div class="cm">'+esc(c.last)+'</div>';
   li.appendChild(info);
   li.onclick=function(){openChat(c.username)};
   cl.appendChild(li);
  });
 });
}

// ── OPEN CHAT ──
function openChat(tgt){
 curTarget=tgt;$("empty").style.display="none";$("chat").style.display="flex";
 $("p-name").textContent=tgt;$("p-st").textContent="";$("p-av").src="";
 msgs.innerHTML="";
 // get target info
 fetch("/api/user/"+encodeURIComponent(tgt)).then(function(r){return r.json()}).then(function(u){
  if(u.avatar)$("p-av").src=u.avatar;
  if(u.display_name)$("p-name").textContent=u.display_name+" (@"+u.username+")";
 }).catch(function(){});
 tx({type:"ping",to:tgt});closeSB();

 fetch("/api/history?target="+encodeURIComponent(tgt)+"&token="+tok)
 .then(function(r){return r.json()})
 .then(function(d){curConv=d.conv_id;(d.messages||[]).forEach(function(m){addMsg(m)})});
 loadConvos();
}

// ── MESSAGES ──
function addMsg(m){
 var d=document.createElement("div");d.className="mr"+(m.sender===me?" own":"");
 var b=document.createElement("div");b.className="bbl";
 if(m.sender!==me){var a=document.createElement("div");a.className="ma";a.textContent=m.sender;b.appendChild(a)}
 if(m.msg_type==="image"&&m.image_url){var im=document.createElement("img");im.className="mimg";im.src=m.image_url;im.onclick=function(){window.open(m.image_url)};b.appendChild(im)}
 if(m.text){var tx2=document.createElement("div");tx2.textContent=m.text;b.appendChild(tx2)}
 var tm=document.createElement("div");tm.className="mtime";
 if(m.ts){var dt=new Date(m.ts);tm.textContent=dt.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
 b.appendChild(tm);d.appendChild(b);msgs.appendChild(d);msgs.scrollTop=msgs.scrollHeight;
}

function sendMsg(){
 var t=mi.value.trim();if(!t||!curTarget)return;
 tx({type:"msg",to:curTarget,text:t});mi.value="";
}
$("b-snd").onclick=sendMsg;
mi.onkeydown=function(e){
 if(e.key==="Enter"){sendMsg();return}
 tx({type:"typing",to:curTarget});
};

var typTm;
function showTyp(){typ.textContent="typing...";clearTimeout(typTm);typTm=setTimeout(function(){typ.textContent=""},2000)}

$("b-att").onclick=function(){fi.click()};
fi.onchange=function(){
 if(!fi.files[0]||!curTarget)return;
 var fd=new FormData();fd.append("file",fi.files[0]);
 fetch("/api/upload",{method:"POST",body:fd}).then(function(r){return r.json()}).then(function(d){
  if(d.url)tx({type:"msg",to:curTarget,text:"",image_url:d.url});
 });fi.value="";
};

$("b-emo").onclick=function(e){e.stopPropagation();ebox.style.display=ebox.style.display==="none"?"grid":"none"};
document.addEventListener("click",function(e){if(!ebox.contains(e.target)&&e.target!==$("b-emo"))ebox.style.display="none"});

$("b-ham").onclick=function(){sb.classList.add("open")};
$("sb-x").onclick=closeSB;
function closeSB(){sb.classList.remove("open")}

// ── SETTINGS ──
function openSettings(){
 fetch("/api/me?token="+tok).then(function(r){return r.json()}).then(function(d){
  $("su").value=d.username||"";
  $("sd").value=d.display_name||"";
  $("sbio").value=d.bio||"";
  $("sth").value=d.theme||"dark";
  // preview
  if(d.avatar)$("s-av").src=d.avatar; else $("s-av").src="";
  $("s-prev-name").textContent=d.display_name||d.username;
  $("s-prev-user").textContent="@"+d.username;
  $("s-prev-bio").textContent=d.bio||"No description yet";
  $("se").textContent="";
  $("md-set").style.display="flex";
 });
}

$("b-set").onclick=openSettings;
$("sb-me-btn").onclick=openSettings;
$("s-no").onclick=function(){$("md-set").style.display="none"};

$("s-ok").onclick=function(){
 fetch("/api/profile?token="+tok,{method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify({new_username:$("su").value.trim(),display_name:$("sd").value.trim(),bio:$("sbio").value,theme:$("sth").value})
 }).then(function(r){return r.json()}).then(function(d){
  if(d.error){$("se").textContent=d.error;return}
  tok=d.token;me=d.username;myData=d;
  setTh(d.theme||"dark");updateMyBar();
  // update preview live
  $("s-prev-name").textContent=d.display_name||d.username;
  $("s-prev-user").textContent="@"+d.username;
  $("s-prev-bio").textContent=d.bio||"No description yet";
  $("md-set").style.display="none";
 });
};

// Avatar upload from device
$("s-av-btn").onclick=function(){$("s-av-fi").click()};
$("s-av-fi").onchange=function(){
 if(!$("s-av-fi").files[0])return;
 var fd=new FormData();fd.append("file",$("s-av-fi").files[0]);
 fetch("/api/avatar?token="+tok,{method:"POST",body:fd}).then(function(r){return r.json()}).then(function(d){
  if(d.avatar){
   $("s-av").src=d.avatar;
   $("my-av").src=d.avatar;
   myData.avatar=d.avatar;
  }
 });$("s-av-fi").value="";
};

// Live preview while editing
$("sd").oninput=function(){$("s-prev-name").textContent=$("sd").value||$("su").value};
$("su").oninput=function(){$("s-prev-user").textContent="@"+$("su").value};
$("sbio").oninput=function(){$("s-prev-bio").textContent=$("sbio").value||"No description yet"};

// ── WEBRTC ──
$("b-acall").onclick=function(){initC("audio")};
$("b-vcall").onclick=function(){initC("video")};
$("b-end").onclick=function(){tx({type:"hangup",to:callTgt});endCall()};
$("inc-y").onclick=function(){inc.classList.remove("on");tx({type:"accept",to:callTgt});startPC(false)};
$("inc-n").onclick=function(){inc.classList.remove("on");tx({type:"reject",to:callTgt});callTgt=null};

function initC(tp){
 if(!curTarget)return;callTgt=curTarget;callTp=tp;
 tx({type:"call",to:callTgt,call_type:tp});
 callSt.textContent="Calling "+callTgt+"...";
 callBg.classList.add("on");camOn=false;$("b-cam").textContent="Camera On";
}

function startPC(caller){
 callBg.classList.add("on");callSt.textContent="Call: "+callTgt;
 camOn=false;$("b-cam").textContent="Camera On";
 vl.classList.remove("show");vr.classList.remove("show");

 navigator.mediaDevices.getUserMedia({audio:true,video:false})
 .then(function(stream){
  localStream=stream;
  pc=new RTCPeerConnection({iceServers:ICE});
  stream.getTracks().forEach(function(t){pc.addTrack(t,stream)});
  pc.ontrack=function(e){
   vr.srcObject=e.streams[0];
   if(e.streams[0].getVideoTracks().length>0)vr.classList.add("show");
  };
  pc.onicecandidate=function(e){if(e.candidate)tx({type:"ice",to:callTgt,candidate:e.candidate.toJSON()})};
  pc.oniceconnectionstatechange=function(){if(pc&&(pc.iceConnectionState==="disconnected"||pc.iceConnectionState==="failed"))endCall()};
  if(caller){
   pc.createOffer().then(function(o){return pc.setLocalDescription(o)}).then(function(){
    tx({type:"offer",to:callTgt,offer:pc.localDescription.toJSON()});
   });
  }
 }).catch(function(e){console.error(e);endCall()});
}

$("b-cam").onclick=function(){
 if(!pc||!localStream)return;
 if(!camOn){
  navigator.mediaDevices.getUserMedia({video:true}).then(function(vs){
   var vt=vs.getVideoTracks()[0];
   var sender=pc.getSenders().find(function(s){return s.track&&s.track.kind==="video"});
   if(sender){sender.replaceTrack(vt)}else{pc.addTrack(vt,localStream)}
   localStream.addTrack(vt);
   vl.srcObject=localStream;vl.classList.add("show");
   camOn=true;$("b-cam").textContent="Camera Off";
  }).catch(function(e){console.error(e)});
 }else{
  localStream.getVideoTracks().forEach(function(t){t.stop();localStream.removeTrack(t)});
  vl.classList.remove("show");camOn=false;$("b-cam").textContent="Camera On";
 }
};

$("b-scr").onclick=function(){
 if(!pc)return;
 navigator.mediaDevices.getDisplayMedia({video:true}).then(function(ss){
  screenStream=ss;var st=ss.getVideoTracks()[0];
  var sender=pc.getSenders().find(function(s){return s.track&&s.track.kind==="video"});
  if(sender){sender.replaceTrack(st)}else{pc.addTrack(st,ss)}
  vl.srcObject=ss;vl.classList.add("show");
  st.onended=function(){
   vl.classList.remove("show");
   if(camOn){var ct=localStream.getVideoTracks()[0];if(ct&&sender)sender.replaceTrack(ct);vl.srcObject=localStream;vl.classList.add("show")}
  };
 }).catch(function(e){console.error(e)});
};

function onOffer(d){
 if(!pc){callTgt=d.from;startPC(false)}
 var iv=setInterval(function(){
  if(!pc)return;clearInterval(iv);
  pc.setRemoteDescription(new RTCSessionDescription(d.offer))
  .then(function(){return pc.createAnswer()})
  .then(function(a){return pc.setLocalDescription(a)})
  .then(function(){tx({type:"answer",to:d.from,answer:pc.localDescription.toJSON()})});
 },80);
}
function onAnswer(d){if(pc)pc.setRemoteDescription(new RTCSessionDescription(d.answer))}
function onIce(d){if(pc&&d.candidate)pc.addIceCandidate(new RTCIceCandidate(d.candidate)).catch(function(){})}
function endCall(){
 if(pc){pc.close();pc=null}
 if(localStream){localStream.getTracks().forEach(function(t){t.stop()});localStream=null}
 if(screenStream){screenStream.getTracks().forEach(function(t){t.stop()});screenStream=null}
 vl.srcObject=null;vr.srcObject=null;vl.classList.remove("show");vr.classList.remove("show");
 callBg.classList.remove("on");inc.classList.remove("on");callTgt=null;camOn=false;
}

})();
