(()=>{
"use strict";
const API="https://rankfolio-auth-api.onrender.com";
const AUTH_KEY="rf-auth-session-v1";
const adminHost=document.currentScript?.hasAttribute("data-rf-admin-host");
const nativeFetch=window.fetch.bind(window);
const $=id=>document.getElementById(id);
const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=v=>Number.isFinite(Number(v))&&v!==null?Number(v).toLocaleString("en-US",{maximumFractionDigits:2}):"—";
let token=null,user=null,epoch=0,quoteCache=null,quoteAt=0;
async function api(path,body,publicCall=false){
 const generation=epoch,headers={};
 if(!publicCall){if(!token)throw Error("Sign in required");headers.Authorization="Bearer "+token;}
 if(body!==undefined)headers["Content-Type"]="application/json";
 const r=await nativeFetch(API+path,{method:body===undefined?"GET":"POST",headers,body:body===undefined?undefined:JSON.stringify(body),credentials:"omit",cache:"no-store",signal:AbortSignal.timeout(70000)});
 if(generation!==epoch)throw Error("Session changed");
 if(r.status===401&&!publicCall){clear("Please sign in again.");throw Error("Session expired");}
 let value;try{value=await r.json()}catch{throw Error("Authentication service is waking up; try again shortly.");}
 if(!r.ok)throw Error(value.error||"Request unavailable");
 return value;
}
function clear(message=""){
 epoch++;token=null;user=null;quoteCache=null;quoteAt=0;sessionStorage.removeItem(AUTH_KEY);
 if(adminHost){location.reload();return}
 $("dashboard").removeAttribute("srcdoc");$("dashboard").src="about:blank";
 $("workspace").hidden=true;$("login").hidden=false;$("status").textContent=message;
 $("login-form").reset();if($("panel").open)$("panel").close();
}
function readRoute(raw){
 let u;try{u=new URL(raw,location.origin+"/")}catch{return null}
 if(u.origin===location.origin){
  const p=u.pathname.slice(1);
  if(/^(market|changes-[012]|etf-catalog|data-updates|sector-performance|history-refresh|market-sessions|legacy-losses|v4-forward|v4)\.json$/.test(p)||/^(charts|funds)\/[A-Za-z0-9.-]{1,24}\.json$/.test(p))return "/v1/market/"+p;
 }
 if(u.origin==="https://rankfolio-quotes.onrender.com"&&/^\/quote\/[A-Z0-9.-]{1,15}$/.test(u.pathname))return "quote:"+u.pathname.split("/").pop();
 if(u.origin==="https://raw.githubusercontent.com"){
  const p=u.pathname.replace("/refs/heads/","/");
  const match=p.match(/^\/pbraza07\/Stock_ETF-Tracker\/(rankfolio-signals|rankfolio-adaptive|rankfolio-trend|rankfolio-independent)\/([A-Za-z0-9.-]+\.json)$/);
  if(match){
   const name=match[2];
   if(["scorecards.json","entry-performance.json","recent.json","status.json","adaptive.json","trend.json","independent.json"].includes(name))return "/v1/market/"+name;
   if(match[1]==="rankfolio-signals")return "/v1/market/signals/"+name;
  }
 }
 return null;
}
function adapter(reader){
 // Serialised inside the original dashboard. The session token never enters this frame.
 const code=`(()=>{"use strict";
 const reader=${reader}; const originalFetch=window.fetch.bind(window);let next=0;const pending=new Map();
 const getStorage=()=>{const values=new Map();return {getItem:k=>values.has(String(k))?values.get(String(k)):null,setItem:(k,v)=>values.set(String(k),String(v)),removeItem:k=>values.delete(String(k)),clear:()=>values.clear(),key:i=>[...values.keys()][i]??null,get length(){return values.size}}};
 if(reader){
 for(const key of ["localStorage","sessionStorage"]){try{Object.defineProperty(window,key,{value:getStorage()})}catch{}}
 try{Object.defineProperty(navigator,"serviceWorker",{value:undefined})}catch{}
 try{Object.defineProperty(window,"caches",{value:undefined})}catch{}
 const replace=history.replaceState.bind(history);
 history.replaceState=(...args)=>{try{return replace(...args)}catch{}};
 }
 window.addEventListener("message",event=>{if(event.source!==parent||event.data?.type!=="rf-result")return;const job=pending.get(event.data.id);if(!job)return;pending.delete(event.data.id);clearTimeout(job.timer);if(event.data.ok)job.resolve(new Response(JSON.stringify(event.data.value),{status:200,headers:{"Content-Type":"application/json"}}));else job.resolve(new Response(JSON.stringify({error:"Read-only data unavailable"}),{status:403}));});
 window.fetch=(input,options={})=>{const raw=typeof input==="string"?input:input instanceof URL?input.href:input.url;const method=String(options.method||(input instanceof Request?input.method:"GET")).toUpperCase();let url;try{url=new URL(raw,"https://rankfolio.onrender.com/")}catch{return Promise.reject(Error("Invalid URL"))}
 const approved=(reader&&url.origin==="https://rankfolio-quotes.onrender.com"&&/^\\/quote\\/[A-Z0-9.-]{1,15}$/.test(url.pathname))||(url.origin==="https://rankfolio.onrender.com"&&/\\.json$/.test(url.pathname))||(url.origin==="https://raw.githubusercontent.com"&&url.pathname.includes("/pbraza07/Stock_ETF-Tracker/"));
 if(method==="GET"&&approved){return new Promise(resolve=>{const id=++next,timer=setTimeout(()=>{pending.delete(id);resolve(new Response("{}",{status:503}))},70000);pending.set(id,{resolve,timer});parent.postMessage({type:"rf-read",id,url:url.href},"*")})}
 if(reader)return Promise.resolve(new Response(JSON.stringify({error:"Read-only access"}),{status:403}));
 return originalFetch(input,options);
 };
 if(reader){
 const hide="[data-nav-group=account],[data-nav-section=account],[data-save],[data-option-refresh],[data-settings-view=trading],[data-settings-view=settings],[data-nav-link='#trading-settings'],[data-nav=settings],input[type=checkbox],a[href*='rankfolio-quotes'],a[href*='github.com']";
 const style=document.createElement("style");style.textContent=hide+"{display:none!important}";document.head.append(style);
 const deny=/connect|authorize|brokerage|trading settings|refresh all|notification|enable live|save preferences|subscribe/i;
 function clean(){
  document.querySelectorAll("a[href^=https]").forEach(el=>{el.removeAttribute("href");el.hidden=true});
  document.querySelectorAll("button,a").forEach(el=>{if(deny.test((el.textContent||"")+" "+(el.getAttribute("aria-label")||"")))el.hidden=true});
  document.querySelectorAll("details").forEach(el=>{const sum=el.querySelector("summary");if(sum?.textContent.trim()==="How stocks are ranked"&&!el.dataset.rfShort){el.dataset.rfShort="1";[...el.children].filter(x=>x!==sum).forEach(x=>x.remove());const p=document.createElement("p");p.textContent="Market Leaders compares relative performance and consistency. Recession Resilience evaluates performance during difficult markets and recovery. Profit Potential evaluates upside opportunities, company fundamentals and risk.";el.append(p)}});
 }
 document.addEventListener("DOMContentLoaded",()=>{clean();let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;clean()})}}).observe(document.body,{childList:true,subtree:true})});
 document.addEventListener("click",e=>{const el=e.target.closest("a,button");if(el&&(el.matches(hide)||deny.test((el.textContent||"")+" "+(el.getAttribute("aria-label")||"")))){e.preventDefault();e.stopImmediatePropagation()}},true);
 }
 })();`;
 return "<script>"+code+"<"+"/script>";
}
async function openDashboard(){
 const current=await api("/v1/me");user=current;
 const layout=await api("/v1/layout");
 if(typeof layout.html!=="string"||!layout.html.includes("Top Stocks Today"))throw Error("Original dashboard is unavailable");
 const reader=current.role!=="admin",frame=$("dashboard");
 if(!reader){
  // Run the administrator dashboard in the actual original top-level origin,
  // preserving its existing callback, notification and brokerage workflow.
  const nav='<section data-nav-section="account" hidden>';
  if(!layout.html.includes(nav))throw Error("Original administrator menu changed");
  const admin=layout.html.replace(/<head>/i,'<head><script src="/auth.js" data-rf-admin-host><'+'/script>')
    .replace(nav,nav+'<button data-rf-manage>Manage users</button><button data-rf-logout>Sign out</button>')
    .replace("</body>",'<dialog id="panel"><div class="panel-head"><h2 id="panel-title"></h2><button id="close" aria-label="Close">×</button></div><div id="panel-body"></div></dialog></body>');
  document.open();document.write(admin);document.close();return;
 }
 const restriction=reader?'<meta http-equiv="Content-Security-Policy" content="default-src \'none\';script-src \'unsafe-inline\';style-src \'unsafe-inline\';img-src data: https:;connect-src \'none\';form-action \'none\';frame-src \'none\';object-src \'none\';base-uri \'none\'">':"";
 // The original auto-connect function navigates the current document, not
 // just fetches. Disable it only in the opaque read-only frame.
 const originalAuto="location.replace(schwabCardsOrigin+'/api/schwab/card-auto-connect');";
 if(!layout.html.includes(originalAuto))throw Error("Original read-only navigation signature changed");
 const source=layout.html.replace(originalAuto,"return false;").replace(/<head>/i,()=>"<head>"+restriction+adapter(reader));
 if(source===layout.html)throw Error("Original dashboard format changed");
 frame.setAttribute("sandbox",reader?"allow-scripts":"allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-top-navigation-by-user-activation");
 $("identity").textContent=current.username+" · "+(reader?"Read-only":"Administrator");
 $("manage").hidden=reader;$("login").hidden=true;$("workspace").hidden=false;
 frame.srcdoc=source;
}
window.addEventListener("message",async event=>{
 const frame=$("dashboard"),m=event.data;
 if(!frame||event.source!==frame.contentWindow||!token||!user||!m||m.type!=="rf-read"||!Number.isSafeInteger(m.id))return;
 const route=readRoute(m.url),generation=epoch;
 try{
  if(!route)throw Error("Not permitted");
  let value;
  if(route.startsWith("quote:")){
   if(user.role!=="reader")throw Error("Not permitted");
   if(!quoteCache||Date.now()-quoteAt>60000){quoteCache=await api("/v1/quotes");quoteAt=Date.now()}
   const q=quoteCache.quotes.find(x=>x.symbol===route.slice(6));
   if(!q||!Number.isFinite(q.price)||!Number.isFinite(q.source_ms))throw Error("Quote unavailable");
   const change=q.day_change;
   value={price:q.price,time:Math.floor(q.source_ms/1000),trade:new Date(q.source_ms).toISOString().slice(0,10),currency:"USD",prev:Number.isFinite(change)&&change>-100?q.price/(1+change/100):null};
  }else value=await api(route);
  if(generation===epoch&&event.source===frame.contentWindow)frame.contentWindow.postMessage({type:"rf-result",id:m.id,ok:true,value},"*");
 }catch{if(generation===epoch)frame.contentWindow.postMessage({type:"rf-result",id:m.id,ok:false},"*")}
});
if(!adminHost){
$("login-form").addEventListener("submit",async e=>{
 e.preventDefault();const b=e.target.querySelector("button");b.disabled=true;$("status").textContent="Signing in…";
 try{const data=Object.fromEntries(new FormData(e.target));const r=await api("/v1/login",data,true);token=r.token;sessionStorage.setItem(AUTH_KEY,token);e.target.reset();await openDashboard()}
 catch(err){clear(err.message)}finally{b.disabled=false}
});
$("logout").onclick=async()=>{try{await api("/v1/logout",{})}catch{}clear("Signed out.")};
$("close").onclick=()=>$("panel").close();
}
function panel(title,content){$("panel-title").textContent=title;$("panel-body").innerHTML=content;if(!$("panel").open)$("panel").showModal()}
if(!adminHost)$("orders").onclick=async()=>{
 panel("Current orders","<p>Loading verified order performance…</p>");
 try{const r=await api("/v1/scorecard/open");panel("Current orders",'<p class="small">Read-only performance · latest verified marks</p><div class="table-wrap"><table><thead><tr><th>Stock</th><th>Strategy</th><th>Entry</th><th>Mark</th><th>P/L %</th><th>Mark status</th></tr></thead><tbody>'+r.orders.map(o=>'<tr><td>'+esc(o.symbol)+'</td><td>'+esc(o.strategy)+'</td><td>'+fmt(o.entry_price)+'</td><td>'+fmt(o.mark_price)+'</td><td class="'+(o.pnl_pct>0?'positive':o.pnl_pct<0?'negative':'')+'">'+fmt(o.pnl_pct)+'%</td><td>'+esc(o.mark_status)+'</td></tr>').join("")+'</tbody></table></div>')}
 catch(e){panel("Current orders","<p>"+esc(e.message)+"</p>")}
};
async function management(){
 if(user?.role!=="admin")return;
 panel("User management","<p>Loading accounts…</p>");
 try{const [a,l]=await Promise.all([api("/v1/admin/users"),api("/v1/admin/logins")]);
 panel("User management",'<form id="create-user"><label>Username<input name="username" required minlength="3" maxlength="32"></label><label>Temporary password<input type="password" name="password" required minlength="6" maxlength="128" autocomplete="new-password"></label><button>Create read-only user</button></form><h3>Accounts</h3><div class="table-wrap"><table><thead><tr><th>Username</th><th>Role</th><th>Status</th><th></th></tr></thead><tbody>'+a.users.map(u=>'<tr><td>'+esc(u.username)+'</td><td>'+esc(u.role)+'</td><td>'+(u.active?'Active':'Disabled')+'</td><td>'+(u.role==='reader'?'<button data-name="'+esc(u.username)+'" data-action="'+(u.active?'disable':'enable')+'">'+(u.active?'Disable':'Enable')+'</button>':'')+'</td></tr>').join("")+'</tbody></table></div><h3>Login history</h3><div class="table-wrap"><table><thead><tr><th>Username</th><th>Time</th><th>IP</th><th>Approximate region</th></tr></thead><tbody>'+l.logins.map(x=>'<tr><td>'+esc(x.username)+'</td><td>'+esc(new Date(x.at*1000).toLocaleString())+'</td><td>'+esc(x.ip)+'</td><td>'+esc(x.region)+'</td></tr>').join("")+'</tbody></table></div><p role="status" id="manage-status"></p>');
 $("create-user").onsubmit=async e=>{e.preventDefault();try{await api("/v1/admin/users",{...Object.fromEntries(new FormData(e.target)),action:"create"});e.target.reset();await management()}catch(err){$("manage-status").textContent=err.message}};
 $("panel-body").querySelectorAll("[data-action]").forEach(b=>b.onclick=async()=>{try{await api("/v1/admin/users",{username:b.dataset.name,action:b.dataset.action});await management()}catch(e){$("manage-status").textContent=e.message}});
 }catch(e){panel("User management","<p>"+esc(e.message)+"</p>")}
}
if(!adminHost){
$("manage").onclick=management;
try{const stored=sessionStorage.getItem(AUTH_KEY);if(stored){token=stored;$("status").textContent="Restoring session…";openDashboard().catch(e=>clear(e.message))}}catch{}
}else{
 token=sessionStorage.getItem(AUTH_KEY);
 window.fetch=(input,options={})=>{
  const raw=typeof input==="string"?input:input instanceof URL?input.href:input.url;
  const method=String(options.method||(input instanceof Request?input.method:"GET")).toUpperCase();
  const route=readRoute(raw);
  if(method==="GET"&&route&&!route.startsWith("quote:"))return api(route).then(value=>new Response(JSON.stringify(value),{status:200,headers:{"Content-Type":"application/json"}})).catch(()=>new Response("{}",{status:503}));
  return nativeFetch(input,options);
 };
 document.addEventListener("DOMContentLoaded",()=>{
  if(!token){location.reload();return}
  api("/v1/me").then(account=>{if(account.role!=="admin")throw Error("Administrator required");user=account}).catch(()=>clear());
  const style=document.createElement("style");style.textContent="#panel{width:min(850px,96vw);max-height:90vh;overflow:auto;padding:24px;border:1px solid #aac6c6;border-radius:16px;background:white;color:#15162d}#panel .panel-head{display:flex;justify-content:space-between;align-items:center}#panel table{border-collapse:collapse;width:100%;font-size:14px}#panel td,#panel th{padding:8px;border-bottom:1px solid #ccd8d8;text-align:left;white-space:nowrap}#panel .table-wrap{overflow:auto}#panel label{display:block;margin:12px 0}#panel input{display:block;padding:8px;border:1px solid #aac6c6;border-radius:6px}#panel button{padding:8px 12px;background:#e6f3ef;color:#005d5b;border-radius:6px}";
  document.head.append(style);
  $("close").onclick=()=>$("panel").close();
  document.addEventListener("click",async event=>{
   const b=event.target.closest("[data-rf-manage],[data-rf-logout]");
   if(!b)return;event.preventDefault();event.stopImmediatePropagation();
   if(b.hasAttribute("data-rf-manage")){await management();return}
   try{await api("/v1/logout",{})}catch{}clear();
  },true);
 });
}


})();
