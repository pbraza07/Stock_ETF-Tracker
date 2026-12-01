/* Currency converter and stock signal panels. */
let fxOpen=false, fxBase='USD', fxTarget='BRL', fxRange='1D', fxAmount='1', fxRevision=0;
let fxDaily, fxRate, fxCodes=['USD','BRL','EUR'];
const fxPanel=document.createElement('section');
$('cards').before(fxPanel);
fxPanel.hidden=true;
const frameNames=['5M','15M','30M','1H','4H','1D'];
const durationMinutes=[5,15,30,60,240,1440];
const indicatorNames={EMA:'Exponential moving average spread (%)',RSI:'Relative strength index',MACD:'Moving average convergence/divergence histogram'};
function chartLine(points,column,marks,label){
 if(!points.length)return '<p class="small">History unavailable for this period.</p>';
 const values=points.map(p=>p[column]),min=Math.min(...values),max=Math.max(...values);
 const x=i=>8+384*i/Math.max(1,points.length-1);
 const y=v=>10+78*(max-v)/(max-min||1);
 const line=points.map((p,i)=>x(i).toFixed(1)+','+y(p[column]).toFixed(1)).join(' ');
 const dots=marks.map(m=>{
   const i=points.findIndex(p=>p[0]===m.time);
   if(i<0)return '';
   return '<circle cx="'+x(i)+'" cy="'+y(points[i][column])+'" r="4" fill="'+(m.side==='BUY'?'#008257':'#be3543')+'"><title>'+esc(m.side+' · '+new Date(m.time*1000).toLocaleString()+' · '+m.price)+'</title></circle>';
 }).join('');
 const stamp=p=>new Date(p[0]*1000).toLocaleString(undefined,{month:'short',day:'numeric',year:'2-digit',hour:'2-digit',minute:'2-digit'});
 return '<figure class="marketFigure"><figcaption>'+esc(label)+'</figcaption><small>'+esc(max.toLocaleString(undefined,{maximumSignificantDigits:7}))+'</small><svg role="img" aria-label="'+esc(label)+'" viewBox="0 0 400 100"><path d="M8 10H392M8 88H392" stroke="#dce5e6"/><polyline fill="none" stroke="#087c79" stroke-width="2" points="'+line+'"/>'+dots+'</svg><small>'+esc(min.toLocaleString(undefined,{maximumSignificantDigits:7}))+'</small><div class="axis"><span>'+stamp(points[0])+'</span><span>'+stamp(points.at(-1))+'</span></div></figure>';
}
function converted(){
 const amount=Number(fxAmount);
 $('fxResult').textContent=fxRate>0&&fxAmount!==''&&Number.isFinite(amount)&&amount>=0?new Intl.NumberFormat(undefined,{style:'currency',currency:fxTarget,maximumFractionDigits:6}).format(amount*fxRate):'—';
}
async function showFx(refreshOnly=false){
 const revision=++fxRevision;
 const current=()=>fxOpen&&revision===fxRevision;
 $('heading').textContent='Currency conversion';
 $('stamp').textContent='Exchange rates and price history';
 $('more').hidden=true;
 const labels=new Intl.DisplayNames(['en'],{type:'currency'});
 const options=code=>fxCodes.map(c=>'<option value="'+c+'" '+(c===code?'selected':'')+'>'+c+' · '+esc(labels.of(c))+'</option>').join('');
 if(!refreshOnly){
 fxPanel.innerHTML='<div class="fxControls"><div class="ranges"><button data-pair="BRL">USD / BRL</button><button data-pair="EUR">USD / EUR</button></div><label>From<select id="fxFrom">'+options(fxBase)+'</select></label><button id="fxSwap" aria-label="Swap currencies">⇄</button><label>To<select id="fxTo">'+options(fxTarget)+'</select></label><label>Amount<input id="fxAmount" type="number" min="0" step="any"></label><output class="price" id="fxResult"></output></div><p id="fxStamp" class="small"></p><div class="ranges">'+Object.entries(chartRanges).map(([k,v])=>'<button data-fx-range="'+k+'" aria-pressed="'+(k===fxRange)+'">'+v+'</button>').join('')+'</div><div id="fxGraph"></div>';
 $('fxAmount').value=fxAmount;
 $('fxAmount').oninput=e=>{fxAmount=e.target.value;converted()};
 $('fxFrom').onchange=e=>{fxBase=e.target.value;showFx()};
 $('fxTo').onchange=e=>{fxTarget=e.target.value;showFx()};
 }
 fxRate=fxBase===fxTarget?1:fxDaily?.rates[fxTarget]/fxDaily?.rates[fxBase];
 converted();
 const fallback=()=>{ $('fxStamp').innerHTML=fxBase===fxTarget?'Same currency · 1 to 1':fxRate>0?'Daily reference · '+esc(new Date(fxDaily.time_last_update_unix*1000).toLocaleString())+' · <a href="https://www.exchangerate-api.com">ExchangeRate-API</a>':'Exchange rate unavailable'; };
 fallback();
 if(fxBase===fxTarget){$('fxGraph').textContent='The exchange rate stays at 1.';return}
 $('fxGraph').textContent='Loading exchange rate history…';
 try{
   const res=await fetch(data.api+'/fx/'+fxBase+'/'+fxTarget+'/'+fxRange,{signal:AbortSignal.timeout(18000)});
   if(!res.ok)throw Error();
   const q=await res.json();if(!current())return;
   if(!(q.rate>0))throw Error();
   fxRate=q.rate;converted();
   $('fxStamp').textContent='1 '+fxBase+' = '+q.rate.toLocaleString(undefined,{maximumSignificantDigits:7})+' '+fxTarget+' · Yahoo Finance · '+new Date(q.time*1000).toLocaleString()+' · Quotes may be delayed';
   $('fxGraph').innerHTML=chartLine(q.points,1,[],fxBase+' / '+fxTarget+' · '+fxRange);
 }catch{if(current())$('fxGraph').textContent='Price history unavailable for this pair and period.'}
}
async function enterFx(){
 showFx();
 try{
   const response=await fetch('https://open.er-api.com/v6/latest/USD',{signal:AbortSignal.timeout(10000)});
   if(!response.ok)throw Error();
   const daily=await response.json();
   if(!daily.rates?.USD)throw Error();
   fxDaily=daily;fxCodes=Object.keys(daily.rates).filter(c=>/^[A-Z]{3}$/.test(c)).sort();
 }catch{fxCodes=Intl.supportedValuesOf?.('currency')||fxCodes}
 if(fxOpen)showFx();
}
fxPanel.onclick=e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.id==='fxSwap')[fxBase,fxTarget]=[fxTarget,fxBase];
 if(b.dataset.pair){fxBase='USD';fxTarget=b.dataset.pair}
 if(b.dataset.fxRange)fxRange=b.dataset.fxRange;
 showFx();
};
setInterval(()=>{if(fxOpen&&!document.hidden)showFx(true)},120000);

const signalCache=new Map(),signalPending=new Set();
let signalFrame='5M', alertsEnabled=false, sentSignals={};
try{alertsEnabled=localStorage.getItem('rf-alerts')==='on';sentSignals=JSON.parse(localStorage.getItem('rf-sent')||'{}')}catch{}
function activeSignals(record){
 return frameNames.flatMap((frame,i)=>(record?.[frame]?.signals||[]).filter(e=>e.active&&Date.now()/1000-e.time<durationMinutes[i]*60).map(e=>({...e,frame})));
}
function badges(record){
 return activeSignals(record).map(e=>'<span class="tradeBadge '+e.side+'">'+e.side+' · '+e.frame+' ('+e.indicators.join(' + ')+')</span>').join('');
}
function drawSignalDetail(){
 const host=$('signalDetail');if(!host)return;
 const record=signalCache.get(selected)?.value, frame=record?.[signalFrame];
 const marks=frame?.signals||[];
 host.innerHTML='<h3>Trade signals</h3>'+badges(record)+'<button id="alertToggle" aria-pressed="'+alertsEnabled+'">'+(alertsEnabled?'Disable':'Enable')+' signal notifications</button><p class="small">Alerts cover visible stocks and your watchlist while RankFolio is open.</p><div class="ranges">'+frameNames.map(f=>'<button data-frame="'+f+'" aria-pressed="'+(f===signalFrame)+'">'+f+'</button>').join('')+'</div>';
 if(!frame?.points?.length){host.insertAdjacentHTML('beforeend','<p>'+esc(frame?.state||(record===undefined?'Checking signals…':'Signal data unavailable'))+'</p>');return}
 const latest=marks.at(-1);
 host.insertAdjacentHTML('beforeend','<p>'+ (latest?'Latest '+latest.side+' · '+new Date(latest.time*1000).toLocaleString()+' · '+money(latest.price)+' ('+latest.indicators.join(' + ')+') · '+latest.rate+'% across '+latest.samples+' held-out historical signals.':'No qualifying signal in this window.')+'</p>'+chartLine(frame.points,1,marks,'Closing price · '+signalFrame)+Object.entries(indicatorNames).map(([code,label],i)=>chartLine(frame.points,i+2,marks.filter(e=>e.indicators.includes(code)),label+' ('+code+')')).join('')+'<details><summary>Signal criteria</summary><p>Each timeframe tests three trend and momentum combinations separately for buys and sells. The strongest historical lower confidence bound in the training period selects the combination. A later sample needs at least 20 non-overlapping signals, 65% directional moves exceeding 0.1% after four bars, and a 95% Wilson lower bound above 50%. Markers follow that validation window. Historical results exclude trading costs and do not predict a guaranteed return.</p></details>');
}
async function refreshSignals(s){
 signalPending.add(s);
 try{
   const res=await fetch(data.api+'/signals/'+encodeURIComponent(s),{signal:AbortSignal.timeout(30000)});
   if(!res.ok)throw Error();
   const value=await res.json();
   signalCache.set(s,{time:Date.now(),value});
   for(const e of activeSignals(value)){
     const key=[s,e.frame,e.side].join('/');
     if(!alertsEnabled||sentSignals[key]===e.time)continue;
     const msg=s+' '+e.side+' · '+e.frame+' ('+e.indicators.join(' + ')+')';
     $('signalToast').textContent=msg;
     sentSignals[key]=e.time;
     try{localStorage.setItem('rf-sent',JSON.stringify(sentSignals));if(window.Notification?.permission==='granted')new Notification(msg,{tag:key})}catch{}
   }
 }catch{signalCache.set(s,{time:Date.now(),value:null})}
 finally{signalPending.delete(s);document.querySelectorAll('[data-signal="'+s+'"]').forEach(el=>el.innerHTML=badges(signalCache.get(s)?.value));if(s===selected)drawSignalDetail();scheduleSignalScan()}
}
let signalTimer;
function scheduleSignalScan(){
 clearTimeout(signalTimer);
 signalTimer=setTimeout(()=>{
   if(document.hidden||!data?.api)return;
   const scope=new Set([...(fxOpen||changesOpen?[]:visibleSymbols()),...(alertsEnabled?saved:[])]);
   for(const s of scope){
     if(signalPending.size>=2)break;
     if(data.stocks[s]&&!signalPending.has(s)&&Date.now()-(signalCache.get(s)?.time||0)>120000)refreshSignals(s);
   }
 },180);
}
setInterval(scheduleSignalScan,15000);
$('listPane').querySelector('.scroll').addEventListener('scroll',scheduleSignalScan,{passive:true});
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.frame){signalFrame=b.dataset.frame;drawSignalDetail()}
 if(b.id==='alertToggle'){
   alertsEnabled=!alertsEnabled;
   try{localStorage.setItem('rf-alerts',alertsEnabled?'on':'off');if(alertsEnabled&&window.Notification?.permission==='default')await Notification.requestPermission()}catch{}
   if(!alertsEnabled)$('signalToast').textContent='';
   scheduleSignalScan();drawSignalDetail();
 }
});
