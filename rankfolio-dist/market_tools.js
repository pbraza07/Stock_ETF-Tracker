/* Currency converter and stock signal panels. */
let fxPriceFrame='', signalPriceFrame='';
let fxOpen=false, fxBase='USD', fxTarget='BRL', fxRange='1D', fxAmount='1', fxRevision=0;
let fxDaily, fxRate, fxUpdate, fxCodes=['USD','BRL','EUR'];
const fxPanel=document.createElement('section');
$('cards').before(fxPanel);
fxPanel.hidden=true;
const frameNames=['5M','15M','30M','1H','4H','1D'];
const durationMinutes=[5,15,30,60,240,1440];
const indicatorNames={EMA:'Exponential moving average spread (%)',RSI:'Relative strength index',MACD:'Moving average convergence/divergence histogram'};
const rateText=n=>n.toLocaleString(rankfolioLocale,{maximumSignificantDigits:7});
const chartTime=t=>new Date(t*1000).toLocaleString(rankfolioLocale,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'});
function chartLine(points,column,marks,label){
 if(!points.length)return '<p class="small">History unavailable for this period.</p>';
 const values=points.map(p=>p[column]),min=Math.min(...values),max=Math.max(...values);
 const x=i=>8+384*i/Math.max(1,points.length-1);
 const y=v=>max===min?49:12+74*(max-v)/(max-min);
 const line=points.map((p,i)=>x(i).toFixed(2)+','+y(p[column]).toFixed(2)).join(' ');
 const arrows=marks.map(m=>{
   const i=points.findIndex(p=>p[0]===m.time);
   if(i<0)return '';
   const buy=m.side==='BUY';
   return '<path class="signalArrow" transform="translate('+x(i)+' '+y(points[i][column])+') scale(1 '+(buy?1:-1)+')" d="M0 0l-5 7h3v5h4V7h3z" fill="'+(buy?'#00764e':'#b52e41')+'"><title>'+esc(m.side+' · '+chartTime(m.time)+' · '+m.indicators.join(' + '))+'</title></path>';
 }).join('');
 return '<figure class="marketFigure" data-column="'+column+'"><figcaption>'+esc(label)+'</figcaption><output></output><small>'+rateText(max)+'</small><svg role="slider" tabindex="0" aria-label="'+esc(label)+'" aria-valuemin="1" aria-valuemax="'+points.length+'" viewBox="0 0 400 100" preserveAspectRatio="none"><path d="M8 12H392M8 86H392" stroke="#dce5e6"/><polyline fill="none" stroke="#087c79" stroke-width="2" points="'+line+'"/><line class="cursorLine" y1="3" y2="96"/><circle class="cursorPoint" r="3"/>'+arrows+'</svg><small>'+rateText(min)+'</small><div class="axis"><span>'+chartTime(points[0][0])+'</span><span>'+chartTime(points.at(-1)[0])+'</span></div></figure>';
}
function enableChartScrub(host,points,marks=[]){
 const charts=Array.from(host.querySelectorAll(':scope > .marketFigure'),figure=>{
   const svg=figure.querySelector('svg'),column=Number(figure.dataset.column);
   const coords=svg.querySelector('polyline').getAttribute('points').split(' ').map(pair=>pair.split(','));
   return {figure,svg,column,coords};
 });
 if(!charts.length)return;
 let index=points.length-1;
 function select(i){
   index=Math.max(0,Math.min(points.length-1,i));
   const point=points[index],stamp=chartTime(point[0]);
   const trigger=marks.find(m=>m.time===point[0]);
   for(const {figure,svg,column,coords} of charts){
     const [x,y]=coords[index],line=svg.querySelector('.cursorLine'),dot=svg.querySelector('.cursorPoint');
     line.setAttribute('x1',x);line.setAttribute('x2',x);
     dot.setAttribute('cx',x);dot.setAttribute('cy',y);
     const value=rateText(point[column]);
     const label=stamp+' · '+value+(trigger?' · '+trigger.side+' ('+trigger.indicators.join(' + ')+')':'');
     figure.querySelector('output').textContent=label;
     svg.setAttribute('aria-valuenow',index+1);svg.setAttribute('aria-valuetext',label);
   }
 }
 for(const {figure,svg} of charts){
   const axis=figure.querySelector('.axis').children;
   const pointAt=x=>Math.min(points.length-1,Math.max(0,Math.round((x-8)/384*(points.length-1))));
   enablePriceChartZoom(svg,{left:8,right:392,width:400,height:100,points:points.length,
     graphics:'polyline,.cursorLine,.cursorPoint,.signalArrow',
     onInspect:x=>select(pointAt(x)),
     onWindow:(start,end)=>{axis[0].textContent=chartTime(points[pointAt(start)][0]);axis[1].textContent=chartTime(points[pointAt(end)][0])}
   });
   svg.onkeydown=e=>{
     const next={Home:0,End:points.length-1,ArrowLeft:index-1,ArrowRight:index+1};
     if(e.key in next){e.preventDefault();select(next[e.key])}
   };
 }
 select(index);
}
const fxIntervals={'1D':'5m','5D':'30m','1W':'1h','1M':'1d','YTD':'1d','1Y':'1d','5Y':'1wk','10Y':'1mo'};
function fxExtremeDate(t,interval,zone){
 if(!Number.isFinite(t))return 'Date unavailable';
 const date=new Date(t*1000);
 const minutes={'5m':5,'30m':30,'1h':60}[interval];
 if(minutes){
   const fmt=new Intl.DateTimeFormat(rankfolioLocale,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
   return fmt.formatRange(date,new Date((t+minutes*60)*1000));
 }
 const options={timeZone:zone,month:'short',year:'numeric'};
 if(interval!=='1mo')options.day='numeric';
 return (interval==='1wk'?'Week of ':'')+date.toLocaleDateString(rankfolioLocale,options);
}
function fxRangeBoxes({low,high,basis,lowTime,highTime,interval=fxIntervals[fxRange],zone='UTC'}){
 const box=(kind,value,time)=>{
   const stamp=fxBase===fxTarget?'Throughout period':fxExtremeDate(time,interval,zone);
   return '<div class="fx'+kind+'"><small>'+esc(fxRange+' '+kind.toLowerCase())+'</small><strong>'+rateText(value)+' '+fxTarget+'</strong><small>'+esc(stamp)+'</small></div>';
 };
 return '<section class="fxExtremes" aria-label="Exchange rate range">'+box('Low',low,lowTime)+box('High',high,highTime)+'</section><small>'+esc(basis)+' · per 1 '+fxBase+'</small>';
}
function converted(){
 const amount=Number(fxAmount);
 $('fxResult').textContent=fxRate>0&&fxAmount!==''&&Number.isFinite(amount)&&amount>=0?new Intl.NumberFormat(rankfolioLocale,{style:'currency',currency:fxTarget,maximumFractionDigits:6}).format(amount*fxRate):'—';
}
const fxCalendarCache=new Map();
let fxCalendarOpen=false;
function fxCalendarHistory(base,target){
 const key=base+'/'+target;
 if(!fxCalendarCache.has(key)){
   const pending=fetch(data.api+'/fx/'+key+'/20Y',{signal:AbortSignal.timeout(30000)}).then(response=>{
     if(!response.ok)throw Error();
     return response.json();
   }).catch(error=>{fxCalendarCache.delete(key);throw error});
   fxCalendarCache.set(key,pending);
 }
 return fxCalendarCache.get(key);
}
function showFxCalendar(base,target){
 const host=$('fxCalendar');
 if(!host)return;
 const finish=periods=>{
   if(!host.isConnected||fxBase!==base||fxTarget!==target)return;
   host.innerHTML=calendarControls(periods,fxRange,'data-fx-range',fxCalendarOpen,'Calendar-year exchange-rate changes');
   host.firstElementChild.ontoggle=e=>{
     fxCalendarOpen=e.target.open;
     if(fxCalendarOpen&&!periodsReady)showFxCalendar(base,target);
   };
 };
 const years=points=>calendarPeriods({tz:'UTC',series:{'20Y':points}},new Date().getUTCFullYear()-1);
 const periodsReady=fxCalendarOpen||isCalendarYear(fxRange);
 if(!periodsReady){finish(years([]));return}
 if(base===target){
   const periods=years([]);
   Object.values(periods).forEach(period=>period.change=0);
   finish(periods);return;
 }
 host.textContent='Loading calendar-year exchange rates…';
 fxCalendarHistory(base,target).then(q=>finish(years(q.points))).catch(()=>{
   if(host.isConnected&&fxBase===base&&fxTarget===target)host.innerHTML='<p class="small">Calendar-year history unavailable. <button data-fx-calendar-retry>Retry</button></p>';
 });
}
async function showFx(refreshOnly=false){
 const revision=++fxRevision;
 const current=()=>fxOpen&&revision===fxRevision;
 $('heading').textContent='Currency conversion';
 $('stamp').textContent='Exchange rates and price history';
 $('more').hidden=true;
 const labels=new Intl.DisplayNames([rankfolioLocale],{type:'currency'});
 const options=code=>fxCodes.map(c=>'<option value="'+c+'" '+(c===code?'selected':'')+'>'+c+' · '+esc(labels.of(c))+'</option>').join('');
 if(!refreshOnly){
 fxPanel.innerHTML='<div class="fxControls"><div class="ranges"><button data-pair="BRL">USD / BRL</button><button data-pair="EUR">USD / EUR</button></div><label>From<select id="fxFrom">'+options(fxBase)+'</select></label><button id="fxSwap" aria-label="Swap currencies">⇄</button><label>To<select id="fxTo">'+options(fxTarget)+'</select></label><label>Amount<input id="fxAmount" type="number" min="0" step="any"></label><output class="price" id="fxResult"></output></div><p id="fxStamp" class="small"></p><div class="ranges">'+Object.entries(chartRanges).map(([k,v])=>'<button data-fx-range="'+k+'" aria-pressed="'+(k===fxRange)+'">'+v+'</button>').join('')+'</div><div id="fxCalendar"></div><div id="fxGraph"></div>';
 $('fxAmount').value=fxAmount;
 $('fxAmount').oninput=e=>{fxAmount=e.target.value;converted()};
 $('fxFrom').onchange=e=>{fxBase=e.target.value;showFx()};
 $('fxTo').onchange=e=>{fxTarget=e.target.value;showFx()};
 showFxCalendar(fxBase,fxTarget);
 }
 fxRate=fxBase===fxTarget?1:fxDaily?.rates[fxTarget]/fxDaily?.rates[fxBase];
 converted();
 const fallback=()=>{ $('fxStamp').innerHTML=fxBase===fxTarget?'Same currency · 1 to 1':fxRate>0?'Daily reference · '+esc(new Date(fxDaily.time_last_update_unix*1000).toLocaleString(rankfolioLocale))+' · <a href="https://www.exchangerate-api.com">ExchangeRate-API</a>':'Exchange rate unavailable'; };
 fallback();
 if(fxBase===fxTarget){$('fxGraph').innerHTML=fxRangeBoxes({low:1,high:1,basis:'Fixed rate'});return}
 $('fxGraph').textContent='Loading exchange rate history…';
 try{
   const yearly=isCalendarYear(fxRange);
   const q=yearly?await fxCalendarHistory(fxBase,fxTarget):await fetch(data.api+'/fx/'+fxBase+'/'+fxTarget+'/'+fxRange,{signal:AbortSignal.timeout(18000)}).then(res=>{
     if(!res.ok)throw Error();
     return res.json();
   });
   if(!current())return;
   const points=yearly?q.points.filter(([time])=>new Date(time*1000).getUTCFullYear()===Number(fxRange)):q.points;
   if(!(q.rate>0))throw Error();
   fxRate=q.rate;converted();
   if(q.time)fxUpdate={time:q.time,pair:fxBase+' / '+fxTarget};
   $('fxStamp').textContent='1 '+fxBase+' = '+q.rate.toLocaleString(rankfolioLocale,{maximumSignificantDigits:7})+' '+fxTarget+' · '+new Date(q.time*1000).toLocaleString(rankfolioLocale)+' · Quotes may be delayed';
   const values=points.map(point=>point[1]);
   const low=Math.min(...values),high=Math.max(...values);
   const extrema=q.extremes||(values.length?{low,high,lowTime:points[values.indexOf(low)][0],highTime:points[values.indexOf(high)][0],interval:yearly?'1mo':fxIntervals[fxRange],basis:yearly?'Observed monthly closes':'Observed chart closes'}:null);
   const graph=$('fxGraph');
   graph.innerHTML=extrema?fxRangeBoxes(extrema):'';
   const frame=fxPriceFrame||(priceChartStyle==='candles'?(rangeFrames[fxRange]||'1D'):'');
   chartControls(graph,frame,next=>{fxPriceFrame=next},()=>showFx(true));
   if(frame){
     const inverse=fxTarget==='USD';
     renderIntervalChart(graph,(inverse?'USD'+fxBase:fxBase+fxTarget)+'=X',frame,{inverse,formatPrice:rateText});
   }else{
     graph.insertAdjacentHTML('beforeend',chartLine(points,1,[],fxBase+' / '+fxTarget+' · '+fxRange));
     enableChartScrub(graph,points);
   }
 }catch{if(current())$('fxGraph').textContent='Price history unavailable for this pair and period.'}
}
async function refreshFxReference(){
 try{
   const response=await fetch('https://open.er-api.com/v6/latest/USD',{signal:AbortSignal.timeout(10000)});
   if(!response.ok)throw Error();
   const daily=await response.json();
   if(!daily.rates?.USD)throw Error();
   fxDaily=daily;fxCodes=Object.keys(daily.rates).filter(c=>/^[A-Z]{3}$/.test(c)).sort();
 }catch{if(!fxDaily)fxCodes=Intl.supportedValuesOf?.('currency')||fxCodes}
}
async function enterFx(){
 showFx();
 await refreshFxReference();
 if(fxOpen)showFx();
}
fxPanel.onclick=e=>{
 const b=e.target.closest('button');if(!b||b.dataset.chartOption)return;
 if(b.id==='fxSwap')[fxBase,fxTarget]=[fxTarget,fxBase];
 if(b.dataset.pair){fxBase='USD';fxTarget=b.dataset.pair}
 if(b.hasAttribute('data-fx-calendar-retry')){showFxCalendar(fxBase,fxTarget);return}
 if(b.dataset.fxRange){fxRange=b.dataset.fxRange;fxPriceFrame=''}
 showFx();
};
setInterval(()=>{if(fxOpen&&!document.hidden)showFx(true)},120000);

const signalCache=new Map(),signalPending=new Set();
let signalFrame='5M', alertsEnabled=false, sentSignals={};
try{alertsEnabled=localStorage.getItem('rf-alerts')==='on';sentSignals=JSON.parse(localStorage.getItem('rf-sent')||'{}')}catch{}
function activeSignals(record){
 return frameNames.flatMap((frame,i)=>(record?.[frame]?.signals||[]).filter(e=>e.active&&Date.now()/1000-e.time<durationMinutes[i]*60).map(e=>({...e,frame})));
}
function allowBuySignal(symbol,event){
 return event.side!=='BUY'||(entryPerformanceData&&!livePositions.get(symbol)?.open&&event.time>=(livePositions.get(symbol)?.closedAt||0));
}
function badges(record,symbol){
 return activeSignals(record).filter(event=>allowBuySignal(symbol,event)).map(e=>'<span class="tradeBadge '+e.side+'">'+e.side+' · '+e.frame+' ('+e.indicators.join(' + ')+')</span>').join('');
}
function cardSignal(record,symbol){
 const active=badges(record,symbol);
 if(active)return active;
 let status='Checking signals';
 if(record===null)status='Signals unavailable';
 else if(record)status=frameNames.every(frame=>record[frame]?.state==='Ready')?'No active signal':'Limited signal data';
 return '<span class="signalStatus">'+status+'</span>';
}
const signalFeed='https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/refs/heads/rankfolio-signals/';
const scoreWeights={'RSI':15,'MACD':20,'EMA 20/50/200':15,'Relative volume':15,'Bollinger Bands':10,'Support and resistance':10,'ADX':10,'Stochastic RSI':5};
const gradeFrames=[...frameNames,'1W','1Mo'];
let scoreFrames=frameNames.slice(), publishedScores={};
let scoreIndexRequest, scoreIndexLoaded=false, scoreIndexError=false;
try{
 const stored=JSON.parse(localStorage.getItem('rf-score-frames')||'[]');
 const valid=gradeFrames.filter(f=>stored.includes(f));
 if(valid.length)scoreFrames=valid;
}catch{}
function scoreGrade(score){
 if(score>=85)return ['Strong Buy','strongBuy'];
 if(score>=70)return ['Buy','buy'];
 if(score>=31)return ['Watch / Neutral','neutral'];
 if(score>=16)return ['Sell','sell'];
 return ['Strong Sell','strongSell'];
}
function technicalGradeMatches(score,filter){
 if(filter==='all')return true;
 if(filter==='unrated')return !Number.isFinite(score);
 if(!Number.isFinite(score))return false;
 if(filter==='above85')return score>85;
 return scoreGrade(score)[1]===filter;
}
function technicalFilterEnabled(){return !etfsOpen&&$('technicalFilter').value!=='all'}
function scoreReadings(symbol){
 const live=signalCache.get(symbol)?.value;
 return scoreFrames.map(frame=>{
   const cached=publishedScores[symbol]?.[frame],current=live?.[frame]?.scorecard;
   return [frame,current&&(!cached||current.time>=cached.time)?current:cached];
 });
}
const entryWeights={'1H':25,'1D':25,'30M':20,'15M':15,'1W':10,'1Mo':5};
const entryFrames=Object.keys(entryWeights);
const entryMinScore=75;
const entryNames={confirmed:'ENTRY CONFIRMED',watch:'WATCH ENTRY',none:'NO ENTRY SETUP',pending:'DATA PENDING',position:'POSITION OPEN'};
function evaluateEntry(readings,now){
 const context=readings?.['15M']?.entry;
 const checks=entryFrames.map(frame=>{
   const reading=readings?.[frame];
   const score=Number.isFinite(reading?.score)?reading.score:null;
   const fresh=score!==null&&reading.time>=context?.expected?.[frame];
   return {frame,reading,score,fresh,passed:fresh&&Math.round(score)>=70};
 });
 const weightedScore=checks.every(c=>c.fresh)?
   Math.round(checks.reduce((total,c)=>total+c.score*entryWeights[c.frame],0))/100:null;
 const bullish=checks.filter(c=>c.passed).length;
 const missing=checks.filter(c=>!c.fresh).map(c=>c.frame+' grade needs its latest completed bar.');
 if(!context||now>=context.expires)missing.push('Waiting for the latest 15M entry data.');
 if(!context||now>=context.expires||checks.some(c=>['1H','1D','15M'].includes(c.frame)&&!c.fresh)||
    (bullish<4&&missing.length))return {state:'pending',cause:missing[0],checks,missing,context};
 const waiting=checks.slice(0,2).filter(c=>c.score<entryMinScore)
   .map(c=>c.frame+' score needs '+entryMinScore+' or higher · currently '+c.score+'/100.');
 if(bullish<4)waiting.push('At least four timeframes must be Buy or Strong Buy.');
 if(!context.trigger||!Number.isFinite(context.level))waiting.push('Need a confirmed 15M breakout.');
 if(context.invalidated)waiting.push('The 15M breakout failed after a close below the breakout level.');
 const guard=context.athGuard;
 const reference=Math.max(context.close||0,context.trigger?.close||0);
 const prior=guard?.priorHigh;
 const highVerified=Number.isFinite(prior)&&prior>0&&Math.round(reference*100)<Math.round(prior*100);
 const grade=guard?.technicalGrade;
 if(!highVerified&&!(Number.isFinite(grade)&&grade>85&&grade<=100))
   waiting.push('All-time-high or unverified historical high: a verified technical grade above 85 is required.');

 const state=waiting.length?(bullish>=4?'watch':'none'):'confirmed';
 const rank=state==='confirmed'?({5:'STRONG ENTRY',6:'PREMIUM ENTRY'})[bullish]:
   bullish===3?'MONITORING':undefined;
 const cause=bullish+'/6 timeframes are Buy or Strong Buy. '+(waiting[0]||'The 1H and 1D scores are 75+ and the 15M breakout is holding.');
 return {state,rank,cause,checks,missing:[...waiting,...missing],context,weightedScore};
}
function entryResult(symbol){
 const {open,closedAt}=livePositions.get(symbol)||{};
 if(open)return {state:'position',cause:'A modeled position is open. New entry signals resume after it closes successfully.'};
 if(!entryPerformanceData)return {state:'pending',cause:'Waiting for position status.',checks:[],missing:[]};
 const result=evaluateEntry(publishedScores[symbol],Date.now()/1000);
 if(closedAt&&result.context?.trigger?.time<closedAt)
   return {state:'none',cause:'Waiting for a new breakout after the position closed.',checks:[],missing:[]};
 return result;
}
function exitTargetLabel(plan){
 const interval=plan?.period==='daily'?'daily':'previous weekly';
 return Number.isFinite(plan?.target)?(interval==='daily'?'Daily exit target ':'Previous weekly exit target ')+money(plan.target):
   'No qualifying '+interval+' exit target';
}
function entryBadgeTarget(symbol,state,context,showSavedPlan){
 if(!entryPerformanceData||state==='position'||livePositions.has(symbol)&&!context)return '';
 const confirmation=publishedScores[symbol]?.['15M']?.confirmation;
 if(!confirmation?.exitPlan)return '';
 if(state==='confirmed'&&context?.trigger?.time===confirmation.trigger?.time)return exitTargetLabel(confirmation.exitPlan);
 return showSavedPlan||saved.has(symbol)?'Last confirmation: '+exitTargetLabel(confirmation.exitPlan):'';
}
function entryBadge(symbol,showSavedPlan=false){
 const {state,context,rank}=entryResult(symbol);
 const target=entryBadgeTarget(symbol,state,context,showSavedPlan);
 return '<span class="entryBadgeSlot" data-entry-badge="'+esc(symbol)+'"'+(showSavedPlan?' data-show-saved-plan':'')+
   '><button type="button" class="entryBadge '+
   state+'" data-entry-stock="'+esc(symbol)+'" aria-haspopup="dialog">'+(rank||entryNames[state])+'</button>'+
   '<small class="entryTarget"'+(target?'':' hidden')+'>'+esc(target)+'</small></span>';
}
const entryFilter=document.createElement('label');
entryFilter.className='entryFilter';
entryFilter.innerHTML='Entry status <select id="entryStatus"><option value="all">All entry statuses</option><option value="watch">Watch entry</option><option value="confirmed">Entry confirmed</option></select>';
controls.append(entryFilter);
$('entryStatus').addEventListener('change',()=>{limit=18;watchFuture=false;update()});
function entryFilterEnabled(){return !etfsOpen&&$('entryStatus').value!=='all'}
function entryResultNote(){
 if(!Object.values(publishedScores).some(frames=>frames?.['15M']?.entry))return 'Entry filters will show stocks after the first entry scan is published.';
 return 'No stocks match this entry filter in the latest published scan.';
}
const entryDialog=document.createElement('dialog');
entryDialog.className='strategyDialog entryDialog';
entryDialog.setAttribute('aria-labelledby','entryTitle');
entryDialog.innerHTML='<form method="dialog"><button class="strategyClose" aria-label="Close entry details">×</button></form><h2 id="entryTitle"></h2><div id="entryBreakdown"></div>';
document.body.append(entryDialog);
function entryContextDetails(context, weightedScore){
 const assessment=context?.entryChecks;
 const score=Number.isFinite(weightedScore)?weightedScore+'/100':'Awaiting six current scores';
 const high=context?.athGuard?.priorHigh,g=context?.athGuard?.technicalGrade;
 const gate='<p>All-time-high entry rule: technical grade strictly above 85. Historical reference high: '+esc(Number.isFinite(high)?money(high):'Unavailable')+' · verified grade: '+esc(Number.isFinite(g)?g.toFixed(2)+'/100':'Unavailable')+'</p>';

 if(!assessment)return '<p>Weighted entry score · '+score+'</p>'+gate;
 const {atrPct,roomPct,resistance,market,sectorETF}=assessment;
 const atr=Number.isFinite(atrPct)?atrPct.toFixed(2)+'% daily ATR · '+
   (atrPct>=1?'At least 1% daily range':atrPct*Math.sqrt(5)>=1?'1% within estimated five-day range':'Below 1% estimated five-day range'):'Unavailable';
 const room=Number.isFinite(roomPct)?roomPct.toFixed(2)+'% to '+money(resistance)+' · '+
   (roomPct>=1?'At least 1% room':'Less than 1% room'):Number.isFinite(atrPct)?'No overhead swing high found in the last 60 daily bars':'Unavailable';
 const benchmarks=Object.entries(market||{}).map(([symbol,bullish])=>symbol+' '+(bullish===null?'unavailable':bullish?'supportive':'not supportive'));
 if(!sectorETF)benchmarks.push('Sector benchmark unavailable');
 return '<p>Weighted entry score · '+score+'</p>'+gate+'<dl>'+
   '<dt>Volatility (ATR14)</dt><dd>'+esc(atr)+'</dd>'+
   '<dt>Market direction</dt><dd>'+esc(benchmarks.join(' · '))+'</dd>'+
   '<dt>Resistance distance</dt><dd>'+esc(room)+'</dd></dl>';
}
function renderEntryDetail(){
 const {stock}=entryDialog.dataset;
 const {state,rank,cause,checks,missing,context,weightedScore}=entryResult(stock);
 if(state==='position'||!checks?.length){
   $('entryTitle').textContent=stock;
   $('entryBreakdown').innerHTML='<span class="entryBadge '+state+'">'+(rank||entryNames[state])+'</span><p>'+esc(cause)+'</p>';
   if(state==='position'&&entryPerformanceData){
     const orders=openPerformanceOrders(entryPerformanceData.rows,'live').filter(row=>row.symbol===stock);
     if(orders.length)$('entryBreakdown').insertAdjacentHTML('beforeend',performanceOrdersList(orders));
   }
   return;
 }
 const event=context?.trigger||context?.invalidated;
 const confirmation=publishedScores[stock]?.['15M']?.confirmation;
 const plan=confirmation?.exitPlan;
 const exitDetails=plan?'<h3>'+(plan.strategy==='yearHigh'?'52-week high · 1% net target':plan.period==='daily'?'Saved daily exit plan':'Previous weekly exit plan')+
   '</h3><p class="small">Confirmed '+esc(changeTime.format(confirmation.time*1000))+'</p>'+
   '<p><strong>'+esc(exitTargetLabel(plan))+'</strong></p>'+
   (plan.reason?'<p class="small">'+esc(plan.reason)+'</p>':'')+
   (plan.period==='daily'?'<p class="small">Uses completed daily candles, 14-day ATR and nearby daily resistance.</p>':''):'';

 $('entryTitle').textContent=stock+' entry setup';
 $('entryBreakdown').innerHTML='<span class="entryBadge '+state+'">'+(rank||entryNames[state])+'</span>'+
   exitDetails+entryContextDetails(context,weightedScore)+'<h3>Why this status</h3><p>'+esc(cause)+'</p>'+
   (event?'<p class="small">'+(context.trigger?'15M breakout at ':'Breakout failed at ')+esc(chartTime(event.time))+
     ' · closed '+esc(money(event.close))+' · level '+esc(money(event.level))+'</p>':'')+
   '<h3>Conditions</h3><ul class="entryConditions">'+checks.map(({frame,reading,score,fresh,passed})=>{
     const grade=score===null?'No grade':scoreGrade(Math.round(score))[0]+' · '+score+'/100';
     const status=!fresh?'Data pending':passed?'Bullish':'Below Buy';
     return '<li><strong>'+frame+' ('+entryWeights[frame]+'%)</strong><span>'+esc(grade)+'</span><b>'+status+'</b>'+
       (reading?.time?'<small>Bar closed '+esc(chartTime(reading.time))+'</small>':'')+'</li>';
   }).join('')+'</ul>'+
   '<p><strong>Entry level</strong> '+esc(money(context?.level))+'</p>'+
   '<p class="small">Highest price of the prior 20 complete 15M candles. A breakout keeps its original level through the session. Updates with the published market scan.</p>'+
   '<h3>What’s missing</h3>'+(missing.length?'<ul class="entryMissing">'+[...new Set(missing)].map(item=>'<li>'+esc(item)+'</li>').join('')+'</ul>':
     '<p>All entry conditions are met.</p>');
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button[data-entry-stock]');
 if(!button)return;
 entryDialog.dataset.stock=button.dataset.entryStock;
 renderEntryDetail();
 if(!entryDialog.open)entryDialog.showModal();
});
function refreshEntryBadges(symbol){
 document.querySelectorAll('[data-entry-badge]').forEach(el=>{
   if(symbol&&el.dataset.entryBadge!==symbol)return;
   const button=el.firstElementChild;
   const {state,context,rank}=entryResult(el.dataset.entryBadge);
   button.className='entryBadge '+state;
   button.textContent=(rank||entryNames[state]);
   const target=el.querySelector('.entryTarget');
   target.textContent=entryBadgeTarget(el.dataset.entryBadge,state,context,el.hasAttribute('data-show-saved-plan'));
   target.hidden=!target.textContent;
 });
 if(entryDialog.open&&(!symbol||entryDialog.dataset.stock===symbol))renderEntryDetail();
}
function refreshEntryView(){
 if(!data)return;
 if(entryFilterEnabled()&&!settingsOpen&&!fxOpen&&!changesOpen&&!futuresOpen&&!document.body.classList.contains('detail-open')&&!entryDialog.open)update();
 else refreshEntryBadges();
}
setInterval(()=>{if(!document.hidden){refreshEntryView();renderEntryTrackerResults()}},60000);
function technicalScore(readings){
 const scores=readings.map(([,r])=>r?.score).filter(Number.isFinite);
 return scores.length?Math.round(scores.reduce((sum,n)=>sum+n,0)/scores.length):null;
}

const schwabGradeFrames=['5M','15M','30M','1H','4H','1D','1W','1Mo'];
function schwabGradePreviewButton(symbol){
 return '<p class="small"><button type="button" data-schwab-grade-preview="'+esc(symbol)+'">Compare Schwab and TOS-compatible grades</button></p>';
}
let schwabGradeDialog,schwabGradePreviewBusy=false;
function openSchwabGradeDialog(symbol){
 if(!schwabGradeDialog){
  schwabGradeDialog=document.createElement('dialog');
  schwabGradeDialog.style.cssText='max-width:640px;width:calc(100% - 32px);max-height:85vh;overflow:auto;border-radius:12px;padding:20px';
  schwabGradeDialog.innerHTML='<h3 data-preview-title></h3><p class="small">Read-only comparison. No orders, signals, positions or strategy settings are changed.</p><div role="status" data-preview-output></div><form method="dialog"><button>Close</button></form>';
  document.body.append(schwabGradeDialog);
 }
 schwabGradeDialog.querySelector('[data-preview-title]').textContent=symbol+' · Schwab / TOS-compatible grades';
 schwabGradeDialog.querySelector('[data-preview-output]').textContent='Checking Schwab historical data…';
 if(!schwabGradeDialog.open)schwabGradeDialog.showModal();
 return schwabGradeDialog.querySelector('[data-preview-output]');
}
async function previewSchwabGrades(symbol,extended=false,reference=null){
 if(schwabGradePreviewBusy||!/^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol))return;
 const output=openSchwabGradeDialog(symbol),token=schwabCardSession;
 if(!validSchwabSession(token)){output.textContent='Connect Schwab on this device before requesting the comparison.';return;}
 schwabGradePreviewBusy=true;
 const device=token.split('.')[0];
 try{
  // Honor the backend's shared historical-research lock. Retry only the
  // explicit busy response, serially and with a bounded backoff.
  let response;
  const retryDelays=[2000,4000,8000];
  for(let attempt=0;attempt<=retryDelays.length;attempt++){
   if(!schwabGradeDialog.open)return;
   if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device){output.textContent='Schwab session changed. Reopen the comparison.';return;}
   response=await fetch(schwabCardsOrigin+'/api/schwab/history-research',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},body:JSON.stringify(reference?{action:'technical-grade-replay-audit',symbol,referenceTime:reference.time,nativeGrades:reference.grades}:{action:extended?'technical-grade-extended-audit':'technical-grade-preview',symbol}),signal:AbortSignal.timeout(60000)});
   if(response.status!==429||attempt===retryDelays.length)break;
   output.textContent='Historical research is busy. Waiting for the current request to finish… (retry '+(attempt+1)+' of '+retryDelays.length+')';
   await new Promise(resolve=>setTimeout(resolve,retryDelays[attempt]));
  }
  if(!schwabGradeDialog.open)return;
  if(response.status===400){if(reference){const e=await response.json();output.textContent=e.error||'Invalid historical reference.';}else output.textContent='Schwab grade comparison is awaiting backend activation. Current published grades remain unchanged.';return;}
  if(response.status===401||response.status===409)throw Error('Connect or renew Schwab to compare grades.');
  if(response.status===429)throw Error('Historical research is still busy after three retries. Close this window and try again in a minute.');
  if(!response.ok)throw Error('Schwab historical grades temporarily unavailable.');
  const payload=await response.json();
  if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device){output.textContent='Schwab session changed. Reopen the comparison.';return;}
  const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
  if(extended||reference){
   if(payload.provider!=='Schwab'||payload.routingEligible!==false||payload.model!==(reference?'historical-eight-frame-research':'extended-chart-clock-research')||!payload.frames)throw Error('Unverified extended history response.');
   const date=t=>Number.isFinite(t)?esc(chartTime(t)):'—';
   const names=reference?schwabGradeFrames:['5M','15M','30M','1H','4H'];
   const sections=names.map(name=>{
    const frame=payload.frames[name];
    if(!frame||frame.routingEligible!==false||frame.status!=='research-only')return '<p>'+name+' · No verified returned history</p>';
    const val=v=>Number.isFinite(v)?esc(v.toFixed(2)):'—';
    const s=Array.isArray(frame.samples)?frame.samples.slice().reverse():[];
    const gap=Number.isFinite(frame.referenceGap)?'<p class="small"><strong>Thinkorswim reference: '+val(frame.nativeReference)+' · Gap: '+val(frame.referenceGap)+' · '+(frame.withinOnePoint?'Within one point':'Outside one point')+'</strong></p>':'';
    return '<section style="padding:8px 0;border-bottom:1px solid #9994"><strong>'+name+' · '+(reference?'Historical research score: ':'Extended-history research score: ')+val(frame.score)+'/100</strong><p class="small">Last completed clock interval: '+date(frame.time)+' · Actual buckets: '+esc(frame.bars??0)+' · Outside-session records: '+esc(frame.outsideSessionRecords??0)+'</p>'+gap+
     (frame.components?'<p class="small">'+Object.entries(frame.components).map(([k,v])=>esc(k)+': '+esc(v??'—')).join(' · ')+'</p>':'')+
     '<p class="small"><strong>Recent completed candles (newest first)</strong></p>'+
     s.map(b=>'<p class="small">'+date(b.start)+' → '+date(b.end)+' · C '+val(b.close)+' · V '+esc(b.volume??'—')+' · '+esc(b.sourceBars??0)+' returned source records</p>').join('')+'</section>';
   }).join('');
   const replayControls='<div style="padding:8px 0"><label>Replay comparison time (Eastern, YYYY-MM-DDTHH:MM)<input type="text" data-replay-time placeholder="2026-12-28T15:08" value="'+esc(reference?.time??'')+'"></label><label>Optional native TOS scores, comma separated in order 5M, 15M, 30M, 1H, 4H, 1D, 1W, 1Mo<input type="text" data-replay-grades placeholder="8 scores" value="'+esc(reference?.grades?.join(',')??'')+'"></label><button type="button" data-schwab-replay-audit="'+esc(symbol)+'">Replay all eight timeframes (read-only)</button><p data-replay-error class="small"></p></div>';
   const report=reference?'<p class="small"><strong>'+esc(payload.withinOnePointCount??0)+'/'+esc(payload.comparisonCount??0)+' supplied grades within one point</strong> · Native candle timestamps require independent verification.</p>':'';
   output.innerHTML='<p class="small">'+(reference?'Schwab historical eight-timeframe research':'Schwab extended-history research')+' · As of '+date(payload.asOf)+'</p><p>Read-only. Overnight coverage can be incomplete. No published grades, notifications, or trading inputs are changed.</p><button type="button" data-schwab-grade-preview="'+esc(symbol)+'">Back to regular-session comparison</button>'+replayControls+report+sections;
   return;
  }
  if(payload.provider!=='Schwab'||payload.routingEligible!==false||payload.model!=='current-directional'||!payload.frames)throw Error('Unverified Schwab grade response.');
  const date=t=>Number.isFinite(t)?esc(chartTime(t)):'—';
  const rows=schwabGradeFrames.map(frame=>{
   const r=payload.frames[frame]||{}, published=publishedScores[symbol]?.[frame],g=r.grade;
   const verified=r.provider==='Schwab'&&r.fresh===true&&r.status==='ready'&&Number.isFinite(g?.score)&&g.score>=0&&g.score<=100;
   const match=verified&&published?.time===r.time&&published?.weights?.RSI===10&&published?.weights?.['Room to resistance']===15&&Number.isFinite(published?.score);
   const desc=verified?g.score.toFixed(2)+'/100':r.status==='stale'?'Stale':'Insufficient verified history';
   const tos=r.tosGrade;
   const tosVerified=verified&&payload.tosComparison?.model==='tos-compatible-rfmodel'&&payload.tosComparison?.routingEligible===false&&tos?.nativeTosVerified===false&&tos.time===r.time&&Number.isFinite(tos.score)&&tos.score>=0&&tos.score<=100;
   const tosSummary='<p class="small">TOS-compatible grade (calculated from Schwab): '+(tosVerified?'<strong>'+tos.score.toFixed(2)+'/100</strong> · Difference vs Schwab current model: '+(tos.score-g.score).toFixed(2):'Not available')+'</p>';
   const tosDetails=tosVerified&&tos.components?'<details><summary>TOS-compatible indicator breakdown</summary><dl>'+Object.entries(tos.components).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v??'Unavailable')+'</dd>').join('')+'</dl></details>':'';
   // Chart-clock candidates are diagnostic only, not the published or routing grade.
   const audit=payload.intradayAudit?.[frame];
   const safeAudit=audit?.routingEligible===false;
   const validSeries=series=>safeAudit&&series?.routingEligible===false&&Array.isArray(series.samples);
   const renderAudit=(series,label)=>{
    if(!validSeries(series))return '';
    const n=v=>Number.isFinite(v)?esc(v.toFixed(2)):'—';
    const latest=series.samples.at(-1);
    const score=latest?.status==='ready'&&Number.isFinite(latest.score)&&latest.score>=0&&latest.score<=100?n(latest.score)+'/100':'Unavailable';
    return '<p class="small"><strong>'+label+': '+score+'</strong> · Last completed: '+date(latest?.end)+' · '+esc(series.sourceResolution??'—')+' source</p>'+
      series.samples.map(bar=>'<p class="small">'+date(bar.start)+' → '+date(bar.end)+' · O '+n(bar.open)+' H '+n(bar.high)+' L '+n(bar.low)+' C '+n(bar.close)+' · V '+esc(Number.isFinite(bar.volume)?bar.volume:'—')+' · '+esc(bar.bars??0)+' bars · Grade '+n(bar.score)+'</p>'+
        (bar.components?'<details><summary>Indicator scores at this close</summary><dl>'+Object.entries(bar.components).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v??'—')+'</dd>').join('')+'</dl></details>':'')).join('');
   };
   const clock=validSeries(audit?.clockAligned)?audit.clockAligned.samples.at(-1):null;
   const clockScore=clock?.status==='ready'&&Number.isFinite(clock.score)&&clock.score>=0&&clock.score<=100?clock.score.toFixed(2)+'/100':'Unavailable';
   const clockComponents=clock?.status==='ready'&&clock?.components?'<p class="small"><strong>Latest chart-clock indicator breakdown ('+date(clock.end)+')</strong> · '+Object.entries(clock.components).map(([k,v])=>esc(k)+': '+esc(v??'Unavailable')).join(' · ')+'</p>':'';
   const clockSummary=clock?'<p class="small"><strong>TOS chart-clock candidate: '+esc(clockScore)+'</strong> · '+date(clock.end)+' · Compare only with this candle close.</p>'+clockComponents:'';
   const research=safeAudit&&audit?.providerClockResearch?.status==='research-only'&&audit.providerClockResearch.routingEligible===false?audit.providerClockResearch:null;
   const researchDetails=research?'<details><summary>Provider-record sequence (research only; includes exceptional prints)</summary><p class="small">This is not an exchange-session-verified grade and cannot be used for routing. Last closed chart-clock interval: '+date(research.time)+' · '+esc(research.bars??0)+' actual buckets · '+esc(research.outsideSessionRecords??0)+' out-of-session records · Research grade: '+(Number.isFinite(research.score)?esc(research.score.toFixed(2))+'/100':'Unavailable')+'</p>'+
      (research.components?'<p class="small">'+Object.entries(research.components).map(([k,v])=>esc(k)+': '+esc(v??'Unavailable')).join(' · ')+'</p>':'')+
      (Array.isArray(research.samples)?research.samples.map(b=>'<p class="small">'+date(b.start)+' → '+date(b.end)+' · H '+esc(b.high??'—')+' L '+esc(b.low??'—')+' C '+esc(b.close??'—')+' · V '+esc(b.volume??'—')+' · Source records '+esc(b.sourceBars??0)+' · Outside session '+esc(b.outsideSessionRecords??0)+'</p>').join(''):'')+'</details>':'';
   const auditDetails=safeAudit?clockSummary+'<details><summary>Compare exact candle boundaries and prior grades</summary>'+
      renderAudit(audit.marketOpen,'Market-open alignment')+renderAudit(audit.clockAligned,'TOS default chart-clock alignment')+'</details>'+researchDetails:'';
   const details=verified&&g.components?'<details><summary>Schwab indicator breakdown</summary><dl>'+Object.entries(g.components).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v??'Unavailable')+'</dd>').join('')+'</dl></details>':'';
   return '<section style="padding:8px 0;border-bottom:1px solid #9994"><strong>'+frame+' · '+desc+'</strong><p class="small">Schwab close: '+date(r.time)+' · Expected: '+date(r.expectedClose)+' · Continuous bars: '+esc(r.contiguousBarCount??'—')+'</p><p class="small">Published Yahoo grade: '+(Number.isFinite(published?.score)?published.score.toFixed(2)+'/100 · '+date(published.time):'—')+(match?' · Difference: '+(g.score-published.score).toFixed(2):' · Not directly comparable (model or close differs)')+'</p>'+tosSummary+details+tosDetails+auditDetails+'</section>';
  }).join('');
  output.innerHTML='<p class="small">Schwab source · Regular-session closed candles · As of '+date(payload.asOf)+'</p><p class="small">TOS-compatible values are calculated from Schwab, not read from Thinkorswim. Native chart parity is not yet independently verified. For 1H and 4H, compare the chart-clock candidate when TOS uses clock-aligned candles. Existing published scores and trading remain unchanged.</p><button type="button" data-schwab-extended-audit="'+esc(symbol)+'">Check extended / overnight candle history (read-only)</button>'+rows;
 }catch(error){output.textContent=error.message||'Schwab grade comparison unavailable.';}
 finally{schwabGradePreviewBusy=false;}
}
document.addEventListener('click',event=>{
 const replay=event.target.closest('[data-schwab-replay-audit]');
 if(replay){event.preventDefault();
  const time=schwabGradeDialog.querySelector('[data-replay-time]').value.trim();
  const raw=schwabGradeDialog.querySelector('[data-replay-grades]').value.trim();
  const parts=raw?raw.split(',').map(v=>v.trim()):[];
  const grades=raw?parts.map(Number):null;
  const error=schwabGradeDialog.querySelector('[data-replay-error]');
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(time)||(grades&&(grades.length!==8||parts.some(v=>!v)||grades.some(v=>!Number.isFinite(v)||v<0||v>100)))){error.textContent='Enter an Eastern time and either eight valid grades or leave grades blank.';return;}
  previewSchwabGrades(replay.dataset.schwabReplayAudit,true,{time,grades});return;
 }
 const extended=event.target.closest('[data-schwab-extended-audit]');
 if(extended){event.preventDefault();previewSchwabGrades(extended.dataset.schwabExtendedAudit,true);return;}
 const button=event.target.closest('[data-schwab-grade-preview]');
 if(button){event.preventDefault();previewSchwabGrades(button.dataset.schwabGradePreview);}
});

function scoreBox(symbol,expanded=false){
 const readings=scoreReadings(symbol),score=technicalScore(readings);
 if(score===null)return '<span class="technicalGrade unavailable">Technical grade · Awaiting data</span>'+(expanded?schwabGradePreviewButton(symbol):'');
 const available=readings.filter(([,r])=>Number.isFinite(r?.score));
 const [label,tone]=scoreGrade(score);
 const summary='<span class="technicalGrade '+tone+'"><small>Technical grade</small><strong>'+label+' · '+score+'/100</strong><small>'+available.length+'/'+readings.length+' selected timeframes scored</small></span>';
 if(!expanded)return summary;

 return summary+'<p class="small">Selected timeframes count equally. Scores measure completed candles. Current published technical-grade candles use Yahoo Finance; Schwab live quotes are a separate feed. Compare grades only at the same candle close and model. Missing volume is scored as neutral.</p>'+readings.map(([frame,r])=>{
   if(!r)return '<p>'+frame+' · Insufficient data</p>';
   const n=Math.round(r.score),[grade,color]=scoreGrade(n);
   const weights=Object.entries(r.weights||scoreWeights);
   const model=r.weights?.RSI===10&&r.weights?.['Room to resistance']===15?'Current directional model':r.weights?.RSI===15||!r.weights?'Legacy model':'Other model';
   const source=r.provider==='Schwab'?'Schwab':'Yahoo Finance';
   const dmi=Number.isFinite(r.adx)?'<p class="small">ADX '+r.adx+' · '+'+DI '+r.plusDI+' · −DI '+r.minusDI+'</p>':'';
   return '<details class="scoreBreakdown"><summary class="'+color+'">'+frame+' · '+grade+' · '+n+'/100</summary><p class="small">Bar closed '+esc(chartTime(r.time))+' · OHLCV: '+esc(source)+' · '+esc(model)+'</p>'+dmi+'<dl>'+weights.map(([name,weight])=>'<dt>'+name+' ('+weight+'%)</dt><dd>'+esc(r.components[name]??'Unavailable')+'</dd>').join('')+'</dl></details>';
 }).join('')+schwabGradePreviewButton(symbol);
}
const strategyNames={call:'Covered Call',put:'Cash-Secured Put'};
let strategyHorizon=14;
try{
 const saved=Number(localStorage.getItem('rf-option-horizon'));
 if([7,14,30].includes(saved))strategyHorizon=saved;
}catch{}
const strategyDate=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'});
function nextEarnings(stock,today=strategyDate.format(new Date())){
 if(stock.earnings?.date>=today)return stock.earnings;
 const cnn=stock.cnn;
 if(cnn?.nextDate>=today)return {date:cnn.nextDate,source:cnn.url,status:'Reported',provider:'CNN Markets'};
 return null;
}
const unitScore=x=>Math.max(0,Math.min(1,x));
function strategyEvaluation(kind, stock, quote, technical, horizon, today=strategyDate.format(new Date())){
 const price=quote?.price??stock.price;
 const weeks=(quote?.weeklyRanges||stock.weeklyRanges)?.weeks||[];
 const valid=weeks.filter(w=>Number.isFinite(w.low)&&w.low>0&&Number.isFinite(w.high)&&w.high>=w.low);
 const recent=valid.slice(0,2);
 if(!Number.isFinite(technical)||!(price>0)||recent.length<2)return null;
 const call=kind==='call';
 const low=Math.min(...recent.map(w=>w.low)),high=Math.max(...recent.map(w=>w.high));
 const position=high>low?unitScore((price-low)/(high-low)):.5;
 const widths=weeks.slice(1).filter(w=>valid.includes(w)).map(w=>100*(w.high-w.low)/((w.low+w.high)/2)).sort((a,b)=>a-b);
 const middle=Math.floor(widths.length/2);
 const median=widths.length?(widths[middle]+widths[Math.floor((widths.length-1)/2)])/2:null;
 const earnings=nextEarnings(stock,today);
 const days=earnings?Math.round((Date.parse(earnings.date)-Date.parse(today))/86400000):null;
 const timing=days===null?.25:days<=horizon?0:days<=horizon+7?.65:1;
 const currency=quote?.currency||stock.settled?.currency||'USD';
 const part=(label,value,max,note)=>({label,points:Math.round(value*max*10)/10,max,note});
 const factors=[
   part('Technical setup',call?unitScore(1-Math.abs(technical-60)/55):technical/100,35,
        'Technical grade '+technical+'/100. '+(call?'Neutral to moderately bullish scores receive the most points.':'Higher bullish scores receive more points.')),
   part('Position in recent range',call?position:unitScore(1-Math.abs(position-.30)/.65),20,
        money(low,currency)+' to '+money(high,currency)+' across two reported weeks. '+(call?'Prices near the upper end receive more points.':'A pullback near the lower third receives the most points.')),
   part('Weekly price swings',median===null?.25:unitScore(1-(median-3)/12),15,
        median===null?'Completed weekly range history is unavailable.':'Median range '+median.toFixed(1)+'% across '+widths.length+' prior reported weeks. Wider swings reduce this score.'),
   part('Upcoming earnings',timing,30,earnings?
        rankingDate(earnings.date)+' · '+(earnings.status||'Scheduled')+' · '+days+' calendar '+(days===1?'day':'days')+' away. '+(days<=horizon?'Inside the screening window.':days<=horizon+7?'Within one week after the screening window.':'Outside the screening window.'):
        'No upcoming date available. This earns limited points.')
 ];
 return {score:Math.round(factors.reduce((sum,f)=>sum+f.points,0)),factors};
}
function optionEvaluation(symbol,kind){
 return strategyEvaluation(kind,data.stocks[symbol],quotes.get(symbol)?.value,
                           technicalScore(scoreReadings(symbol)),strategyHorizon);
}
function strategyButtons(symbol){
 return Object.entries(strategyNames).map(([key,label])=>{
   const score=optionEvaluation(symbol,key)?.score;
   return '<button class="strategyBox '+key+'" data-strategy="'+key+'" data-stock="'+esc(symbol)+'"><span>'+label+'</span><strong>'+esc(score==null?'—':score+'/100')+'</strong></button>';
 }).join('');
}
function strategyBoxes(symbol){
 return '<div class="strategyBoxes" data-strategy-boxes="'+esc(symbol)+'">'+strategyButtons(symbol)+'</div>';
}
function renderStrategyBoxes(symbol){
 if(!data)return;
 document.querySelectorAll('[data-strategy-boxes]').forEach(el=>{
   if(!symbol||el.dataset.strategyBoxes===symbol){
     el.querySelectorAll('[data-strategy]').forEach(button=>{
       const score=optionEvaluation(el.dataset.strategyBoxes,button.dataset.strategy)?.score;
       button.querySelector('strong').textContent=score==null?'—':score+'/100';
     });
   }
 });
 if(strategyDialog.open && (!symbol||symbol===strategyDialog.dataset.stock))renderStrategyDetail();
}
const strategyDialog=document.createElement('dialog');
strategyDialog.className='strategyDialog';
strategyDialog.setAttribute('aria-labelledby','strategyTitle');
strategyDialog.innerHTML='<form method="dialog"><button class="strategyClose" aria-label="Close">×</button></form><h2 id="strategyTitle"></h2><label>Screening window <select id="strategyHorizon"><option value="7">7 days</option><option value="14">14 days</option><option value="30">30 days</option></select></label><div id="strategyBreakdown"></div>';
document.body.append(strategyDialog);
function renderStrategyDetail(){
 const {stock,kind}=strategyDialog.dataset;
 const result=optionEvaluation(stock,kind);
 $('strategyTitle').textContent=stock+' · '+strategyNames[kind];
 $('strategyHorizon').value=String(strategyHorizon);
 const body=$('strategyBreakdown');
 body.innerHTML=result?'<p class="strategyTotal '+kind+'">'+result.score+'/100</p><ul class="strategyFactors">'+result.factors.map(f=>'<li><strong>'+esc(f.label)+'</strong><b>'+f.points+' / '+f.max+'</b><p>'+esc(f.note)+'</p></li>').join('')+'</ul>':
   '<p>Awaiting a technical grade, a stock price, and two weekly ranges.</p>';
 body.insertAdjacentHTML('beforeend','<p class="small">Stock-level screen. Contract pricing, implied volatility, liquidity, strike and expiration require an options-chain check.</p>');
}
$('strategyHorizon').onchange=event=>{
 strategyHorizon=Number(event.target.value);
 try{localStorage.setItem('rf-option-horizon',String(strategyHorizon))}catch{}
 if(strategySortKind())refreshGradeOrder();else renderStrategyBoxes();
};
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-strategy]');
 if(!button)return;
 strategyDialog.dataset.stock=button.dataset.stock;
 strategyDialog.dataset.kind=button.dataset.strategy;
 renderStrategyDetail();
 if(!strategyDialog.open)strategyDialog.showModal();
});
function renderScoreBoxes(symbol){
 renderStrategyBoxes(symbol);
 if(data)refreshEntryBadges(symbol);
 document.querySelectorAll('[data-scorecard]').forEach(el=>{
   if(!symbol||el.dataset.scorecard===symbol)el.innerHTML=scoreBox(el.dataset.scorecard,el.hasAttribute('data-expanded'));
 });
}
function strategySortKind(){
 const ordering=$('ordering').value;
 if(ordering.startsWith('coveredCall'))return 'call';
 if(ordering.startsWith('cashPut'))return 'put';
 return null;
}
function refreshGradeOrder(symbol){
 const sorting=$('ordering').value.startsWith('technical')||technicalFilterEnabled()||strategySortKind();
 if(data&&sorting&&!settingsOpen&&!fxOpen&&!changesOpen&&!futuresOpen&&!sectorsOpen){update();renderStrategyBoxes(symbol)}
 else renderScoreBoxes(symbol);
}
function refreshScoreIndex(force=false){
 if(scoreIndexRequest)return scoreIndexRequest;
 scoreIndexRequest=loadUpdateJSON(signalFeed+'scorecards.json?entry=1&v='+(force?Date.now():Math.floor(Date.now()/300000)))
   .then(scores=>{
     publishedScores=scores;
     scoreIndexLoaded=true;
     scoreIndexError=false;
     refreshEntryBadges();
     if(entryFilterEnabled()&&!technicalFilterEnabled()&&!$('ordering').value.startsWith('technical')&&!strategySortKind())refreshEntryView();
     else refreshGradeOrder();
   },()=>{scoreIndexError=true})
   .finally(()=>{scoreIndexRequest=null;renderEntryTrackerResults()});
 return scoreIndexRequest;
}
refreshScoreIndex();
setInterval(()=>{if(!document.hidden)refreshScoreIndex()},300000);
const gradeAlertModes={neutralBuy:'Neutral to Buy or Strong Buy',any:'Any technical grade change',buy:'Buy or Strong Buy only',sell:'Sell or Strong Sell only'};
let gradeAlertMode='neutralBuy',allowMultipleDaily=false,notifyNoChanges=false;
try{
 const savedMode=localStorage.getItem('rf-grade-alert-mode');
 if(Object.hasOwn(gradeAlertModes,savedMode))gradeAlertMode=savedMode;
}catch{}
try{allowMultipleDaily=localStorage.getItem('rf-alert-multiple-daily')==='yes'}catch{}
try{notifyNoChanges=localStorage.getItem('rf-alert-no-changes')==='yes'}catch{}
let independentV4=false;
try{independentV4=localStorage.getItem('rf-independent-alerts')==='yes'}catch{}
function independentToggle(){
 return '<label><input type="checkbox" id="independentAlerts" '+(independentV4?'checked':'')+'> Notify me when V4 analyzes a candidate</label><p class="small" id="independentAlertStatus">'+(alertsEnabled?'One alert per symbol per day unless multiple signals are enabled.':'Enable device notifications in Settings to receive alerts.')+'</p>';
}
function adaptiveMarkup(d){
 const pct=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—';
  const table=(headers,values)=>'<div class="performanceScroll"><table><thead><tr>'+headers.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+values.map(row=>'<tr>'+row.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 const a=d.latest,f=d.forward,r=d.results;
 const stale=d.missing?.length||Date.now()/1000-d.asOf>86400*3.5;
 const symbols=rows=>esc(rows.map(x=>x.symbol).join(', ')||'None');
 return '<p><strong>'+(stale?'Delayed report · ':'')+esc(a.date)+' · '+esc(a.regime)+'</strong></p>'+
 '<p>Paper tracking · '+esc(f.status)+' · Net '+pct(f.net)+' · Drawdown '+pct(f.drawdown)+'</p>'+
 '<p>Latest weekly targets · '+esc(d.weekly.date)+' · '+symbols(d.weekly.picks)+'</p>'+
 '<p>Close preview · '+esc(String(d.coverage))+' screened · '+esc(String(a.watch.length))+' setups · '+pct(a.exposure)+' proposed exposure</p>'+
 '<p><strong>'+symbols(a.picks)+'</strong></p>'+
 '<details><summary>Candidate probabilities and decisions</summary>'+
 table(['Stock','Setup','Est. win','Est. net','Weight','Decision'],a.watch.map(x=>[x.symbol,x.setups.join(', '),pct(x.probability),pct(x.expected),pct(x.weight),x.reason]))+
 '<p>Screened universe · '+esc(d.universe.join(', '))+'</p></details>'+
 '<h4>Historical simulation · '+esc(d.first)+' to '+esc(d.last)+'</h4>'+
 table(['Test','Annualized','5 months','Max drawdown'],[['V4.1',r.base],['Higher costs',r.stress],...(r.fortnight?[['Every two weeks',r.fortnight],['Two weeks · higher costs',r.fortnightStress]]:[]),['SPY',r.SPY]].map(([k,x])=>[k,pct(x.cagr),pct(x.fiveMonths),pct(x.drawdown)]))+
 '<p>'+pct(d.winRate)+' profitable stock-weeks out of '+esc(String(d.observations))+' selected. Includes repeat holdings.</p>'+
 '<details><summary>How this test works</summary><p>Five models refit quarterly. Six overlapping setups. Estimated net return uses calibrated odds and historical average gains and losses. Weekly decisions at the final session close, simulated at the next open. Yahoo adjusted prices, current universe with survivorship bias. Costs of 0.10% or 0.30% per side on turnover. SPY is fully invested. Simulated results do not guarantee returns.</p></details>';
}
async function refreshAdaptive(){
 const node=settingsPanel.querySelector('#adaptiveReport');
 if(!node||document.hidden||!settingsOpen)return;
 try{
  const r=await fetch('https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-adaptive/adaptive.json?slot='+Math.floor(Date.now()/300000),{cache:'no-store',signal:AbortSignal.timeout(15000)});
  if(!r.ok)throw Error();
  const d=await r.json();
  if(node.isConnected&&node.dataset.stamp!==String(d.asOf)){node.innerHTML=adaptiveMarkup(d);node.dataset.stamp=String(d.asOf)}
 }catch{node.textContent='Portfolio report unavailable. Refresh to retry.';delete node.dataset.stamp}
}
setInterval(refreshAdaptive,300000);
function trendPanel(){
 return '<section class="independentV4"><h3>V4.1 · Adaptive</h3><p class="small">Weekly research · No Schwab orders</p><p><a href="https://rankfolio-quotes.onrender.com/api/schwab/settings">V4.1 live settings and private paper scorecard</a></p><p class="small">Intraday simulation uses fresh Schwab quotes on the prior close’s shortlist. Weekly results below exclude intraday trades.</p><div id="adaptiveReport" role="status">Loading V4.1…</div></section><section class="independentV4"><h3>V4 · Trend portfolio</h3><p class="small">End-of-day research · Paper only · 40% annual comparison target</p><div id="trendReport" role="status">Loading portfolio…</div></section>';
}
function trendMarkup(d){
 const pct=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—';
 const a=d.results.AI,f=d.forward;
 const keys=['AI','Momentum','SPY','Stress'];
 const labels=['Five models','Momentum','SPY','Higher costs'];
 const table=(headers,values)=>'<div class="performanceScroll"><table><thead><tr>'+headers.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+values.map(row=>'<tr>'+row.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 const picks=d.latest.picks.map(p=>[p.symbol,p.sector,pct(p.weight),String(p.rank)]);
 const metric=(name,x)=>'<div class="tile">'+esc(name)+'<strong>'+pct(x)+'</strong></div>';
 const val=Object.keys(a.years);
 return '<p><strong>'+esc(f.status)+'</strong> · As of '+esc(d.last)+' · '+d.coverage+' stocks</p>'+
 '<div class="monitorTiles">'+metric('Forward return',f.net)+metric('Forward drawdown',f.drawdown)+'</div>'+
 '<p>Recorded weekly plans: '+Object.keys(f.ledger).length+'. Paper fills use the next session open. Daily rankings are indicative between weekly decisions.</p>'+
 '<details><summary>Daily research list · '+picks.length+' stocks · '+pct(d.latest.exposure)+' exposure</summary>'+
 table(['Stock','Sector ETF','Model weight','Rank / 100'],picks)+'<p>Rank is relative strength, not a probability. Unallocated capital stays in cash.</p></details>'+
 '<details><summary>Published forward decisions</summary>'+Object.entries(f.ledger).reverse().map(([dt,v])=>'<p>'+esc(dt)+' · '+v.picks.map(p=>esc(p.symbol)+' '+pct(p.weight)).join(', ')+'</p>').join('')+'</details>'+
 '<h4>Historical simulation · '+esc(d.first)+' – '+esc(d.last)+'</h4>'+
 '<div class="monitorTiles">'+metric('Annualized',a.cagr)+metric('Max drawdown',a.drawdown)+metric('Worst 252 sessions',a.worstYear)+metric('Windows ≥40%',a.rolling40)+'</div>'+
 '<p class="small">Windows overlap. A historical hit rate is not a probability of future returns.</p>'+
 table(['Portfolio','Annualized','5 months','Drawdown'],keys.map((k,i)=>[labels[i],pct(d.results[k].cagr),pct(d.results[k].fiveMonths),pct(d.results[k].drawdown)]))+
 '<details><summary>Year-by-year returns and data coverage</summary>'+
 table(['Year',...labels],val.map((y,i)=>[y+(i===0||i===val.length-1?'*':''),...keys.map(k=>pct(d.results[k].years[y]))]))+
 '<p>* Boundary years may be partial. Current stock list introduces survivorship bias. Excluded: '+(d.excluded.map(x=>esc(x)).join(', ')||'none')+'. Missing SPY dates: '+(d.skipped.map(x=>esc(x)).join(', ')||'none')+'.</p></details>'+
 '<details><summary>Portfolio rules</summary><p>Logistic regression, histogram boosting, LightGBM, XGBoost and CatBoost rank next-month relative performance. Half the weight goes to their average rank and half to 12-month momentum excluding the most recent month. Annual retraining uses resolved outcomes. Stocks must be above their 100-day average with positive momentum and at least $50M average daily turnover.</p><p>Up to ten positions, two per sector, capped at 10% each at weekly rebalance. Exposure falls as volatility rises and drops to one quarter of the normal budget below the SPY 200-day average. The test uses adjusted Yahoo prices, 0.10% per side or 0.30% under stress, zero cash yield and no leverage. Benchmark SPY is buy-and-hold.</p></details>';
}
async function refreshTrend(){
 const node=settingsPanel.querySelector('#trendReport');
 if(!node||document.hidden||!settingsOpen)return;
 try{
  const r=await fetch('https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-trend/trend.json?slot='+Math.floor(Date.now()/300000),{cache:'no-store',signal:AbortSignal.timeout(15000)});
  if(!r.ok)throw Error();
  const d=await r.json();
  if(node.isConnected&&node.dataset.stamp!==String(d.asOf)){node.innerHTML=trendMarkup(d);node.dataset.stamp=String(d.asOf)}
 }catch{node.textContent='Portfolio report unavailable. Refresh to retry.';delete node.dataset.stamp}
}
setInterval(refreshTrend,300000);
function independentPanel(){
 const privateView=currentV3Performance(),rows=privateView?.independent;
 const closed=rows?.filter(x=>x.outcome?.status==='Closed')||[];
 const open=rows?.filter(x=>x.outcome?.status==='Open')||[];
 const net=list=>money(list.reduce((a,x)=>a+x.outcome.net*100,0));
 const report=Array.isArray(rows)?'<p>'+ (privateView.v4.enabled?'Schwab paper tracking enabled':'Paper tracking off · enable V4 Schwab paper in trading settings')+'</p>'+
 '<div class="monitorTiles"><div class="tile">Closed / open<strong>'+closed.length+' / '+open.length+'</strong></div><div class="tile">Win rate<strong>'+(closed.length?(100*closed.filter(x=>x.outcome.net>0).length/closed.length).toFixed(1)+'%':'—')+'</strong></div><div class="tile">Realized<strong>'+net(closed)+'</strong></div><div class="tile">Open P/L<strong>'+net(open)+'</strong></div></div>'+
 '<details><summary>Paper records ('+rows.length+')</summary>'+rows.map(r=>'<p>'+esc(r.payload.symbol)+' · '+esc(r.payload.setup)+' · '+esc(r.outcome?.reason||r.outcome?.status||'Pending')+' · '+(Number.isFinite(r.outcome?.net)?r.outcome.net.toFixed(2)+'%':'—')+'</p>').join('')+'</details>':'<p>Connect Schwab to see private paper results.</p>';
 return '<section class="independentV4"><h3>V4 · Independent AI</h3><p class="small">Research only · No live orders</p>'+independentToggle()+'<div id="independentScan" role="status">Loading latest scan…</div><h4>Schwab paper trades</h4>'+report+'<p class="small">Modeled at $10,000 per entry. A 1% net target, 1.5% price stop and five-session limit apply to this paper test. <a href="'+schwabCardsOrigin+'/api/schwab/settings">Trading settings</a></p></section>';
}
function independentMarkup(d){
 const pct=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—';
 const now=Date.now()/1000;
 const fresh=now>=d.bar&&now-d.bar<900&&now<d.close;
 const stamp=new Date(d.bar*1000).toLocaleString('en-US',{timeZone:'America/New_York',dateStyle:'medium',timeStyle:'short'});
 const review=d.review;
 const rows=d.candidates.map(c=>{
   const reasons=[];
   if(c.p<.8)reasons.push('score below 80%');
   if(c.ev<.35)reasons.push('expected return below 0.35%');
   if(c.down< -2)reasons.push('downside estimate below −2%');
   if(c.room<1.5)reasons.push('insufficient resistance data or room');
   if(c.atr<=0||c.atr>4)reasons.push('volatility');
   if(!c.earningsClear)reasons.push('earnings near or unverified');
   return '<details><summary><strong>'+esc(c.symbol)+'</strong> · '+esc(c.setup)+' · '+pct(c.p*100)+'</summary><p class="small">Expected net '+pct(c.ev)+' · 10th percentile '+pct(c.down)+' · ATR '+pct(c.atr)+' · Room '+(c.room<0?'Unknown':pct(c.room))+'</p><p>'+ (c.eligible?'Passed model filters · Schwab verification required':'Filtered · '+reasons.join(', '))+'</p></details>'
 }).join('');
 return '<p><strong>'+(fresh?'Latest active scan':'Last completed scan')+'</strong> · '+stamp+' ET</p><p>'+d.scanned.length+' of '+d.universe+' stocks analyzed · '+d.candidates.length+' candidates · '+d.candidates.filter(c=>c.eligible).length+' passed model filters</p>'+
 '<details><summary>All analyzed symbols ('+d.scanned.length+')</summary><p>'+d.scanned.map(x=>esc(x)).join(', ')+'</p></details>'+
 (d.failed.length?'<p class="small">Missing or incomplete · '+d.failed.map(x=>esc(x)).join(', ')+'</p>':'')+
 '<h4>'+(fresh?'Candidates under review':'Candidates at last scan')+'</h4><div style="max-height:19rem;overflow:auto">'+(rows||'No setup detected.')+'</div>'+
 '<details><summary>Five-model validation</summary><p>'+review.first+' to '+review.last+' · '+review.tested+' test observations · '+review.selected.count+' non-overlapping qualifying trades · Mean net '+pct(review.selected.mean)+'</p><p class="small">Logistic regression, histogram boosting, LightGBM and CatBoost estimate win probability. XGBoost estimates return and downside. Scores use historical calibration. Historical screening excludes live spread and earnings checks. Current model training uses '+d.training+' observations and '+d.calibration+' calibration examples.</p></details>';
}
async function refreshIndependent(){
 const box=settingsPanel.querySelector('#independentScan');if(!box||document.hidden||!settingsOpen)return;
 try{
  const r=await fetch('https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/rankfolio-independent/independent.json?minute='+Math.floor(Date.now()/60000),{cache:'no-store',signal:AbortSignal.timeout(15000)});
  if(!r.ok)throw Error();
  const d=await r.json(),key=d.asOf+'-'+(Date.now()/1000<Math.min(d.close,d.bar+900));
  if(box.isConnected&&box.dataset.scan!==key){box.innerHTML=independentMarkup(d);box.dataset.scan=key}
 }catch{box.textContent='Latest independent scan unavailable. Retrying automatically.';delete box.dataset.scan}
}
setInterval(refreshIndependent,60000);
function alertFrequencySettings(){
 const options=Object.entries(gradeAlertModes).map(([mode,label])=>'<option value="'+mode+'" '+(mode===gradeAlertMode?'selected':'')+'>'+label+'</option>').join('');
 return '<fieldset class="scoreSettings"><legend>Signal notifications</legend>'+independentToggle()+'<label>Alert me for <select id="gradeAlertMode">'+options+'</select></label><label><input type="checkbox" id="multipleDailyAlerts" '+(allowMultipleDaily?'checked':'')+'> Allow multiple signals per stock per day</label><label><input type="checkbox" id="notifyNoChanges" '+(notifyNoChanges?'checked':'')+'> Notify me when there are no matching changes</label><p class="small">Technical grade changes are summarized per 30-minute market window. Each confirmed entry sends a separate alert when the scan publishes. Turn off multiple signals to include each stock at most once per Eastern Time day.</p></fieldset>';
}
function scoreSettings(){
 return '<fieldset class="scoreSettings"><legend>Technical grade timeframes</legend><button id="allScoreFrames">Select all</button> '+gradeFrames.map(f=>'<label><input type="checkbox" data-score-frame="'+f+'" '+(scoreFrames.includes(f)?'checked':'')+'> '+f+'</label>').join('')+'<p class="small">Select one or more. Grades use the average of the selected timeframes with enough history. Weekly and monthly grades use completed periods.</p></fieldset>';
}
function postDevice(action,subscription){
 return fetch(data.api+'/push/'+action,{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({...subscription.toJSON(),scoreFrames,allowMultipleDaily,gradeAlertMode,notifyNoChanges,independentV4}),signal:AbortSignal.timeout(15000)}).then(r=>{
   if(!r.ok){
     const error=Error(r.status===410?'Device subscription expired.':'The notification service could not complete this request.');
     error.status=r.status;
     throw error;
   }
 });
}
let preferenceSync=Promise.resolve();
function syncAlertFrames(report=false){
 if(!alertsEnabled||!data?.api||!navigator.serviceWorker)return;
 preferenceSync=preferenceSync.then(async()=>{
   if(!alertsEnabled)return;
   const registration=await navigator.serviceWorker.getRegistration();
   const subscription=await registration?.pushManager.getSubscription();
   if(!subscription)return;
   await postDevice('register',subscription);
   await syncFIGAlertBinding(true);
   await syncConnectionAlerts(true);
 }).catch(()=>{
   if(report){pushMessage='Could not sync notification settings. Reopen Settings to retry.';renderMonitor()}
 });
}
function saveScoreFrames(){
 try{localStorage.setItem('rf-score-frames',JSON.stringify(scoreFrames))}catch{}
 refreshGradeOrder();
 syncAlertFrames(true);
}

const archiveCache=new Map();
let monitorStatus=null,pushMessage='',settingsOpen=false,pushStatus=null;
const settingsPanel=document.createElement('section');
settingsPanel.hidden=true;
$('cards').before(settingsPanel);
settingsPanel.addEventListener('change',event=>{
 const input=event.target;
 if(input.id==='gradeAlertMode'){
   gradeAlertMode=input.value;
   try{localStorage.setItem('rf-grade-alert-mode',gradeAlertMode)}catch{}
   syncAlertFrames(true);
   return;
 }
 if(input.id==='independentAlerts'){
   independentV4=input.checked;
   try{localStorage.setItem('rf-independent-alerts',independentV4?'yes':'no')}catch{}
   const status=settingsPanel.querySelector('#independentAlertStatus');
   if(alertsEnabled){
    status.textContent='Updating notification settings…';
    preferenceSync=preferenceSync.then(async()=>{
     const reg=await navigator.serviceWorker.getRegistration(),sub=await reg?.pushManager.getSubscription();
     if(!sub)throw Error();
     await postDevice('register',sub);
     status.textContent=independentV4?'V4 candidate alerts enabled on this device.':'V4 candidate alerts disabled.';
    }).catch(()=>{status.textContent='Could not sync alerts. Check device notifications and try again.'});
   }
   return;
 }
 if(input.id==='notifyNoChanges'){
   notifyNoChanges=input.checked;
   try{localStorage.setItem('rf-alert-no-changes',notifyNoChanges?'yes':'no')}catch{}
   syncAlertFrames(true);
   return;
 }
 if(input.id==='multipleDailyAlerts'){
   allowMultipleDaily=input.checked;
   try{localStorage.setItem('rf-alert-multiple-daily',allowMultipleDaily?'yes':'no')}catch{}
   syncAlertFrames(true);
   return;
 }
 if(!input.dataset.scoreFrame)return;
 const checked=[...settingsPanel.querySelectorAll('[data-score-frame]:checked')];
 if(!checked.length){input.checked=true;return}
 scoreFrames=checked.map(el=>el.dataset.scoreFrame);
 saveScoreFrames();
});
const etDay=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',dateStyle:'short'});
function newestUpdate(values){
 return values.filter(v=>v&&Number.isFinite(new Date(v).getTime()))
   .reduce((latest,v)=>!latest||new Date(v)>new Date(latest)?v:latest,null);
}
const quoteChecks={
 stock:['/quote/AAPL','AAPL'],
 etf:['/quote/SPY','SPY'],
 future:['/futures/ES','E-mini S&P 500'],
};
const checkedQuotes={}, checkedQuoteSources={};
const schwabCheckSymbols={stock:'AAPL',etf:'SPY',future:'/ES'};
let publishedUpdates, dataCheckPending, lastDataCheck=0, lastReferenceCheck=0;
let historyCalendar={},historyRequest={},historyResult={},historyBusy=false,historyError='',historyPollStamp=0,historyReloaded=0;
const historicalLabels={'Snapshot prices through':'snapshotPricesThrough','Market Leaders':'rankings','Stock charts & price history':'stockHistory','ETF charts & price history':'etfHistory','Futures price history':'futuresHistory'};
function marketDay(value){return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)?value:new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(value));}
function sessionHealth(label,value,stamps,now=Date.now()/1000){
 const key=historicalLabels[label];if(!key)return null;
 const rows=historyCalendar[key==='futuresHistory'?'futures':'equities'];
 if(!Array.isArray(rows)||!rows.length||now<rows[0][1]||now>rows.at(-1)[2])return {label:'Calendar verification pending',color:'#4384bd'};
 const complete=rows.filter(r=>r[2]<=now),last=complete.at(-1),active=rows.some(r=>r[1]<=now&&now<r[2]);
 if(!last)return {label:'Calendar verification pending',color:'#4384bd'};
 const day=marketDay(value),expected=last[0],blue='#4384bd';
 if(day>expected)return {label:'Intraday source · awaiting close',color:blue};
 if(day===expected){
   const c=stamps.historyCoverage?.[key];if(c?.expected===expected&&c.total&&c.current<c.total)return {label:'Partial coverage · '+c.current+'/'+c.total,color:'#b7791f'};
   return {label:active?'Current · awaiting market close':'Current',color:'#16845b'};
 }
 if(Number(historyRequest.requestId||0)>Number(historyResult.requestId||0))return {label:'Refresh queued / processing',color:blue};
 const missed=complete.filter(r=>r[0]>day).length;
 if(missed===1&&now-last[2]<30*60)return {label:'Awaiting publication',color:blue};
 return missed>=2?{label:'Stale',color:'#dc2626'}:{label:'Needs refresh',color:'#b7791f'};
}
function historyPending(){return Number(historyRequest.requestId||0)>Number(historyResult.requestId||0)&&Date.now()/1000-Number(historyRequest.requestedAt||0)<3*3600;}
function historicalRefreshText(){
 if(historyBusy)return 'Submitting historical refresh request…';if(historyError)return historyError;
 if(historyPending())return 'Refresh queued / processing · independent publisher checks every 15 minutes. Verified datasets remain visible until publication.';
 if(Number(historyRequest.requestId||0)>Number(historyResult.requestId||0))return 'Refresh has not yet published. You can retry; last verified values retained.';
 if(historyResult.attemptedAt){const c=historyResult.coverage||{};const detail=Object.entries(c).map(([k,v])=>({snapshotPricesThrough:'Snapshot',stockHistory:'Stocks',etfHistory:'ETFs',futuresHistory:'Futures'}[k]||k)+': '+v.current+'/'+v.total).join(' · ');return (historyResult.state==='partial'?'Partial refresh · ':'Refresh published · ')+changeTime.format(historyResult.publishedAt*1000)+' · '+detail+(historyResult.notes?.length?' · '+historyResult.notes.join(' · '):'');}
 return 'Request verified historical stock, ETF and futures charts, snapshot and model rankings. Requests within 60 minutes share one job. Published after the independent data job finishes.';
}
function updateHistoricalControl(){const b=settingsPanel.querySelector('#refreshHistoricalButton'),p=settingsPanel.querySelector('#refreshHistoricalStatus');if(b){b.disabled=historyBusy||historyPending();b.textContent=historyPending()?'Historical refresh queued…':'↻ Refresh Historical Data & Rankings';}if(p)p.textContent=historicalRefreshText();}
async function pollHistoricalRefresh(force=false){
 if(!data||(!force&&Date.now()-historyPollStamp<60000))return;
 historyPollStamp=Date.now();const [q,r,c]=await Promise.allSettled([loadUpdateJSON(data.api+'/api/data-refresh/status'),loadUpdateJSON('history-refresh.json?v='+Math.floor(Date.now()/60000)),loadUpdateJSON('market-sessions.json?v='+Math.floor(Date.now()/3600000))]);
 if(q.status==='fulfilled')historyRequest=q.value;if(r.status==='fulfilled')historyResult=r.value;if(c.status==='fulfilled')historyCalendar=c.value;
 if(historyRequest.requestId&&historyResult.requestId>=historyRequest.requestId&&historyResult.publishedAt>historyReloaded){historyReloaded=historyResult.publishedAt;try{await reloadMarketSnapshot();publishedUpdates=data.dataUpdates;}catch{}}
 updateHistoricalControl();if(settingsOpen&&settingsView==='settings'){const panel=settingsPanel.querySelector('.dataUpdates');if(panel){panel.insertAdjacentHTML('afterend',renderDataUpdates());panel.remove();}}
}
async function requestHistoricalRefresh(){
 if(historyBusy||historyPending())return;if(!validSchwabSession(schwabCardSession)){historyError='Connect your RankFolio device to request a refresh.';updateHistoricalControl();return;}
 historyBusy=true;historyError='';updateHistoricalControl();try{
 const r=await fetch(data.api+'/api/data-refresh/request',{method:'POST',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(15000)});
 if(!r.ok)throw Error('Historical refresh could not be queued (HTTP '+r.status+').');historyRequest=await r.json();
 }catch(e){historyError=e.message||'Historical refresh unavailable.';}finally{historyBusy=false;updateHistoricalControl();await pollHistoricalRefresh(true);}
}
setInterval(()=>{if(!document.hidden)pollHistoricalRefresh()},60000);
window.addEventListener('pageshow',()=>pollHistoricalRefresh(true));

function rankingFreshness(value,now=new Date()){
 if(!value)return {label:'Unavailable',color:'#dc2626'};
 const day=(v)=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)?v:new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(v));
 if(!Number.isFinite(new Date(value).getTime()))return {label:'Unavailable',color:'#dc2626'};
 const start=Date.parse(day(value)+'T00:00:00Z'),end=Date.parse(day(now)+'T00:00:00Z');
 let days=0;
 if(historyCalendar.equities?.length&&day(value)>=historyCalendar.equities[0][0]&&day(now)<=historyCalendar.equities.at(-1)[0])days=historyCalendar.equities.filter(r=>r[0]>day(value)&&r[0]<=day(now)).length;else for(let t=start+86400000;t<=end&&days<3;t+=86400000){if(![0,6].includes(new Date(t).getUTCDay()))days++;}
 return days>=3?{label:'Stale',color:'#dc2626'}:days>=2?{label:'Needs refresh',color:'#b7791f'}:{label:'Current',color:'#16845b'};
}
function datasetHealth(label,stamp,stamps){
 const unavailable={label:'Unavailable',color:'#dc2626'}, stale={label:'Stale',color:'#dc2626'}, current={label:'Current',color:'#16845b'}, warning={label:'Needs refresh',color:'#b7791f'};
 if(!stamp)return unavailable;
 if(label==='Analyst refresh attempt'){
   const result=stamps.analystAttemptResult;
   if(!result?.total)return warning;
   if(!result.ratings||!result.targets)return {label:'Refresh failed',color:'#dc2626'};
   if(Math.min(result.ratings,result.targets)/result.total<.9)return {label:'Partial coverage',color:'#b7791f'};
   const age=rankingFreshness(stamp);return age.label==='Current'?{label:'Successful',color:'#16845b'}:age;
 }
 if(label==='Stock universe refresh attempt'){
   if(stamps.universeStatus==='fallback')return {label:'Cached fallback active',color:'#b7791f'};
   const health=rankingFreshness(stamp);
   return health.label==='Current'&&stamps.universeStatus==='alternate'?{label:'Alternate verified',color:'#16845b'}:health;
 }
 if(label==='Annual returns & CAGR'){
   const year=Number(new Intl.DateTimeFormat('en-US',{year:'numeric',timeZone:'America/New_York'}).format(new Date()));
   return Number(stamp)===year-1?current:stale;
 }
 const value=typeof stamp==='number'?new Date(stamp*1000):stamp;
 if(!Number.isFinite(new Date(value).getTime()))return unavailable;
 const historical=sessionHealth(label,value,stamps);if(historical)return historical;
 const windows={'ETF catalog':8,'ETF holdings & allocations':100,'Historical drawdown inputs':40,'Dividends, distributions & yield inputs':8,'Company profiles & reported earnings growth':8,'Earnings calendar':5,'Analyst ratings':5,'Analyst price targets':5};
 const limit=windows[label];
 let health=limit?(Date.now()-new Date(value).getTime()>limit*86400000?stale:current):rankingFreshness(value);
 const coverage=label==='Analyst ratings'?stamps.analystCoverage?.ratings:label==='Analyst price targets'?stamps.analystCoverage?.targets:label==='Earnings calendar'?stamps.earningsCoverage:null;
 if(coverage?.total&&coverage.fresh<coverage.total*.9&&health.label==='Current')health={label:'Partial coverage',color:'#b7791f'};
 return health;
}
let refreshAllState={running:false,message:'Refresh every ranked stock, built-in ETF, saved ETF and futures quote, plus the latest published datasets.'};
let fundamentalRefreshState={running:false,symbol:null,message:'Detailed Schwab instrument fundamentals and research grades. Background check every six hours.'};
const REFRESH_ALL_INTERVAL=30*60,QUOTE_SYNC_INTERVAL=120000;
let quoteSyncRequest=null,quoteSyncDevice='',quoteSyncLastStarted=null,quoteSyncLastDone=null,quoteSyncLastReport=null;
function quoteSyncText(now=Date.now()){
 const label='Quotes: every 2 minutes while the app is open';
 if(!validSchwabSession(schwabCardSession))return label+' · Awaiting Schwab connection.';
 if(quoteSyncRequest)return label+' · Synchronizing full universe…';
 if(quoteSyncLastStarted===null)return label+' · Awaiting first synchronization.';
 const next=Math.max(now,quoteSyncLastStarted+QUOTE_SYNC_INTERVAL);
 return label+(quoteSyncLastDone!==null?' · Last attempt: '+changeTime.format(quoteSyncLastDone):'')+
   (quoteSyncLastReport?' · '+quoteRefreshSummary(quoteSyncLastReport):'')+' · Next: '+changeTime.format(next)+'.';
}
function updateQuoteSyncStatus(){
 const label=settingsPanel.querySelector('#quoteSyncStatus');if(label)label.textContent=quoteSyncText();
}
function resetQuoteSyncDevice(device){
 if(quoteSyncDevice!==device){
   quoteSyncDevice=device;quoteSyncLastStarted=null;quoteSyncLastDone=null;quoteSyncLastReport=null;
 }
}
function recordQuoteSyncReport(device,started,report){
 if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device)return;
 resetQuoteSyncDevice(device);
 quoteSyncLastStarted=started;quoteSyncLastDone=Date.now();quoteSyncLastReport=report;
 updateQuoteSyncStatus();
}
async function checkQuoteSync(){
 if(document.hidden||!data||refreshAllState.running||fundamentalRefreshState.running||quoteSyncRequest||allQuotesRefreshing)return;
 if(!validSchwabSession(schwabCardSession)){updateQuoteSyncStatus();return;}
 const device=schwabCardSession.split('.')[0],started=Date.now();
 resetQuoteSyncDevice(device);
 if(quoteSyncLastStarted!==null&&started-quoteSyncLastStarted<QUOTE_SYNC_INTERVAL){updateQuoteSyncStatus();return;}
 const symbols=allQuoteSymbols(data,saved);
 if(!symbols.length)return;
 quoteSyncLastStarted=started;
 // Only the existing cache endpoint is used. No provider calls or scanner.
 quoteSyncRequest=(async()=>{
   let report;
   try{
     report=await refreshAllSchwabQuotes(symbols,()=>{},true);
     updateFullQuoteStamps(symbols,report,true);
   }catch(e){report={total:symbols.length,checked:0,cached:0,cacheOnly:true,retained:0,unavailable:0,error:e.message||'Quote synchronization failed'};}
   recordQuoteSyncReport(device,started,report);
 })();
 updateQuoteSyncStatus();
 try{await quoteSyncRequest;}finally{quoteSyncRequest=null;updateQuoteSyncStatus();}
}
async function checkMarketRefreshSchedules(){
 // A due comprehensive refresh takes precedence and also satisfies the quote cycle.
 await checkRefreshAllSchedule();
 await checkQuoteSync();
 if(!document.hidden)loadFundamentalIntelligence();
}
let refreshAllCalendar=[],refreshAllCalendarChecked=0,refreshAllCalendarBusy=false,refreshAllLastSlot=null,refreshAllLastCompleted=null;
// Sessions are UTC epoch seconds from the scanner's published exchange
// calendar, including holidays, DST and shortened sessions. No order job.
function refreshAllSlot(sessions,now){
 for(const range of sessions||[]){
   if(!Array.isArray(range)||range.length!==2)continue;
   const [start,end]=range;
   if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start)continue;
   if(now>=start&&now<end)return start+Math.floor((now-start)/REFRESH_ALL_INTERVAL)*REFRESH_ALL_INTERVAL;
 }
 return null;
}
function nextRefreshAllSlot(sessions,now){
 const candidates=[];
 for(const range of sessions||[]){
   if(!Array.isArray(range)||range.length!==2)continue;
   const [start,end]=range;
   if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start||end<=now)continue;
   const next=now<start?start:start+(Math.floor((now-start)/REFRESH_ALL_INTERVAL)+1)*REFRESH_ALL_INTERVAL;
   if(next<end)candidates.push(next);
 }
 return candidates.length?Math.min(...candidates):null;
}
function refreshAllScheduleText(now=Date.now()/1000){
 const sessions=refreshAllCalendar.length?refreshAllCalendar:(monitorStatus?.sessions||[]);
 const slot=refreshAllSlot(sessions,now),next=nextRefreshAllSlot(sessions,now);
 const status=slot!==null?'Market open':next!==null?'Market closed':'Awaiting exchange calendar';
 return 'Automatic: every 30 minutes during market hours · '+status+(next!==null?' · Next: '+changeTime.format(next*1000):'')+
   (refreshAllLastCompleted?' · Last completed attempt: '+changeTime.format(refreshAllLastCompleted):'')+'. Times Eastern.';
}
async function checkRefreshAllSchedule(){
 if(document.hidden||!data||refreshAllCalendarBusy)return;
 // Load the calendar independently of Settings, so every app tab can refresh.
 if(Date.now()-refreshAllCalendarChecked>=(refreshAllCalendar.length?15*60*1000:60*1000)||!refreshAllCalendarChecked){
   refreshAllCalendarChecked=Date.now();refreshAllCalendarBusy=true;
   try{
     const scan=await loadUpdateJSON(signalFeed+'status.json?v='+Math.floor(Date.now()/60000));
     if(Array.isArray(scan?.sessions)&&scan.sessions.some(r=>Array.isArray(r)&&r.length===2&&r.every(Number.isFinite)))refreshAllCalendar=scan.sessions;
   }catch{}finally{refreshAllCalendarBusy=false;}
 }
 if(document.hidden||!data)return;
 const slot=refreshAllSlot(refreshAllCalendar.length?refreshAllCalendar:(monitorStatus?.sessions||[]),Date.now()/1000);
 const label=settingsPanel.querySelector('#refreshAllSchedule');if(label)label.textContent=refreshAllScheduleText();
 if(slot===null||slot===refreshAllLastSlot||refreshAllState.running||fundamentalRefreshState.running)return;
 refreshAllLastSlot=slot;
 await refreshAllMarketData(true);
}
// Fifteen-second due checks and immediate catch-up when a suspended iPhone app resumes;
// the slot guard prevents repeats and avoids replaying missed slots.
setInterval(checkMarketRefreshSchedules,15000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)checkMarketRefreshSchedules()});
window.addEventListener('pageshow',checkMarketRefreshSchedules);
function renderRefreshAll(){
 return '<div class="monitorActions"><button type="button" id="refreshAllButton" '+(refreshAllState.running||fundamentalRefreshState.running?'disabled':'')+'>↻ '+(refreshAllState.running?'Refreshing all data…':'Refresh All')+'</button><button type="button" id="refreshFundamentalsButton" '+(refreshAllState.running||fundamentalRefreshState.running?'disabled':'')+'>↻ '+(fundamentalRefreshState.running?'Refreshing fundamentals…':'Refresh Fundamentals &amp; Grade')+'</button></div>'+
   '<div class="monitorActions"><button type="button" id="refreshHistoricalButton" '+(historyBusy||historyPending()?'disabled':'')+'>'+ (historyPending()?'Historical refresh queued…':'↻ Refresh Historical Data &amp; Rankings')+'</button></div><p id="refreshHistoricalStatus" class="small" role="status">'+esc(historicalRefreshText())+'</p>'+
   '<p id="refreshFundamentalsStatus" class="small" role="status">'+esc(fundamentalRefreshState.message)+'</p><div data-fig-settings>'+figSettingsMarkup()+'</div>'+
   '<p id="refreshAllStatus" role="status" aria-live="polite">'+esc(refreshAllState.message)+'</p>'+
   '<p id="quoteSyncStatus" class="small">'+esc(quoteSyncText())+'</p>'+
   '<p id="refreshAllSchedule" class="small">'+esc(refreshAllScheduleText())+'</p>'+
   '<progress id="refreshAllProgress" max="'+(refreshAllState.total||1)+'" value="'+(refreshAllState.checked||0)+'" '+(refreshAllState.running&&refreshAllState.total?'':'hidden')+'></progress>'+
   '<p class="small">Read-only. Manual refresh requests Schwab directly. The 2-minute quote synchronization uses the background Schwab cache; the 30-minute comprehensive refresh also reloads published rankings, calendars, analyst data and technical grades. The server keeps quotes updated while the app is closed; the app catches up on reopening. No scanner or orders.</p>';
}
function showRefreshAll(state){
 refreshAllState={...refreshAllState,...state};
 const button=settingsPanel.querySelector('#refreshAllButton'),status=settingsPanel.querySelector('#refreshAllStatus'),bar=settingsPanel.querySelector('#refreshAllProgress');
 if(button){button.disabled=refreshAllState.running||fundamentalRefreshState.running;button.textContent=refreshAllState.running?'↻ Refreshing all data…':'↻ Refresh All';}
 const fundamentalButton=settingsPanel.querySelector('#refreshFundamentalsButton');if(fundamentalButton)fundamentalButton.disabled=refreshAllState.running||fundamentalRefreshState.running;
 if(status)status.textContent=refreshAllState.message;
 if(bar){bar.max=refreshAllState.total||1;bar.value=refreshAllState.checked||0;bar.hidden=!(refreshAllState.running&&refreshAllState.total);}
}
function quoteRefreshSummary(r){
 return r.checked+'/'+r.total+' checked · '+(r.cacheOnly?r.cached+' from server Schwab cache':r.received+' returned by Schwab')+' · '+r.retained+' retained · '+r.unavailable+' unavailable'+
    (r.checked<r.total?' · '+(r.total-r.checked)+' not checked':'')+(r.error?' · '+r.error:'');
}
async function reloadMarketSnapshot(){
 const next=await loadUpdateJSON('market.json?v='+Date.now());
 if(!next?.stocks||!Object.keys(next.stocks).length||!next.funds||!next.futures||!Array.isArray(next.groups)||!Array.isArray(next.dates))throw Error('Invalid market snapshot');
 // Do not discard previously loaded catalogue ETFs, live quotes or recent futures.
 const oldStamp=Date.parse(data?.dataUpdates?.snapshot),newStamp=Date.parse(next.dataUpdates?.snapshot);
 if(Number.isFinite(oldStamp)&&(!Number.isFinite(newStamp)||newStamp<oldStamp))throw Error('Older market snapshot rejected');
 for(const [symbol,fund] of Object.entries(data.funds||{}))if(fund.fromCatalog&&!next.stocks[symbol]&&!next.funds[symbol])next.funds[symbol]=fund;
 for(const [root,old] of Object.entries(data.futures||{}))if(next.futures[root]&&old.time>next.futures[root].time)next.futures[root]=old;
 data={...data,...next};
 if(selected&&!instrument(selected)&&!futuresDetailActive())selected=Object.keys(data.stocks)[0]||'';
}
function updateFullQuoteStamps(symbols,report,automatic){
 if(!report?.received&&!report?.cached)return;
 for(const [key,group] of [['stock',Object.keys(data.stocks)],['etf',Object.keys(data.funds)],['future',Object.keys(data.futures).map(s=>'/'+s)]]){
   const eligible=group.filter(s=>symbols.includes(s));
   const values=eligible.map(s=>schwabCardPrices.get(s)?.value).filter(q=>validQuoteValue(q));
   if(values.length){
     checkedQuotes[key]=Math.max(...values.map(q=>q.at))/1000;
     checkedQuoteSources[key]='Schwab · '+(automatic?'server cached':'full refresh')+' · '+eligible.length+' instruments';
   }
 }
}
async function refreshAllMarketData(automatic=false){
 if(refreshAllState.running||fundamentalRefreshState.running||!data)return;
 showRefreshAll({running:true,checked:0,total:0,message:(automatic?'Automatic: ':'')+'Loading the latest published market datasets…'});
 const failures=[];
 let report=null;
 try{
   // If a quote-only sync is already in flight, manual/full refresh waits instead of failing.
   if(quoteSyncRequest)await quoteSyncRequest;
   try{await reloadMarketSnapshot();}catch{failures.push('market snapshot');}
   const symbols=allQuoteSymbols(data,saved);
   showRefreshAll({total:symbols.length,message:'Refreshing '+symbols.length+' instruments '+(automatic?'from the Schwab server cache':'directly from Schwab')+'…'});
   const quoteStarted=Date.now(),quoteDevice=schwabCardSession.split('.')[0];
   report=await refreshAllSchwabQuotes(symbols,r=>showRefreshAll({checked:r.checked,total:r.total,message:quoteRefreshSummary(r)}),automatic);
   recordQuoteSyncReport(quoteDevice,quoteStarted,report);
   showRefreshAll({message:quoteRefreshSummary(report)+' · Reloading published grades and reference data…'});
   // These functions only read existing published data. No scanner invocation.
   const checks=await Promise.allSettled([refreshMonitor(true),refreshScoreIndex(true),loadGradeHistory(true),loadEntryPerformance()]);
   if(checks[0].status==='rejected'||pushStatus===false)failures.push('monitor status');
   if(checks[1].status==='rejected'||scoreIndexError)failures.push('technical grades');
   if(checks[2].status==='rejected'||gradeHistoryError)failures.push('grade history');
   if(checks[3].status==='rejected'||entryPerformanceError)failures.push('scorecard');
   if(dataCheckPending)await dataCheckPending;
   updateFullQuoteStamps(symbols,report,automatic);
 }catch(e){failures.push(e.message||'refresh');}
 finally{
   const summary=report?quoteRefreshSummary(report):'Quote refresh did not complete.';
   refreshAllLastCompleted=Date.now();
   showRefreshAll({running:false,message:(automatic?'Automatic refresh: ':'Manual refresh: ')+summary+' · '+(failures.length?'Could not reload: '+failures.join(', '):'Latest published datasets reloaded')+'. Last valid values preserved. Provider timestamps may be unchanged outside market hours.'});
   if(settingsOpen)renderMonitor();else update();
 }
}

// Research grades are fetched from the owner-scoped, independently calculated
// FIG snapshot. No live signal or brokerage action is called.
let figRequest=null,figLastAttempt=0,figError='';
async function figAPI(action='snapshot',extra={}){
 if(!validSchwabSession(schwabCardSession))throw Error('Connect Schwab to view fundamental grades.');
 const device=schwabCardSession.split('.')[0];
 const response=await fetch(schwabCardsOrigin+'/api/schwab/fundamental-grades',{
   method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},
   body:JSON.stringify({action,...extra}),signal:AbortSignal.timeout(30000)});
 if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab device changed.');
 if(!response.ok)throw Error('Fundamental grade research unavailable.');
 return response.json();
}
async function loadFundamentalIntelligence(force=false){
 if(!data||!validSchwabSession(schwabCardSession))return;
 if(figRequest){if(!force)return figRequest;await figRequest;return loadFundamentalIntelligence(true);}
 const device=schwabCardSession.split('.')[0];
 if(!force&&figDevice===device&&Date.now()-figLastAttempt<120000)return;
 figLastAttempt=Date.now();
 figRequest=(async()=>{
   try{
     const payload=await figAPI(force?'refresh':'snapshot',{since:figBook?.updatedAt||null});
     if(schwabCardSession.split('.')[0]!==device)return;
     if(payload.unchanged){figError='';await syncFIGAlertBinding();updateFIGSettings();return;}
     if(!payload.grades||!Number.isFinite(payload.updatedAt))throw Error('No grade snapshot yet.');
     if(figBook&&figDevice===device&&payload.updatedAt<figBook.updatedAt)return;
     figBook=payload;figDevice=device;figError='';
     await syncFIGAlertBinding();
     refreshFIGDisplays();updateFIGSettings();
   }catch(e){figError=e.message||'Fundamental grades unavailable.';updateFIGSettings();}
 })();
 try{await figRequest;}finally{figRequest=null;}
}
function figSettingsMarkup(){
 const rows=Object.values(figBook?.grades||{}),complete=rows.filter(r=>Number.isFinite(r.score)).length;
 const changes=(figBook?.changes||[]).slice(0,5);
 return '<p class="small">'+esc(figBook?'FIG: '+complete+'/'+rows.length+' definitive grades · '+changeTime.format(figBook.updatedAt):figError||'Awaiting FIG snapshot')+'</p>'+
   '<label><input type="checkbox" data-fig-alert-toggle '+(figAlerts?'checked':'')+'> Fundamental grade change alerts</label><p class="small">Research alerts: score changes of at least 10 points. '+esc(figAlertStatus)+'</p>'+
   (changes.length?'<ul class="fig-changes">'+changes.map(c=>'<li>'+esc(c.symbol+' · '+c.fromScore+' → '+c.toScore+' · '+changeTime.format(c.at))+'</li>').join('')+'</ul>':'<p class="small">No significant grade changes recorded yet.</p>')+
   '<button type="button" data-fig-study>Fundamental forward study</button>';
}
function updateFIGSettings(){
 const el=settingsPanel.querySelector('[data-fig-settings]');if(el)el.innerHTML=figSettingsMarkup();
}
let figAlerts=true,figAlertStatus='Requires a connected Schwab session and enabled device notifications.',figAlertLast=0;
try{figAlerts=localStorage.getItem('rfFIGAlertsV1')!=='off'}catch{}
async function syncFIGAlertBinding(force=false){
 if(!validSchwabSession(schwabCardSession)||!navigator.serviceWorker)return;
 if(!force&&Date.now()-figAlertLast<120000)return;
 figAlertLast=Date.now();
 if(!alertsEnabled){figAlertStatus='Enable RankFolio notifications on this device first.';return;}
 try{
   const reg=await navigator.serviceWorker.getRegistration(),sub=await reg?.pushManager.getSubscription();
   const device=sub?.toJSON();
   if(!device?.endpoint||!device?.keys?.auth){figAlertStatus='Waiting for device notification registration.';return;}
   const result=await figAPI('bind',{device:{endpoint:device.endpoint,auth:device.keys.auth},enabled:figAlerts});
   figAlertStatus=figAlerts?(result.bound?'Enabled for this device, including while the app is closed.':'Waiting for device notification registration.'):'Off for this device.';
 }catch{figAlertStatus='Unable to synchronize research notifications; retrying automatically.';}
}
let figResearchDialog,figDialogGeneration=0;
function openFIGDialog(title){
 if(!figResearchDialog){
   figResearchDialog=document.createElement('dialog');figResearchDialog.className='rf-option-dialog fig-research-dialog';
   figResearchDialog.setAttribute('aria-label','Fundamental investment intelligence');
   document.body.append(figResearchDialog);
   figResearchDialog.addEventListener('click',e=>{if(e.target.closest('[data-fig-close]'))figResearchDialog.close()});
   figResearchDialog.addEventListener('close',()=>{figDialogGeneration++});
 }
 figResearchDialog.innerHTML='<div class="rf-option-head"><h2>'+esc(title)+'</h2><button type="button" data-fig-close aria-label="Close">×</button></div><section data-fig-dialog-body><p role="status">Loading…</p></section>';
 if(!figResearchDialog.open)figResearchDialog.showModal();
 return ++figDialogGeneration;
}
function figHistoryMarkup(rows){
 const valid=(rows||[]).filter(r=>Number.isFinite(r.observed_ms)&&Number.isFinite(r.score)).sort((a,b)=>a.observed_ms-b.observed_ms);
 if(!valid.length)return '<p>No verified grade history collected yet. Recording begins when the first definitive FIG is calculated.</p>';
 const first=valid[0].observed_ms,last=valid.at(-1).observed_ms,x=t=>32+(last===first ? .5 :(t-first)/(last-first))*282,y=v=>12+(100-v)*1.4;
 const points=valid.map(r=>x(r.observed_ms).toFixed(1)+','+y(r.score).toFixed(1)).join(' ');
 const chart='<svg class="fig-history-chart" viewBox="0 0 330 174" role="img" aria-label="Recorded fundamental grade over time">'+[0,25,50,75,100].map(v=>'<line x1="32" x2="314" y1="'+y(v)+'" y2="'+y(v)+'" stroke="currentColor" opacity=".15"/><text x="28" y="'+(y(v)+4)+'" text-anchor="end" fill="currentColor" font-size="9">'+v+'</text>').join('')+
   '<polyline points="'+points+'" fill="none" stroke="#16a34a" stroke-width="2.4"/>'+valid.map(r=>'<circle cx="'+x(r.observed_ms)+'" cy="'+y(r.score)+'" r="2.8" fill="#16a34a"><title>'+esc(changeTime.format(r.observed_ms)+' · '+r.score)+'</title></circle>').join('')+'</svg>';
 return chart+'<p class="small">'+esc(changeTime.format(first))+' – '+esc(changeTime.format(last))+' · '+valid.length+' recorded observations</p>'+
 '<div class="fig-history-list">'+valid.slice(-10).reverse().map(r=>'<div><span>'+esc(changeTime.format(r.observed_ms))+'</span><b>'+r.score+'/100</b><small>'+r.coverage+'% coverage</small></div>').join('')+'</div>';
}
async function openFIGHistory(symbol){
 const gen=openFIGDialog(symbol+' · Fundamental grade history');
 try{const payload=await figAPI('history',{symbol});if(gen===figDialogGeneration&&figResearchDialog.open)figResearchDialog.querySelector('[data-fig-dialog-body]').innerHTML=figHistoryMarkup(payload.history);}
 catch(e){if(gen===figDialogGeneration&&figResearchDialog.open)figResearchDialog.querySelector('[data-fig-dialog-body]').textContent=e.message;}
}
async function openFIGStudy(){
 const gen=openFIGDialog('Fundamental forward study');
 try{
   const payload=await figAPI('study');
   if(gen!==figDialogGeneration||!figResearchDialog.open)return;
   const groups=Array.isArray(payload.groups)?payload.groups:[];
   figResearchDialog.querySelector('[data-fig-dialog-body]').innerHTML='<p class="small">Point-in-time FIG observations are collected from deployment onward. The study evaluates later observed price-only changes over 30 days (up to 7 days tolerance) and sampled drawdown, not fills or total returns. Overlapping observations are not independent. No historical data is reconstructed.</p>'+
   (groups.length?'<div class="fig-history-list">'+groups.map(g=>'<div><b>'+esc(g.grade)+'</b><span>'+esc(g.samples)+' samples · '+esc(pct(Number(g.average_return)))+' avg return</span><small>Sampled drawdown '+esc(g.average_sampled_drawdown===null?'—':pct(Number(g.average_sampled_drawdown)))+'</small></div>').join('')+'</div>':'<p><b>No matured observations yet.</b> The first 30-day observations will become eligible after sufficient forward history has been collected.</p>');
 }catch(e){if(gen===figDialogGeneration&&figResearchDialog.open)figResearchDialog.querySelector('[data-fig-dialog-body]').textContent=e.message;}
}
document.addEventListener('click',e=>{
 const history=e.target.closest('[data-fig-history]');if(history){openFIGHistory(history.dataset.figHistory);return;}
 if(e.target.closest('[data-fig-study]'))openFIGStudy();
});
document.addEventListener('change',e=>{
 if(e.target.matches('[data-fig-alert-toggle]')){
   figAlerts=e.target.checked;try{localStorage.setItem('rfFIGAlertsV1',figAlerts?'on':'off')}catch{}
   syncFIGAlertBinding(true).then(updateFIGSettings);return;
 }
 if(e.target.matches('[data-fig-weight]')){
   figWeight=Math.max(0,Math.min(100,Number(e.target.value)));
   try{localStorage.setItem('rfFIGWeightV1',String(figWeight))}catch{}
   refreshFIGDisplays();
 }
});
function showFundamentalRefresh(state){
 fundamentalRefreshState={...fundamentalRefreshState,...state};
 const button=settingsPanel.querySelector('#refreshFundamentalsButton'),status=settingsPanel.querySelector('#refreshFundamentalsStatus');
 if(button){button.disabled=fundamentalRefreshState.running||refreshAllState.running;button.textContent='↻ '+(fundamentalRefreshState.running?'Refreshing fundamentals…':'Refresh Fundamentals & Grade');}
 if(status)status.textContent=fundamentalRefreshState.message;
 const all=settingsPanel.querySelector('#refreshAllButton');if(all)all.disabled=fundamentalRefreshState.running||refreshAllState.running;
 for(const b of document.querySelectorAll('[data-fundamental-refresh]')){b.disabled=fundamentalRefreshState.running||refreshAllState.running;b.textContent=fundamentalRefreshState.running?'Refreshing…':'↻ Refresh fundamentals & grade';}
}
async function refreshFundamentals(symbol=null){
 if(fundamentalRefreshState.running||refreshAllState.running||!data)return;
 if(!validSchwabSession(schwabCardSession)){showFundamentalRefresh({symbol,message:'Connect or renew Schwab to refresh fundamentals.'});return;}
 const device=schwabCardSession.split('.')[0],symbols=(symbol?[symbol]:Object.keys(data.stocks)).filter(s=>data.stocks[s]&&/^[A-Z][A-Z0-9.-]{0,14}$/.test(s));
 if(!symbols.length)return;
 showFundamentalRefresh({running:true,symbol,message:'Refreshing '+symbols.length+' stocks from Schwab…'});
 let checked=0,received=0,unavailable=0,errors=0,errorMessage='';
 const pause=ms=>new Promise(r=>setTimeout(r,ms));
 try{
   if(quoteSyncRequest)await quoteSyncRequest;
   for(let i=0;i<symbols.length;i+=25){
     const batch=symbols.slice(i,i+25);
     if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device)throw Error('Schwab authorization changed.');
     let response;
     for(let retry=0;retry<4;retry++){
       response=await fetch(schwabCardsOrigin+'/api/schwab/fundamentals',{
         method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},
         body:JSON.stringify(batch),signal:AbortSignal.timeout(20000)});
       if(response.status!==429)break;
       await pause(1000*(retry+1));
     }
     if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab authorization changed.');
     if(response.status===401||response.status===409)throw Error('Connect or renew Schwab to refresh fundamentals.');
     if(response.ok){
       const payload=await response.json();
       const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
       if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab authorization changed.');
       const returned=new Set(Array.isArray(payload.received)?payload.received:[]);
       for(const s of batch){rememberInstrumentFundamental(s,payload.records?.[s]);if(returned.has(s))received++;else unavailable++;}
       renderSchwabCards(batch);
     }else{errors+=batch.length;}
     checked+=batch.length;
     showFundamentalRefresh({message:checked+'/'+symbols.length+' checked · '+received+' returned · '+unavailable+' not returned · '+errors+' failed'});
     if(i+25<symbols.length)await pause(250);
   }
 }catch(e){errorMessage=e.message||'request failed';}
 finally{
   await loadFundamentalIntelligence(true);
   const eligible=symbols.map(figGrade).filter(g=>g&&g.grade!=='Sector model unavailable');
   const summary=checked+'/'+symbols.length+' checked · '+received+' returned · '+eligible.filter(g=>g.score!==null).length+'/'+eligible.length+' eligible grades complete · '+unavailable+' not returned · '+errors+' failed';
   showFundamentalRefresh({running:false,message:summary+' · Last attempt '+changeTime.format(Date.now())+'. Missing fields retained if previously available.'+(checked<symbols.length?' Refresh incomplete; retry if needed.':'')+(errorMessage?' '+errorMessage:'')});
   if(symbol&&selected===symbol&&detailVisible())renderSchwabCards([symbol]);
 }
}
document.addEventListener('click',e=>{
 const button=e.target.closest('[data-fundamental-refresh]');
 if(button)refreshFundamentals(button.dataset.fundamentalRefresh);
});
function renderDataUpdates(){
 const stamps=publishedUpdates||data.dataUpdates||{};
 const stocks=Object.entries(data.stocks), funds=Object.entries(data.funds);
 const instruments=[...stocks,...funds];
 const loadedQuote=entries=>Math.max(0,...entries.map(([symbol])=>quotes.get(symbol)?.value.time||0));
 const latestHistory=entries=>newestUpdate(entries.map(([,item])=>item.settled?.trade));
 const histories=Object.values(data.futures);
 const rows=[
   ['Market snapshot',stamps.snapshot,'Snapshot created'],
   ['Snapshot prices through',stamps.snapshotPricesThrough,'Newest source session'],
   ['US stock universe',stamps.universe,stamps.universeStatus==='fallback'?'Fallback · last verified membership':('Verified membership · '+(stamps.universeSource||'Nasdaq Stock Screener'))],
   ['Stock universe refresh attempt',stamps.universeAttempt,stamps.universeStatus==='alternate'?'Nasdaq unavailable · alternate screen verified':stamps.universeStatus==='fallback'?'Provider unavailable · cached universe used':stamps.universeStatus==='success'?'Provider succeeded':'No attempt status published'],
   ...modelNames.map((name,i)=>[name,(stamps.rankings||data.dates)[i],'Ranking data as of']),
   ['Ranking change history',newestUpdate(stamps.changes||[]),'Newest recorded observation'],
   ...[['Stock quotes','stock',stocks],['ETF quotes','etf',funds]].map(([label,key,entries])=>[
     label,checkedQuotes[key]||loadedQuote(entries),checkedQuotes[key]?(checkedQuoteSources[key]||'Public quote')+' · '+quoteChecks[key][1]:'Newest quote loaded on this device',
   ]),
   ['Stock charts & price history',stamps.stockHistory||latestHistory(stocks),'Latest completed session'],
   ['ETF charts & price history',stamps.etfHistory||latestHistory(funds),'Latest completed session'],
   ['Weekly trading ranges',newestUpdate([stamps.weeklyRanges,...instruments.map(([symbol,item])=>(quotes.get(symbol)?.value.weeklyRanges||item.weeklyRanges)?.through)]),'Prices through'],
   ['Annual returns & CAGR',(stamps.annualYear||data.cagrYear) ? String(stamps.annualYear||data.cagrYear) : null,'Latest completed year'],
   ['Historical drawdown inputs',stamps.drawdownInputs,'Latest monthly observation through'],
   ['Analyst ratings',stamps.analystRatings,'Latest verified consensus'+(stamps.analystCoverage?.ratings?' · '+stamps.analystCoverage.ratings.fresh+'/'+stamps.analystCoverage.ratings.total+' recently checked':'')],
   ['Analyst refresh attempt',stamps.analystAttempt,stamps.analystAttemptResult?.total?stamps.analystAttemptResult.ratings+'/'+stamps.analystAttemptResult.total+' ratings · '+stamps.analystAttemptResult.targets+' targets verified':'Independent provider refresh attempt'],
   ['Analyst price targets',stamps.priceTargets,'Latest verified target'+(stamps.analystCoverage?.targets?' · '+stamps.analystCoverage.targets.fresh+'/'+stamps.analystCoverage.targets.total+' recently checked':'')],
   ['Company profiles & reported earnings growth',stamps.company,'Most recent successful profile check'],
   ['Earnings calendar',stamps.earnings,'Latest valid earnings dates'+(stamps.earningsCoverage?.total?' · '+stamps.earningsCoverage.fresh+'/'+stamps.earningsCoverage.total+' issuers recently verified':'')],
   ['Dividends, distributions & yield inputs',stamps.dividends||newestUpdate(instruments.map(([,item])=>item.dividend?.trailingAsOf)),'Latest trailing payout data through'],
   ['ETF catalog',stamps.catalog,'Catalog published'],
   ['ETF holdings & allocations',stamps.holdings,'Latest dated holdings snapshot'],
   ['Futures quotes',checkedQuotes.future||Math.max(0,...histories.map(item=>item.time||0)),checkedQuotes.future?(checkedQuoteSources.future||'Public quote')+' · '+quoteChecks.future[1]:'Newest contract quote loaded'],
   ['Futures price history',stamps.futuresHistory||newestUpdate(histories.map(item=>item.history?.trade)),'Latest completed session'],
   ['Currency quotes & charts',fxUpdate?.time,fxUpdate?'Latest quote checked for '+fxUpdate.pair:'Awaiting a currency quote'],
   ['Currency reference rates',fxDaily?.time_last_update_unix,'Provider’s daily update'],
   ['Technical grades & trade signals',monitorStatus?.lastSuccess,'Latest successful market scan'],
 ];
 const format=value=>!value?'Unavailable':typeof value==='number'?changeTime.format(value*1000):
   /^\d{4}$/.test(value)?value:/^\d{4}-\d{2}-\d{2}$/.test(value)?rankingDate(value):changeTime.format(new Date(value));
 return '<section class="dataUpdates" aria-labelledby="dataUpdatesHeading"><h2 id="dataUpdatesHeading">Data Updates</h2>'+
   '<p class="small">Schwab quotes refresh on the server about every two minutes while the app is closed. On reopening, cached quotes appear while live updates resume. Historical data uses completed exchange sessions (including holidays and early closures). Dates show verified data, not just attempted refreshes. Times are Eastern.</p><dl>'+
   rows.map(([label,stamp,basis],i)=>{
     const status=datasetHealth(label,stamp,stamps);
     return '<div><dt>'+esc(label)+'<small>'+esc(basis)+'</small></dt><dd>'+esc(format(stamp))+(status?'<small style="display:block;color:'+status.color+';font-weight:700">● '+esc(status.label)+'</small>':'')+'</dd></div>';
   }).join('')+'</dl></section>';
}
const gradeHistoryHash='#technical-grade-changes', entryTrackerHash='#entry-tracker';
let settingsView='settings', gradeHistorySlot=null, gradeHistoryStock=null, gradeHistoryEvents, gradeHistoryRequest, gradeHistoryError=false;
let dailySignalSide=null;
const dailySignalDialog=document.createElement('dialog');
dailySignalDialog.className='strategyDialog dailySignalDialog';
dailySignalDialog.setAttribute('aria-labelledby','dailySignalTitle');
dailySignalDialog.innerHTML='<form method="dialog"><button class="strategyClose" aria-label="Close signals">×</button></form><h2 id="dailySignalTitle"></h2><div id="dailySignalRows"></div>';
document.body.append(dailySignalDialog);
dailySignalDialog.addEventListener('close',()=>{
 if(!dailySignalSide||gradeHistoryStock)return;
 const side=dailySignalSide;
 dailySignalSide=null;
 history.replaceState(null,'',location.pathname+location.search);
 settingsPanel.querySelector('[data-daily-signal="'+side+'"]')?.focus({preventScroll:true});
});
function settingsResultsHash(){
 if(dailySignalSide)return '#daily-signals/'+dailySignalSide;
 if(settingsView==='trading')return '#trading-settings';
 if(settingsView==='entryTracker')return entryTrackerHash;
 if(settingsView==='entryPerformance')return '#signal-scorecard';
 if(settingsView==='gradeHistory')return gradeHistoryHash+(gradeHistorySlot===null?'':'/'+gradeHistorySlot);
 return '';
}
function focusSettingsStock(stock){
 settingsPanel.querySelector('[data-settings-stock="'+CSS.escape(stock)+'"]')?.focus({preventScroll:true});
}
function openSettingsLink(){
 const match=location.hash.match(/^#technical-grade-changes(?:\/(\d+))?(?:\/stock\/([^/]+))?$/);
 const daily=location.hash.match(/^#daily-signals\/(BUY|SELL)(?:\/stock\/([^/]+))?$/);
 const entry=location.hash.match(/^#entry-tracker(?:\/stock\/([^/]+))?$/);
 const performance=location.hash==='#signal-scorecard';
 const trading=location.hash==='#trading-settings';
 if(!trading&&!match&&!daily&&!entry&&!performance)return false;
 dailySignalSide=daily?.[1]||null;
 settingsOpen=true;
 settingsView=trading?'trading':performance?'entryPerformance':entry?'entryTracker':daily?'settings':'gradeHistory';
 gradeHistorySlot=match?.[1]?Number(match[1]):null;
 etfsOpen=watch=sectorsOpen=changesOpen=fxOpen=futuresOpen=watchFuture=false;
 const encoded=entry?entry[1]:(daily||match)?.[2];
 const symbol=encoded?new URLSearchParams('stock='+encoded).get('stock'):null;
 gradeHistoryStock=symbol&&Object.hasOwn(data.stocks,symbol)?symbol:null;
 if(gradeHistoryStock){selected=gradeHistoryStock;companyView='overview'}
 if((gradeHistoryStock||!dailySignalSide)&&dailySignalDialog.open)dailySignalDialog.close();
 document.body.classList.toggle('detail-open',Boolean(gradeHistoryStock));
 return true;
}
function gradeHistoryChanges(events,slot=gradeHistorySlot){
 const seen=new Set();
 return events.slice().sort((a,b)=>a.time-b.time).flatMap(event=>{
   if(event.kind!=='technical'||!event.before||!event.after||!Number.isFinite(event.time))return [];
   const prior=scoreFrames.filter(f=>Number.isFinite(event.before[f]));
   const current=scoreFrames.filter(f=>Number.isFinite(event.after[f]));
   if(!current.length||prior.join()!==current.join())return [];
   const oldScore=technicalScore(prior.map(f=>[f,{score:event.before[f]}]));
   const newScore=technicalScore(current.map(f=>[f,{score:event.after[f]}]));
   const [from]=scoreGrade(oldScore),[to,tone]=scoreGrade(newScore);
   if(from===to||(gradeAlertMode==='neutralBuy'&&(oldScore<31||oldScore>69||newScore<70))||
     (gradeAlertMode==='buy'&&newScore<70)||(gradeAlertMode==='sell'&&newScore>30))return [];
   if(slot!==null&&(event.time<(slot-1)*1800||event.time>=(slot+1)*1800))return [];
   const key=allowMultipleDaily?event.id:event.symbol+'/'+etDay.format(event.time*1000);
   if(seen.has(key))return [];
   seen.add(key);
   return [{event,oldScore,newScore,from,to,tone,frames:current}];
 }).reverse();
}
function settingsTabs(){
 return '<div class="companyTabs settingsTabs" role="group" aria-label="Settings views">'+
   [['settings','Settings'],['trading','Trading settings'],['gradeHistory','Technical Grade Changes'],['entryTracker','Entry Tracker'],['entryPerformance','Signal Scorecard']].map(([id,label])=>
     '<button data-settings-view="'+id+'" aria-pressed="'+(settingsView===id)+'">'+label+'</button>').join('')+'</div>';
}
let savedSettingsSequence=0;
const savedStatus='<div id="savedTradeState" aria-live="polite">Checking saved preferences…</div>';
let connectionAlertLast=0,connectionAlertSession='';
async function syncConnectionAlerts(force=false){
 if(typeof navigator==='undefined'||!navigator.serviceWorker||!validSchwabSession(schwabCardSession)||!alertsEnabled||document.hidden)return;
 const token=schwabCardSession,device=token.split('.')[0];
 if(!force&&connectionAlertSession===device&&Date.now()-connectionAlertLast<120000)return;
 connectionAlertLast=Date.now();connectionAlertSession=device;
 try{
   const reg=await navigator.serviceWorker.getRegistration(),sub=await reg?.pushManager.getSubscription();
   const push=sub?.toJSON();
   if(!push?.endpoint||!push?.keys?.auth||schwabCardSession.split('.')[0]!==device)return;
   const result=await fetch(schwabCardsOrigin+'/api/schwab/connection-alerts',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({device:{endpoint:push.endpoint,auth:push.keys.auth},enabled:true}),signal:AbortSignal.timeout(10000)});
   if(!result.ok)connectionAlertLast=0;
 }catch{connectionAlertLast=0}
}
function connectionManagerMarkup(c){
 if(!c||typeof c.reconnectRequired!=='boolean')return '';
 const now=Date.now()/1000,expiry=Number.isFinite(c.estimatedExpiresAt)?c.estimatedExpiresAt:null;
 const left=expiry===null?null:Math.max(0,Math.floor(expiry-now));
 const remaining=left===null?'Not recorded — renew once to start countdown':left===0?'Renewal due':Math.floor(left/86400)+'d '+Math.floor(left%86400/3600)+'h '+Math.floor(left%3600/60)+'m';
 const fmt=t=>Number.isFinite(t)?new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:'America/New_York'}).format(new Date(t*1000))+' ET':'Not recorded';
 const state=c.reconnectRequired?'Reauthorization required':Number.isFinite(c.lastVerifiedAt)&&now-c.lastVerifiedAt<900?'Verified recently':'Awaiting account verification';
 return '<fieldset><legend>Schwab Connection Manager</legend><p><strong>'+esc(state)+'</strong></p><p>Estimated authorization remaining <strong>'+esc(remaining)+'</strong><br>Estimated renewal deadline '+esc(fmt(expiry))+'<br>Last access-token refresh '+esc(fmt(c.lastRefreshAt))+'<br>Last verified account read '+esc(fmt(c.lastVerifiedAt))+'</p><p class="small">'+(c.alertsBound?'Renewal alerts registered for this device.':'Enable RankFolio device notifications to register renewal reminders.')+' Automatic access-token refresh; weekly Schwab sign-in may be required.</p><a href="'+schwabCardsOrigin+'/api/schwab/connect">Renew Schwab authorization</a></fieldset>';
}
function savedTradeMarkup(payload,full){
 const p=payload.saved;
 if(p===null)return (full?connectionManagerMarkup(payload.connection):'')+'<p>No trading preferences have been saved for this account.</p>';
 if(!p||!['shares','dollars'].includes(p.mode)||!['live','v3_live','v4_live','v3_sim','v4_sim'].every(k=>typeof p[k]==='boolean')||
    ![p.symbols,p.sectors,p.versions,payload.sectors].every(a=>Array.isArray(a)&&a.every(x=>typeof x==='string'))||
    !Number.isFinite(p[p.mode])||p[p.mode]<=0)throw Error('Invalid saved preferences');
 const versions=[p.versions.includes('V1'),p.versions.includes('V2'),p.v3_live,p.v4_live];
 const active=versions.flatMap((x,i)=>x?['V'+(i+1)]:[]).concat(p.v41_live===true?['V4.1']:[]).join(', ')||'None';
 const summary='<p><strong>Saved master live switch · '+(p.live?'On':'Off')+'</strong><br>Selected strategies · '+active+'</p><p class="small">Saved preferences only. Broker connectivity and order eligibility are checked separately.</p>';
 if(!full)return summary;
 const check=(on,name)=>'<label style="display:block"><input type="checkbox" disabled'+(on?' checked':'')+'> '+esc(name)+'</label>';
 const sectors=[...new Set([...payload.sectors,...p.sectors])];
 const sizing=p.mode==='shares'?p.shares+' whole share'+(p.shares===1?'':'s'):p.dollars.toLocaleString('en-US',{style:'currency',currency:'USD'});
 const matches=Object.entries(data.stocks).filter(([symbol,stock])=>(p.symbols.includes(symbol)||p.sectors.includes(stock.sector))&&entryResult(symbol).state==='confirmed').map(([symbol])=>esc(symbol));
 const risk=[p.v2_dollars,p.v2_max_exposure,p.v2_max_positions].every(x=>Number.isFinite(x)&&x>0)?
   '<fieldset><legend>Portfolio risk manager · all live strategies</legend><p><strong>'+(p.portfolio_risk_enabled===false?'Standard order sizing active':'Portfolio sizing active')+'</strong></p><p>Per trade <strong>'+esc(p.v2_dollars.toLocaleString('en-US',{style:'currency',currency:'USD'}))+'</strong><br>Maximum combined capital exposure <strong>'+esc(p.v2_max_exposure.toLocaleString('en-US',{style:'currency',currency:'USD'}))+'</strong><br>Maximum combined positions and pending buys <strong>'+esc(p.v2_max_positions)+'</strong></p><p class="small">V1, V2, V3, V4 and V4.1 share these limits when enabled. Standard sizing bypasses these caps.</p><a href="'+schwabCardsOrigin+'/api/schwab/settings#v2-risk">Edit portfolio risk limits</a></fieldset>':'';
 return connectionManagerMarkup(payload.connection)+summary+risk+'<h3>Saved standard order size</h3><p>'+sizing+' per order</p><h3>Stock symbols</h3><p style="overflow-wrap:anywhere">'+(p.symbols.map(x=>esc(x)).join(', ')||'None')+'</p>'+
 '<fieldset><legend>Eligible sectors</legend>'+check(sectors.length>0&&sectors.every(s=>p.sectors.includes(s)),'Select all sectors')+sectors.map(s=>check(p.sectors.includes(s),s)).join('')+'</fieldset>'+
 '<fieldset><legend>Live entry strategies</legend>'+['V1 · Previous','V2 · Current','V3 · Advanced','V4 · AI Precision'].map((label,i)=>check(versions[i],label)).join('')+(typeof p.v41_live==='boolean'?check(p.v41_live,'V4.1 · Adaptive'):'')+'</fieldset>'+
 '<fieldset><legend>Paper trading</legend>'+(typeof p.v1_sim==='boolean'&&typeof p.v2_sim==='boolean'?check(p.v1_sim,'V1 · Previous')+check(p.v2_sim,'V2 · Current'):'')+check(p.v3_sim,'V3 · Simulated trading')+check(p.v4_sim,'V4 · Schwab paper scorecard')+(typeof p.v41_sim==='boolean'?check(p.v41_sim,'V4.1 · Schwab paper scanner'):'')+'</fieldset>'+
 '<h3>Confirmed entries matching saved filters</h3><p>'+(matches.join(', ')||'None')+'</p><p class="small">Symbol or sector matches only. This list does not indicate order submission.</p>';
}
async function refreshSavedSettings(){
 const panel=settingsPanel.querySelector('#savedTradeState');
 if(!panel||!settingsOpen||document.hidden)return;
 const seq=++savedSettingsSequence,token=schwabCardSession;
 const connect='<p>Connect your Schwab session to verify saved settings. <a href="'+schwabCardsOrigin+'/api/schwab/card-connect">Connect Schwab</a></p>';
 if(!validSchwabSession(token)){panel.innerHTML=connect;return}
 const device=token.split('.')[0];
 if(panel.dataset.device!==device)panel.textContent='Checking saved preferences…';
 panel.dataset.device=device;
 try{
   const r=await fetch(schwabCardsOrigin+'/api/schwab/saved-settings',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+token},signal:AbortSignal.timeout(16000)});
   const payload=r.ok?await r.json():null;
   if(seq!==savedSettingsSequence||!panel.isConnected)return;
   if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device||r.status===401){panel.innerHTML=connect;return}
   if(!r.ok)throw Error('Unavailable');
   const markup=savedTradeMarkup(payload,settingsView==='trading');
   const renewal=r.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
   panel.innerHTML=markup+'<small>Verified '+new Date().toLocaleTimeString()+'</small>';
   if(settingsView==='trading')syncConnectionAlerts();
 }catch{
   if(seq===savedSettingsSequence&&panel.isConnected)panel.textContent='Saved preferences unavailable. Refresh or open Schwab account settings.';
 }
}
function renderTradingSettings(){
 settingsPanel.innerHTML=settingsTabs()+'<h2>Trading settings</h2><p>Read-only account view. <a href="'+schwabCardsOrigin+'/api/schwab/settings">Edit Schwab account settings</a></p><button type="button" id="refreshSavedTrading">Refresh saved settings</button>'+savedStatus;
 settingsPanel.querySelector('#refreshSavedTrading').onclick=refreshSavedSettings;
 refreshSavedSettings();
}
window.addEventListener('focus',refreshSavedSettings);
window.addEventListener('pageshow',refreshSavedSettings);
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
   ++savedSettingsSequence;
   const panel=settingsPanel.querySelector('#savedTradeState');
   if(panel)panel.textContent='Checking saved preferences…';
 }else refreshSavedSettings();
});
setInterval(refreshSavedSettings,30000);
setInterval(syncConnectionAlerts,120000);
window.addEventListener('focus',()=>syncConnectionAlerts());
let entryTrackerSector='', entryTrackerVersion='V2';
function renderEntryTracker(){
 const sectors=[...new Set(Object.values(data.stocks).map(stock=>stock.sector).filter(Boolean))].sort();
 const options=sectors.map(sector=>'<option value="'+esc(sector)+'"'+
   (sector===entryTrackerSector?' selected':'')+'>'+esc(sector)+'</option>').join('');
 settingsPanel.innerHTML=settingsTabs()+'<h2>Entry Tracker</h2>'+savedStatus+'<p class="small" id="entryScanSummary"></p>'+
   '<div class="gradeHistoryControls"><label>Sector<select id="entryTrackerSector"><option value="">All sectors</option>'+
   options+'</select></label><label>Entry strategy<select id="entryTrackerVersion">'+
   ['V1','V2'].map(v=>'<option'+(v===entryTrackerVersion?' selected':'')+'>'+v+'</option>').join('')+
   '</select></label></div>'+
   '<div class="monitorActions"><button id="refreshEntryTracker">Refresh entries</button></div><div id="entryTrackerResults"></div>';
 refreshSavedSettings();
 renderEntryTrackerResults();
}
settingsPanel.addEventListener('change',event=>{
 if(event.target.id==='entryTrackerVersion')entryTrackerVersion=event.target.value;
 else if(event.target.id==='entryTrackerSector')entryTrackerSector=event.target.value;
 else return;
 renderEntryTrackerResults();
});
function renderEntryTrackerResults(){
 if(!settingsOpen||settingsView!=='entryTracker')return;
 const target=$('entryTrackerResults');
 if(!target)return;
 const current={confirmed:[],watch:[]};
 const now=Date.now()/1000;
 const symbols=new Set(Object.keys(data.stocks).filter(symbol=>
   !entryTrackerSector||data.stocks[symbol].sector===entryTrackerSector).sort());
 for(const symbol of symbols){
   const {state,context,cause,weightedScore}=entryResult(symbol);
   if(state==='confirmed'||state==='watch')current[state].push({symbol,context,cause,weightedScore});
 }
 const stamp=monitorStatus?.finished;
 $('entryScanSummary').textContent=(stamp?'Latest scan · '+changeTime.format(stamp*1000)+'. ':'')+
   (scoreIndexError?'Current entries could not refresh. ':'')+'Recent confirmations are retained for about 24 hours.';
 const time=t=>Number.isFinite(t)?changeTime.format(t*1000):'';
 const row=(symbol,info,badge='')=>'<li class="entryTrackerRow">'+
   '<button type="button" class="gradeHistoryTile" data-settings-stock="'+esc(symbol)+'"><strong>'+esc(symbol)+
   '</strong><span>'+esc(name(symbol))+'</span><small>'+esc(info)+'</small></button>'+badge+'</li>';
 const section=(title,rows,empty)=>'<section><h3>'+title+'</h3>'+
   (rows?'<ul class="gradeHistoryList">'+rows+'</ul>':'<p class="small">'+empty+'</p>')+'</section>';
 const primary=Object.entries(current).map(([state,items])=>{
   const rows=items.sort((a,b)=>(b.weightedScore??-1)-(a.weightedScore??-1)).map(({symbol,context,cause,weightedScore})=>{
     const trigger=context?.trigger;
     const info=trigger?time(trigger.time)+' · Closed '+money(trigger.close)+' · Level '+money(trigger.level):
       'Entry level '+money(context?.level)+' · '+cause;
     return row(symbol,(Number.isFinite(weightedScore)?'Weighted score '+weightedScore+'/100 · ':'')+info,entryBadge(symbol));
   }).join('');
   const empty=scoreIndexLoaded?(entryTrackerSector?'No current stocks in this status for the selected sector.':
     'No current stocks in this status.'):scoreIndexError?'Entry data is unavailable.':'Loading entries…';
   return section((state==='confirmed'?'V2 Entry Confirmed':'V2 Watch Entry')+(scoreIndexLoaded?' ('+items.length+')':''),rows,empty);
 }).join('');
 const confirmations=(gradeHistoryEvents||[]).filter(event=>event.kind==='entry'&&event.time>now-86400&&
   Number.isFinite(event.trigger?.time)&&symbols.has(event.symbol)&&entryPerformanceData&&!livePositions.get(event.symbol)?.open&&!skippedEntryIds.has(event.id)).sort((a,b)=>b.time-a.time);
 const recent=confirmations.map(({symbol,time:detected,trigger,exitPlan})=>row(symbol,
   'Confirmed '+time(detected)+' · Breakout close '+money(trigger.close)+' at '+time(trigger.time)+
   (exitPlan?' · '+exitTargetLabel(exitPlan)+(exitPlan.reviewBy&&Number.isFinite(exitPlan.target)?' · Review by '+rankingDate(exitPlan.reviewBy):''):''))).join('');
 const emptyRecent=gradeHistoryError?'Recent confirmations could not load.':gradeHistoryEvents?
   (entryTrackerSector?'No confirmations in the past 24 hours for the selected sector.':
     'No confirmations recorded in the past 24 hours.'):'Loading recent confirmations…';
 const ledger=entryPerformanceData;
 const performance=[
   ['V1','v1-live','three-frame-v1'],
   ['V2','live','six-frame-v1'],
   ['V3','v3-paper','v3-composite-1'],
   ['V4','v4-paper','v4-precision-1'],
 ].map(([version,cohort,rules])=>{
   if(!ledger)return section(version+' · Modeled performance','',entryPerformanceError?'Performance data could not load.':'Loading performance…');
   if(version==='V4'&&!currentV3Performance()?.v4)return section('V4 · Modeled performance','',v3PerformanceError||'Waiting for private V4 scorecard…');
   if(version==='V3'&&!currentV3Performance())return section('V3 · Modeled performance','',v3PerformanceError||'Loading private V3 scorecard…');
   const records=scorecardRows().filter(record=>record.cohort===cohort&&(record.entryRules===rules||(cohort==='live'&&record.entryRules==='six-frame-v2'))&&symbols.has(record.symbol));
   const stats=summarizePerformance(records);
   const pending=records.filter(record=>['pending','dataMissing'].includes(record.status)).length;
   const recentRows=records.filter(record=>record.publishedAt>now-86400&&record.status!=='skippedOpen')
     .sort((a,b)=>b.publishedAt-a.publishedAt).map(record=>{
       const status=record.status==='target'?'Target hit':record.status==='open'?'Open':'Awaiting modeled data';
       const result=Number.isFinite(record.netReturn)?' · '+performancePercent(record.netReturn):'';
       return row(record.symbol,time(record.publishedAt)+' · '+status+result);
     }).join('');
   const totals='<p class="small">'+stats.filled+' entries · '+pending+' pending · '+stats.open+' open · '+stats.closed+' closed</p>'+
     '<p class="small">Realized '+esc(money(stats.realized))+' · Open P/L '+esc([paperPL(stats).open,paperPL(stats).note].filter(Boolean).join(' · '))+'</p>';
   return '<section><h3>'+version+' · Modeled performance</h3>'+totals+
     (recentRows?'<ul class="gradeHistoryList">'+recentRows+'</ul>':'<p class="small">No confirmations in the past 24 hours.</p>')+'</section>';
 }).join('');
 const legacyRows=(entryPerformanceData?.rows||[]).filter(r=>r.cohort==='v1-live'&&r.entryRules==='three-frame-v1'&&symbols.has(r.symbol)&&r.status!=='skippedOpen');
 const legacyRecent=legacyRows.filter(r=>r.publishedAt>now-86400).sort((a,b)=>b.publishedAt-a.publishedAt)
   .map(r=>row(r.symbol,'Confirmed '+time(r.publishedAt))).join('');
 const legacyPositions=new Set(legacyRows.filter(r=>['open','pending','dataMissing'].includes(r.status)).map(r=>r.symbol));
 const legacy={confirmed:[],watch:[]};
 for(const symbol of symbols){
   const reading=publishedScores?.[symbol]?.['15M']?.v1Tracker;
   const context=reading?.context;
   if(!context||context.invalidated||now>=context.expires||legacyPositions.has(symbol))continue;
   legacy[reading.confirmed?'confirmed':'watch'].push(row(symbol,'Breakout level '+money(context.level)));
 }
 const legacyCurrent=Object.entries(legacy).map(([state,rows])=>section(
   (state==='confirmed'?'V1 Entry Confirmed':'V1 Watch Entry')+' ('+rows.length+')',
   rows.join(''),'No current V1 stocks in this status.')).join('');
 const html=performance+(entryTrackerVersion==='V1'
   ? section('Recent V1 confirmations',legacyRecent,entryPerformanceData?'No V1 confirmations in the past 24 hours.':'Loading V1 confirmations…')+legacyCurrent
   : section('Recent V2 confirmations',recent,emptyRecent)+primary);
 if(target.dataset.rendered===html)return;
 const active=document.activeElement;
 const group=[...target.children].indexOf(active?.closest('section'));
 const attribute=active?.hasAttribute('data-entry-stock')?'data-entry-stock':'data-settings-stock';
 const stock=active?.getAttribute(attribute);
 target.innerHTML=html;
 target.dataset.rendered=html;
 if(stock)target.children[group]?.querySelector('['+attribute+'="'+CSS.escape(stock)+'"]')?.focus({preventScroll:true});
}
function refreshEntryTracker(){
 return Promise.all([refreshScoreIndex(),loadGradeHistory(),loadEntryPerformance()]);
}
let gradeHistoryQuery='', gradeHistorySort='newest';
const previousGradeOptions=['Strong Buy','Buy','Watch / Neutral','Sell','Strong Sell'];
const gradeHistorySorts={
 newest:['Newest first',(a,b)=>b.event.time-a.event.time],
 oldest:['Oldest first',(a,b)=>a.event.time-b.event.time],
 increase:['Largest score increases',(a,b)=>(b.newScore-b.oldScore)-(a.newScore-a.oldScore)],
 decrease:['Largest score decreases',(a,b)=>(a.newScore-a.oldScore)-(b.newScore-b.oldScore)],
 highest:['Highest new grade',(a,b)=>b.newScore-a.newScore],
 lowest:['Lowest new grade',(a,b)=>a.newScore-b.newScore],
};
function gradeHistoryResults(changes,query,order,companyName){
 const search=query.trim().toLowerCase();
 const previousGrade=previousGradeOptions.includes(order)?order:null;
 const compare=gradeHistorySorts[order]?.[1]||gradeHistorySorts.newest[1];
 return changes.filter(({event,from})=>(!previousGrade||from===previousGrade)&&
   (!search||event.symbol.toLowerCase().includes(search)||companyName(event.symbol).toLowerCase().includes(search)))
   .sort((a,b)=>compare(a,b)||b.event.time-a.event.time||a.event.symbol.localeCompare(b.event.symbol));
}
function renderGradeHistoryResults(){
 const target=settingsPanel.querySelector('#gradeHistoryResults');
 if(!target)return;
 const changes=gradeHistoryEvents?gradeHistoryChanges(gradeHistoryEvents):[];
 const rows=gradeHistoryResults(changes,gradeHistoryQuery,gradeHistorySort,symbol=>data.stocks[symbol]?name(symbol):'');
 const list=rows.map(({event,oldScore,newScore,from,to,tone,frames})=>{
   const details='<strong>'+esc(event.symbol)+'</strong><time datetime="'+new Date(event.time*1000).toISOString()+'">'+esc(changeTime.format(event.time*1000))+
     '</time><span>'+esc(from)+' '+oldScore+' → <b class="'+tone+'">'+esc(to)+' '+newScore+'</b></span><small>'+esc(frames.join(', '))+'</small>';
   return '<li>'+(Object.hasOwn(data.stocks,event.symbol)?'<button type="button" class="gradeHistoryTile" data-settings-stock="'+esc(event.symbol)+
     '" aria-label="Open '+esc(event.symbol)+' stock details">'+details+'</button>':'<div class="gradeHistoryTile">'+details+'</div>')+'</li>';
 }).join('');
 const summary=settingsPanel.querySelector('#gradeScanSummary');
 if(summary&&monitorStatus?.finished){
   const scan=monitorStatus;
   const stocks=scan.complete+scan.partial;
   const matched=!gradeHistoryError&&gradeHistoryEvents?new Set(gradeHistoryChanges(gradeHistoryEvents,null).filter(({event})=>
     event.time>=scan.started&&event.time<=scan.finished).map(({event})=>event.symbol)).size:null;
   summary.textContent='Latest scan · '+changeTime.format(scan.finished*1000)+' · '+stocks+' of '+scan.universe+
     ' stocks scored'+(matched===null?'':' · '+matched+' '+(matched===1?'stock':'stocks')+' with grade changes matching your alert settings');
 }
 const fallback=gradeHistoryError?'Grade change history could not load.':!gradeHistoryEvents?'Loading technical grade changes…':
   previousGradeOptions.includes(gradeHistorySort)?'No matching changes from '+gradeHistorySort+'.':
   gradeHistoryQuery.trim()&&changes.length?'No matching stocks.':'No changes match your settings for this period.';
 const activeTile=target.contains(document.activeElement)?document.activeElement.dataset.settingsStock:null;
 target.innerHTML=list?'<ul class="gradeHistoryList">'+list+'</ul>':'<p role="status">'+esc(fallback)+'</p>';
 if(activeTile)target.querySelector('[data-settings-stock="'+CSS.escape(activeTile)+'"]')?.focus({preventScroll:true});
}
function renderGradeHistory(){
 const range=gradeHistorySlot!==null?
   '<p class="small">Scan window around '+esc(changeTime.format(gradeHistorySlot*1800000))+
   '</p><button id="showAllGradeHistory">Show all recent changes</button>':'';
 const controls='<div class="gradeHistoryControls"><label>Search stock<input id="gradeHistorySearch" type="search" placeholder="Ticker or company" value="'+
   esc(gradeHistoryQuery)+'"></label><label>Sort by<select id="gradeHistorySort">'+Object.entries(gradeHistorySorts).map(([key,[label]])=>
   '<option value="'+key+'"'+(key===gradeHistorySort?' selected':'')+'>'+label+'</option>').join('')+
   '<optgroup label="Previous technical grade">'+previousGradeOptions.map(grade=>
   '<option value="'+esc(grade)+'"'+(grade===gradeHistorySort?' selected':'')+'>'+esc(grade)+'</option>').join('')+
   '</optgroup></select></label></div>';
 settingsPanel.innerHTML=settingsTabs()+'<h2>Technical Grade Changes</h2><p class="small">'+
   esc(gradeAlertModes[gradeAlertMode]+' · '+scoreFrames.join(', '))+
   '</p><p class="small" id="gradeScanSummary"></p><p class="small">Recent scan results filtered by your current settings. The scanner retains about 24 hours of changes.</p>'+range+controls+
   '<div class="monitorActions"><button id="refreshGradeHistory">Refresh changes</button></div><div id="gradeHistoryResults"></div>';
 renderGradeHistoryResults();
}
settingsPanel.addEventListener('input',event=>{
 if(event.target.id!=='gradeHistorySearch')return;
 gradeHistoryQuery=event.target.value;
 renderGradeHistoryResults();
});
settingsPanel.addEventListener('change',event=>{
 if(event.target.id!=='gradeHistorySort')return;
 gradeHistorySort=event.target.value;
 renderGradeHistoryResults();
});
function loadGradeHistory(force=false){
 if(gradeHistoryRequest)return gradeHistoryRequest;
 const version='?v='+(force?Date.now():Math.floor(Date.now()/60000));
 gradeHistoryRequest=Promise.allSettled([
   loadUpdateJSON(signalFeed+'recent.json'+version),
   loadUpdateJSON(signalFeed+'status.json'+version),
 ]).then(([events,scan])=>{
   gradeHistoryError=events.status!=='fulfilled'||!Array.isArray(events.value);
   if(!gradeHistoryError)gradeHistoryEvents=events.value;
   if(scan.status==='fulfilled'&&scan.value.finished>=(monitorStatus?.finished||0))monitorStatus=scan.value;
 })
   .finally(()=>{
     gradeHistoryRequest=null;
     if(settingsOpen&&settingsView==='gradeHistory')renderGradeHistoryResults();
     renderEntryTrackerResults();
   });
 return gradeHistoryRequest;
}
function scanIsToday(scan){
 return scan?.signalDate&&etDay.format(new Date(scan.signalDate+'T12:00:00Z'))===etDay.format(new Date());
}
function renderDailySignals(scan){
 const side=dailySignalSide;
 if(!side||gradeHistoryStock)return;
 const events=scanIsToday(scan)?scan.dailySignals?.[side]?.filter(event=>allowBuySignal(event.symbol,{...event,side})):[];
 const byStock=new Map();
 for(const event of [...(events||[])].sort((a,b)=>b.time-a.time)){
   if(!byStock.has(event.symbol))byStock.set(event.symbol,[]);
   byStock.get(event.symbol).push(event);
 }
 dailySignalDialog.querySelector('#dailySignalTitle').textContent=side+' signals today';
 const html=[...byStock].map(([symbol,signals])=>{
   const supported=Object.hasOwn(data.stocks,symbol);
   const heading='<strong>'+esc(symbol)+'</strong><span>'+esc(supported?name(symbol):'Stock details unavailable')+'</span>';
   const info=signals.map(({time,frame})=>'<small>'+esc(changeTime.format(time*1000)+(frame?' · '+frame:''))+'</small>').join('');
   return '<li>'+(supported?'<button type="button" class="gradeHistoryTile" data-daily-stock="'+esc(symbol)+'">'+heading+info+'</button>':
     '<div class="gradeHistoryTile">'+heading+info+'</div>')+'</li>';
 }).join('');
 const rows=dailySignalDialog.querySelector('#dailySignalRows');
 const content=html?'<ul class="gradeHistoryList">'+html+'</ul>':'<p role="status">'+(!scan?'Loading scan results…':events===undefined?
   'Stock details haven’t been published for this scan.':'No '+side.toLowerCase()+' signals today.')+'</p>';
 if(rows.dataset.rendered!==content){rows.innerHTML=content;rows.dataset.rendered=content}
 if(!dailySignalDialog.open)dailySignalDialog.showModal();
}
let livePositions=new Map(), skippedEntryIds=new Set();
let entryPerformanceView='live', entryPerformanceLimit=30, entryPerformanceData, entryPerformanceRequest, entryPerformanceError=false;
let v3PerformanceData=null,v3PerformanceDevice='',v3PerformanceRequest=null,v3PerformanceError='';
function currentV3Performance(){
 return validSchwabSession(schwabCardSession)&&v3PerformanceDevice===schwabCardSession.split('.')[0]?v3PerformanceData:null;
}
function scorecardRows(){
 return [...(entryPerformanceData?.rows||[]),...(currentV3Performance()?.rows||[]),...(currentV3Performance()?.v1?.rows||[]),...(currentV3Performance()?.v2?.rows||[]),...(currentV3Performance()?.v4?.rows||[])];
}
// Mark open paper trades independently of target-hit replay. Never infer a fill.
function markPaperRows(result,previous,quotes,now){
 const all=r=>[...(r?.rows||[]),...(r?.v1?.rows||[]),...(r?.v2?.rows||[]),...(r?.v4?.rows||[])];
 const prior=new Map(all(previous).filter(r=>r.id&&r.status==='open').map(r=>[r.id,r]));
 for(const row of all(result)){
   if(row.status!=='open'||!Number.isFinite(row.entryPrice)||row.entryPrice<=0||!Number.isFinite(row.entryAt))continue;
   const old=prior.get(row.id),q=quotes[row.symbol];
   const choices=[];
   if(Number.isFinite(row.netReturn))choices.push([row.markAt,row.markPrice,'Replay']);
   if(old&&old.symbol===row.symbol&&old.entryAt===row.entryAt&&old.entryPrice===row.entryPrice&&Number.isFinite(old.netReturn))
     choices.push([old.markAt,old.markPrice,'Last available']);
   if(q)choices.push([Math.floor(q.at/1000),q.price,q.realtime===true?'Schwab':'Delayed Schwab']);
   const best=choices.filter(([t,p])=>Number.isFinite(t)&&t>=row.entryAt&&t<=now+5&&Number.isFinite(p)&&p>0)
     .sort((a,b)=>b[0]-a[0])[0];
   if(!best)continue;
   const [at,price,source]=best;
   row.markSource=source;
   if(source==='Replay')continue;
   row.markAt=at;row.markPrice=price;
   // Private replay charges five basis points on each side.
   row.netReturn=100*(price*.9995/(row.entryPrice*1.0005)-1);
 }
}
async function paperMarks(result,device){
 const symbols=[...new Set([...result.rows,...(result.v1?.rows||[]),...(result.v2?.rows||[]),...(result.v4?.rows||[])].filter(r=>r.status==='open'&&/^[A-Z][A-Z0-9.-]{0,14}$/.test(r.symbol)).map(r=>r.symbol))];
 const quotes=Object.create(null);
 const visible=settingsOpen&&settingsView==='entryPerformance'&&!document.hidden;
 for(let i=0;visible&&i<symbols.length;i+=50){
   const token=schwabCardSession;
   if(!validSchwabSession(token)||token.split('.')[0]!==device)return;
   try{
     const r=await fetch(schwabCardsOrigin+'/api/schwab/card-quotes',{method:'POST',cache:'no-store',
       headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
       body:JSON.stringify(symbols.slice(i,i+50)),signal:AbortSignal.timeout(6500)});
     if(r.status===401)throw Error('Connect Schwab to view your private V3 scorecard.');
     if(r.ok)Object.assign(quotes,await r.json());
   }catch(e){if(e.message==='Connect Schwab to view your private V3 scorecard.')throw e}
 }
 markPaperRows(result,currentV3Performance(),quotes,Date.now()/1000);
}
function paperPL(s){
 const any=s.completeMarks||s.marked>0;
 const partial=s.completeMarks?'':'Partial · '+s.marked+'/'+s.open+' priced';
 const open=any?money(s.unrealized):'Awaiting prices';
 const combined=any?money(s.realized+s.unrealized):'Awaiting prices';
 const pct=s.completeMarks&&s.filled?performancePercent((s.realized+s.unrealized)/(s.filled*modeledInvestment)*100):'';
 const fallback=s.opened.filter(r=>r.markSource&&(r.markSource!=='Schwab'||Date.now()/1000-r.markAt>180)).length;
 const times=s.opened.filter(r=>r.markSource&&Number.isFinite(r.markAt)).map(r=>r.markAt);
 const asOf=times.length?'Oldest price '+changeTime.format(Math.min(...times)*1000):'';
 const note=[partial,asOf,fallback?fallback+' delayed or last available':'',s.opened.some(r=>r.reason&&Number.isFinite(r.netReturn))?'Estimated · replay incomplete':''].filter(Boolean).join(' · ');
 return {open,combined,pct,note};
}
function periodPL(p){
 if(!p.missingMarks)return money(p.openPL);
 return p.missingMarks===p.opened?'Awaiting prices':money(p.openPL)+' (partial · '+p.missingMarks+' unpriced)';
}
async function loadV3Performance(){
 const token=schwabCardSession;
 if(!validSchwabSession(token)){
   v3PerformanceData=null;v3PerformanceDevice='';v3PerformanceError='Connect Schwab to view your private V3 scorecard.';
   return;
 }
 const device=token.split('.')[0];
 if(v3PerformanceRequest&&v3PerformanceDevice===device)return v3PerformanceRequest;
 if(v3PerformanceDevice!==device){v3PerformanceData=null;v3PerformanceError='';v3PerformanceDevice=device}
 const request=(async()=>{
   try{
     const response=await fetch(schwabCardsOrigin+'/api/schwab/v3-scorecard',{
       method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:'{}',
       signal:AbortSignal.timeout(16000)
     });
     if(!response.ok)throw Error(response.status===401?'Connect Schwab to view your private V3 scorecard.':'V3 scorecard data is temporarily unavailable.');
     const result=await response.json();
     if(!Array.isArray(result.rows)||result.rows.some(r=>r.cohort!=='v3-paper')||typeof result.enabled!=='boolean')throw Error('V3 scorecard data is temporarily unavailable.');
     if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device)return;
     const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
     if(result.v4&&(!Array.isArray(result.v4.rows)||result.v4.rows.some(r=>r.cohort!=='v4-paper')))delete result.v4;
     for(const key of ['v1','v2'])if(result[key]&&(!Array.isArray(result[key].rows)||result[key].rows.some(r=>r.cohort!==key+'-paper')))delete result[key];
     await paperMarks(result,device);
     if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device)return;
     v3PerformanceData=result;v3PerformanceError='';
   }catch(error){
     if(schwabCardSession.split('.')[0]===device){
       if(error.message==='Connect Schwab to view your private V3 scorecard.')v3PerformanceData=null;
       v3PerformanceError=error.message==='Connect Schwab to view your private V3 scorecard.'?error.message:'V3 scorecard data is temporarily unavailable.';
     }
   }
 })();
 v3PerformanceRequest=request;
 try{await request}finally{if(v3PerformanceRequest===request)v3PerformanceRequest=null}
}
const performanceViews={live:'Modeled signals',comparison:'70+ comparison',paper:'Private paper trading'};
const performanceStatuses={
 pending:'Awaiting entry price', open:'Open trade', target:'Target hit',
 noTrade:'No trade', skippedOpen:'Skipped while stock was open', dataMissing:'Incomplete price data'
};
const completedPerformance=new Set(['target']);
const modeledInvestment=10000;
const modeledProfit=netReturn=>Number.isFinite(netReturn)?modeledInvestment*netReturn/100:null;
function openPerformanceOrders(rows,view){
 return rows.filter(row=>row.symbol&&row.status==='open'&&row.entryPrice>0&&
   (row.cohort===view||(view==='live'&&row.cohort==='v1-live')))
   .sort((a,b)=>b.publishedAt-a.publishedAt);
}
function summarizePerformance(rows){
 const completed=rows.filter(row=>completedPerformance.has(row.status)&&Number.isFinite(row.netReturn))
   .sort((a,b)=>(a.exitAt-a.entryAt)-(b.exitAt-b.entryAt));
 const opened=rows.filter(row=>row.status==='open');
 const filled=completed.length+opened.length;
 const realized=completed.reduce((sum,row)=>sum+modeledProfit(row.netReturn),0);
 const marked=opened.filter(row=>Number.isFinite(row.netReturn));
 const unrealized=marked.reduce((sum,row)=>sum+modeledProfit(row.netReturn),0);
 return {sample:rows.length,closed:completed.length,open:opened.length,filled,completed,opened,realized,unrealized,
   marked:marked.length,completeMarks:marked.length===opened.length,
   winRate:completed.length?completed.filter(row=>row.netReturn>0).length/completed.length:null,
   targetRate:filled?completed.length/filled:null,
   average:completed.length?realized/modeledInvestment/completed.length*100:null};
}
function performancePercent(value,fraction=false){
 if(!Number.isFinite(value))return '—';
 return new Intl.NumberFormat(rankfolioLocale,{style:'percent',maximumFractionDigits:fraction?1:2}).format(
   fraction?value:value/100);
}
const performanceDate=t=>Number.isFinite(t)?esc(changeTime.format(t*1000)):'—';
const performanceDuration=row=>{
 if(!row||!Number.isFinite(row.exitAt)||!Number.isFinite(row.entryAt))return '—';
 const minutes=Math.floor((row.exitAt-row.entryAt)/60);
 return [Math.floor(minutes/1440)+'d',Math.floor(minutes%1440/60)+'h',minutes%60+'m'].filter(x=>!/^0[dh]$/.test(x)).join(' ');
};
const performanceMetrics={
 win:['Target-only win rate','Share of target-closed modeled orders with a positive return after estimated costs. Open positions and previously excluded loss closures are not counted.'],
 hit:['Target-hit rate','Share of filled orders that have reached their profit target so far. Open orders remain in the denominator.'],
 average:['Average net return','Average return on closed orders after estimated costs.'],
 sample:['Signal sample','Published signals eligible for a modeled entry in this view.'],
 closed:['Closed trades','Modeled orders that reached their profit target.'],
 open:['Open trades','All open modeled positions in this view, including positions awaiting a qualifying profit target or price update.'],
 realized:['Realized profit','Net modeled profit from orders that reached the target. Dollar amounts assume $10,000 per filled order.'],
 unrealized:['Open P/L','Net mark-to-market profit or loss on open orders, including estimated exit costs. Dollar amounts assume $10,000 per filled order.'],
 combined:['Combined P/L','Realized profit plus open P/L. Portfolio return uses $10,000 allocated to each filled order, without reinvesting.'],
 shortest:['Shortest time open','Elapsed time from entry to the fastest profitable exit. Closed orders are listed from shortest to longest.'],
 longest:['Longest time open','Elapsed time from entry to the slowest profitable exit. Closed orders are listed from longest to shortest.']
};
const entryPerformanceDialog=document.createElement('dialog');
entryPerformanceDialog.className='strategyDialog performanceDialog';
entryPerformanceDialog.setAttribute('aria-labelledby','performanceMetricTitle');
document.body.append(entryPerformanceDialog);
function performanceScores(row){
 const format=new Intl.NumberFormat(rankfolioLocale,{maximumFractionDigits:2});
 if(row.cohort==='v4-paper')return Number.isFinite(row.compositeScore)?'V4 model score '+format.format(row.compositeScore)+'/100':'V4 model score unavailable';
 if(row.cohort==='v3-paper'){
   const composite=Number.isFinite(row.compositeScore)?'V3 '+format.format(row.compositeScore)+'/100':'V3 —';
   return composite+(Object.keys(row.scores||{}).length?' · '+entryFrames.map(frame=>frame+' '+(Number.isFinite(row.scores?.[frame])?format.format(row.scores[frame]):'—')).join(' · '):'');
 }
 return (Object.keys(row.scores||{}).length>3?entryFrames:['1W','1D','1H']).map(frame=>frame+' '+(Number.isFinite(row.scores?.[frame])
   ?format.format(row.scores[frame]):'—')).join(' · ');
}
function performanceExitStrategy(row){
 if(row.profitStrategy==='onePercent')return '1% net profit target';
 if(row.profitStrategy==='yearHigh')return 'Near or above 52-week high · 1% net';
 if(row.profitStrategy==='daily')return Number.isFinite(row.profitExitPrice)?'Daily ATR and resistance':'Daily target did not qualify';
 return completedPerformance.has(row.status)?'Previous exit rule':'Awaiting daily price history';
}
function relatedModeledTrade(signal,rows){
 if(signal.status!=='skippedOpen')return null;
 let position=null;
 for(const row of rows){
   if(row.symbol!==signal.symbol||row.cohort!==signal.cohort||
      !Number.isFinite(row.entryAt)||row.entryAt>signal.publishedAt||
      (row.status!=='open'&&!(completedPerformance.has(row.status)&&row.exitAt>signal.publishedAt)))continue;
   if(!position||position.entryAt<row.entryAt)position=row;
 }
 return position;
}
function performancePeak(row){
 return Number.isFinite(row.peakReturn)&&row.peakDate?
   '<strong>'+esc(performancePercent(row.peakReturn))+'</strong><br><small>'+esc(rankingDate(row.peakDate))+'</small>':'—';
}
function performanceOrderDetails(signal){
 const row=signal;
 const status=performanceStatuses[row.status]||'Data pending';
 const field=(label,value)=>'<div><dt>'+label+'</dt><dd>'+value+'</dd></div>';
 let details=field('Published',performanceDate(signal.publishedAt));
 if(Number.isFinite(row.entryPrice)){
   const strategy=row.cohort==='v4-paper'?'V4':row.cohort==='v3-paper'?'V3':row.entryRules==='three-frame-v1'?'V1':['six-frame-v1','six-frame-v2'].includes(row.entryRules)?'V2':null;
   if(strategy)details+=field('Entry strategy',strategy);
   details+=field('Modeled entry price',esc(money(row.entryPrice)))+field('Time opened',performanceDate(row.entryAt));
 }
 details+=field('Technical scores',esc(performanceScores(signal)));
 if(row.modeledReplay&&row.status==='pending')details+=field('Outcome reason','Awaiting historical price replay');
 if(row.reason)details+=field('Outcome reason',esc(row.reason));
 if(!row.entryPrice&&row.exitPolicy==='daily'&&Number.isFinite(row.target))details+=field('Daily signal target',esc(money(row.target)));
 if(Number.isFinite(row.entryPrice)){
   details+=field('Profit exit price',row.status==='open'&&!Number.isFinite(row.profitExitPrice)?'Awaiting qualifying target':esc(money(row.profitExitPrice)))+field('Exit strategy',performanceExitStrategy(row));
   details+=field('Peak return after entry',performancePeak(row));
   if(Number.isFinite(row.priorYearHigh))details+=field('Prior 52-week high',esc(money(row.priorYearHigh)));
   if(Number.isFinite(row.dailyResistance))details+=field('Daily resistance',esc(money(row.dailyResistance)));
   if(Number.isFinite(row.dailyAtr))details+=field('14-day ATR',esc(money(row.dailyAtr)));
   if(completedPerformance.has(row.status)){
     details+=field('Modeled exit price',esc(money(row.exitPrice)))+field('Time closed',performanceDate(row.exitAt))+
       field('Order duration',esc(performanceDuration(row)));
   }else if(row.status==='open'){
     details+=field(row.markSource?esc(row.markSource)+' price':'Latest modeled price',esc(money(row.markPrice)))+field('Price as of',performanceDate(row.markAt));
   }
   if(row.status==='open'||completedPerformance.has(row.status)){
     details+=field('Net return',esc(performancePercent(row.netReturn)))+
       field(row.status==='open'?'Open P/L':'Realized profit',esc(money(modeledProfit(row.netReturn))));
   }
 }
 return '<li class="performanceOrder"><header><strong>'+esc(row.symbol)+'</strong><span>'+esc(status)+'</span></header>'+
   '<dl>'+details+'</dl></li>';
}
function showPerformanceMetric(key,strategyKey){
 const metric=performanceMetrics[key];
 if(!metric)return;
 const allRows=scorecardRows();
 const strategy=scorecardStrategies(allRows)[strategyKey];
 if(!strategy||strategy.available===false)return;
 const rows=strategy.rows;
 const stats=summarizePerformance(rows);
 const recent=(a,b)=>b.publishedAt-a.publishedAt;
 let orders;
 switch(key){
   case 'sample': orders=rows.slice().sort(recent);break;
   case 'open': orders=stats.opened.slice().sort(recent);break;
   case 'unrealized': orders=stats.opened.slice().sort(recent);break;
   case 'combined':
   case 'hit': orders=[...stats.completed,...stats.opened].sort(recent);break;
   case 'shortest': orders=stats.completed;break;
   case 'longest': orders=stats.completed.slice().reverse();break;
   default: orders=stats.completed.slice().sort(recent);
 }
 showPerformanceOrders(strategy.name+' · '+metric[0],metric[1],orders,'No stock orders contribute to this tile yet.',
   ['open','closed','realized','unrealized','combined'].includes(key));
}
function performanceOrdersList(orders){
 return '<ul class="performanceOrders">'+orders.map(performanceOrderDetails).join('')+'</ul>';
}
function showPerformanceOrders(title,description,orders,emptyMessage,report=false){
 const list=orders.length?performanceOrdersList(orders):
   '<p>'+esc(emptyMessage)+'</p>';
 entryPerformanceDialog.innerHTML='<form method="dialog"><button class="strategyClose" aria-label="Close">×</button></form>'+
   '<h2 id="performanceMetricTitle">'+esc(title)+'</h2><p>'+esc(description)+'</p>'+
   (report?'<div class="performanceReport"></div>':'<p><strong>Sample size</strong> '+orders.length+'</p>'+list);
 if(report)renderPerformanceReport(entryPerformanceDialog.querySelector('.performanceReport'),orders,emptyMessage);
 entryPerformanceDialog.showModal();
}

function performancePeriod(day,group){
 if(group==='daily')return day;
 if(group==='monthly')return day.slice(0,7)+'-01';
 const date=new Date(day+'T00:00:00Z');
 date.setUTCDate(date.getUTCDate()-(date.getUTCDay()+6)%7);
 return date.toISOString().slice(0,10);
}
function performanceReportPeriods(orders,group){
 const periods=new Map();
 const periodFor=stamp=>{
   const key=performancePeriod(strategyDate.format(stamp*1000),group);
   if(!periods.has(key))periods.set(key,{opened:0,closed:0,realized:0,openPL:0,missingMarks:0,orders:new Set()});
   return periods.get(key);
 };
 for(const order of orders){
   if(Number.isFinite(order.entryAt)){
     const period=periodFor(order.entryAt);
     period.opened++;
     period.orders.add(order);
     if(order.status==='open'){
       if(Number.isFinite(order.netReturn))period.openPL+=modeledProfit(order.netReturn);
       else period.missingMarks++;
     }
   }
   if(completedPerformance.has(order.status)&&Number.isFinite(order.exitAt)){
     const period=periodFor(order.exitAt);
     period.closed++;
     period.realized+=modeledProfit(order.netReturn)??0;
     period.orders.add(order);
   }
 }
 return periods;
}

function renderPerformanceReport(host,orders,emptyMessage){
 host.innerHTML='<div class="performanceReportControls"><label>Group trades by <select data-report-group>'+
   '<option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>'+
   '</select></label><label>Report date <input type="date" data-report-date></label></div>'+
   '<p class="small">New York time. Weeks start Monday. Open P/L uses the latest available mark, grouped by entry date. Realized P/L is grouped by exit date.</p>'+
   '<div class="performanceReportChart" role="group" aria-label="Modeled orders by period"></div>'+
   '<div class="performanceReportDetails" aria-live="polite"></div>';
 const group=host.querySelector('[data-report-group]');
 const date=host.querySelector('[data-report-date]');
 const chart=host.querySelector('.performanceReportChart');
 const details=host.querySelector('.performanceReportDetails');
 const initial=performanceReportPeriods(orders,'daily');
 date.value=[...initial.keys()].sort().at(-1)||strategyDate.format(Date.now());
 let periods;
 const label=key=>new Intl.DateTimeFormat(rankfolioLocale,{
   timeZone:'UTC',month:'short',day:group.value==='monthly'?undefined:'numeric',year:'numeric'
 }).format(new Date(key+'T00:00:00Z'));
 function select(key,strategy=''){
   for(const button of chart.querySelectorAll('[data-report-period]'))
     button.setAttribute('aria-pressed',String(button.dataset.reportPeriod===key&&
       (button.dataset.reportExitStrategy||'')===strategy));
   const period=periods.get(key);
   const selectedOrders=[...period.orders].filter(order=>!strategy||performanceExitStrategy(order)===strategy);
   details.innerHTML='<h3>'+esc(label(key))+'</h3><p><strong>Total modeled executions</strong> '+(period.opened+period.closed)+
     ' · <strong>Opened</strong> '+period.opened+' · <strong>Closed</strong> '+period.closed+'</p>'+
     '<p><strong>Realized P/L</strong> '+esc(money(period.realized))+' · <strong>Open P/L</strong> '+
     esc(periodPL(period))+'</p>'+
     (strategy?'<h4>'+esc(strategy)+'</h4>':'')+
     (selectedOrders.length?performanceOrdersList(selectedOrders.sort((a,b)=>b.entryAt-a.entryAt)):
       '<p>'+esc(orders.length?'No modeled executions in this period.':emptyMessage)+'</p>');
 }
 function draw(){
   periods=performanceReportPeriods(orders,group.value);
   const selected=performancePeriod(date.value||strategyDate.format(Date.now()),group.value);
   const keys=[...periods.keys()].filter(key=>key<=selected).sort().slice(-12);
   if(!keys.includes(selected))keys.push(selected);
   if(!periods.has(selected))periods.set(selected,{opened:0,closed:0,realized:0,openPL:0,missingMarks:0,orders:new Set()});
   const maximum=Math.max(1,...keys.flatMap(key=>[periods.get(key).opened,periods.get(key).closed]));
   const magnitude=Math.max(1,...keys.flatMap(key=>[Math.abs(periods.get(key).realized),Math.abs(periods.get(key).openPL)]));
   const countBar=(className,value)=>'<span class="performanceReportBar '+className+'" style="--bar:'+(100*value/maximum)+'%"></span>';
   const plBar=(className,value)=>'<span class="performanceReportPLBar '+className+(value<0?' loss':'')+
     '" style="--bar:'+(50*Math.abs(value)/magnitude)+'%"></span>';
   chart.innerHTML=keys.map(key=>{
     const p=periods.get(key);
     const strategies=new Map();
     for(const order of p.orders){
       const strategy=performanceExitStrategy(order);
       strategies.set(strategy,(strategies.get(strategy)||0)+1);
     }
     const strategyButtons=[...strategies].map(([strategy,count])=>
       '<button type="button" data-report-period="'+esc(key)+'" data-report-exit-strategy="'+esc(strategy)+
       '" aria-pressed="false">'+esc(strategy)+' <strong>('+count+')</strong></button>').join('');
     return '<div class="performanceReportPeriod"><button type="button" data-report-period="'+esc(key)+'" aria-pressed="false">'+
       '<strong>'+esc(label(key))+'</strong><span>Total modeled executions '+(p.opened+p.closed)+'</span>'+
       '<span class="performanceReportTrack" aria-hidden="true">'+countBar('opened',p.opened)+'</span><span>Opened '+p.opened+'</span>'+
       '<span class="performanceReportTrack" aria-hidden="true">'+countBar('closed',p.closed)+'</span><span>Closed '+p.closed+'</span>'+
       '<span class="performanceReportTrack performanceReportZero" aria-hidden="true">'+plBar('closed',p.realized)+'</span>'+
       '<span>Realized P/L '+esc(money(p.realized))+'</span>'+
       '<span class="performanceReportTrack performanceReportZero" aria-hidden="true">'+(p.missingMarks?'':plBar('opened',p.openPL))+'</span>'+
       '<span>Open P/L '+esc(periodPL(p))+'</span></button>'+
       (strategyButtons?'<div class="performanceReportStrategies" role="group" aria-label="Exit strategy">'+strategyButtons+'</div>':'')+
       '</div>';
   }).join('');
   select(selected);
 }
 group.addEventListener('change',draw);
 date.addEventListener('change',draw);
 chart.addEventListener('click',event=>{
   const button=event.target.closest('[data-report-period]');
   if(!button)return;
   date.value=button.dataset.reportPeriod;
   select(date.value,button.dataset.reportExitStrategy||'');
   details.scrollIntoView({block:'nearest'});
 });
 draw();
}

// Display checks only: never mutate the source ledger, entry tracker or routing state.
function scorecardFill(row){
 const positive=n=>Number.isFinite(n)&&n>0;
 return positive(row.entryPrice)&&positive(row.entryAt)&&row.entryAt>=row.publishedAt&&
   (row.status==='open'||(row.status==='target'&&positive(row.exitPrice)&&
     positive(row.exitAt)&&row.exitAt>=row.entryAt&&Number.isFinite(row.netReturn)));
}
function scorecardStrategies(rows,view=entryPerformanceView){
 const groups={};
 const names={v1:'V1 · Previous three timeframes',v2:'V2 · Six timeframes',v1paper:'V1 · Private paper',v2paper:'V2 · Private paper',v3:'V3 · Advanced composite',v4:'V4 · AI Precision'};
 for(const row of rows){
   if(!row.symbol||!Number.isFinite(row.publishedAt)||row.publishedAt<=0)continue;
   let key;
   if(view==='paper'){
     if(!currentV3Performance())continue;
     key={'v1-paper':'v1paper','v2-paper':'v2paper','v3-paper':'v3','v4-paper':'v4'}[row.cohort];
   }else if(view==='live'||view==='comparison'){
     if(row.cohort!==view&&!(view==='live'&&row.cohort==='v1-live'))continue;
     if(row.cohort==='v1-live'||row.entryRules==='three-frame-v1'||row.strategyVersion==='V1')key='v1';
     else if(['six-frame-v1','six-frame-v2'].includes(row.entryRules)||row.strategyVersion==='V2')key='v2';
   }
   if(!key||!scorecardFill(row))continue;
   // A reported return without a valid, dated price is not a verified open mark.
   const display=row.status==='open'&&!(Number.isFinite(row.markPrice)&&row.markPrice>0&&
     Number.isFinite(row.markAt)&&row.markAt>=row.entryAt&&Number.isFinite(row.netReturn))
     ?{...row,markPrice:null,markAt:null,netReturn:null}:row;
   (groups[key]??={name:names[key],rows:[]}).rows.push(display);
 }
 return Object.fromEntries(Object.keys(names).filter(key=>groups[key]).map(key=>[key,groups[key]]));
}
function availableScorecardViews(rows){
 return Object.keys(performanceViews).filter(view=>Object.keys(scorecardStrategies(rows,view)).length);
}
function showStrategyOrders(key){
 const rows=scorecardRows();
 const strategy=scorecardStrategies(rows)[key];
 if(!strategy||strategy.available===false)return;
 const stats=summarizePerformance(strategy.rows);
 showPerformanceOrders(strategy.name,'Modeled order activity',[...stats.opened,...stats.completed],'No filled modeled orders for this strategy.',true);
}

function strategyMetricTiles(strategy,rows,available=true){
 const stats=summarizePerformance(rows);
 const tile=(key,value,detail='')=>'<button type="button" class="tile" data-performance-metric="'+key+'" data-metric-strategy="'+strategy+'" aria-haspopup="dialog"'+(available?'':' disabled')+'><span>'+
   performanceMetrics[key][0]+'</span><strong>'+esc(available?value:'—')+'</strong><small>'+esc(available?detail:'')+'</small></button>';
 const pl=paperPL(stats);
 return '<div class="monitorTiles performanceTiles">'+
   tile('realized',money(stats.realized))+tile('unrealized',pl.open,pl.note)+
   tile('combined',pl.combined,[pl.pct,pl.note].filter(Boolean).join(' · '))+
   (stats.closed?tile('win',performancePercent(stats.winRate,true),stats.closed+' target-closed trades'):'')+
   tile('hit',performancePercent(stats.targetRate,true),stats.filled+' filled orders')+
   (stats.closed?tile('average',performancePercent(stats.average),stats.closed+' closed trades'):'')+
   tile('open',stats.open)+tile('closed',stats.closed)+
   (stats.closed?tile('shortest',performanceDuration(stats.completed[0]))+tile('longest',performanceDuration(stats.completed.at(-1))):'')+'</div>';
}

function renderEntryPerformance(){
 const data=entryPerformanceData||{rows:[]};
 const allRows=scorecardRows();
 const views=availableScorecardViews(allRows);
 if(!views.includes(entryPerformanceView)){entryPerformanceView=views[0]||'live';entryPerformanceLimit=30}
 const group=views.map(id=>'<button data-performance-view="'+id+'" aria-pressed="'+(id===entryPerformanceView)+'">'+performanceViews[id]+'</button>').join('');
 const independent=entryPerformanceView==='live'&&typeof independentPanel==='function'?'<details class="performanceComparison"><summary>Research monitors</summary>'+independentPanel()+trendPanel()+'</details>':'';
 if(independent){queueMicrotask(refreshIndependent);queueMicrotask(refreshTrend);queueMicrotask(refreshAdaptive)}
 const top=settingsTabs()+(views.length?'<div class="companyTabs performanceTabs" role="group" aria-label="Scorecard views">'+group+'</div>':'')+
   '<div class="monitorActions"><button id="refreshEntryPerformance">Refresh scorecard</button> <a href="https://rankfolio-quotes.onrender.com/api/schwab/live-data#scorecard">Open private Schwab replay</a> <a href="v4.html">V4 public research</a></div>';
 if(!views.length){
   settingsPanel.innerHTML=top+'<p role="status">'+(!entryPerformanceData&&!entryPerformanceError?'Loading signal scorecard…':'No validated modeled trades available. Refresh to check again.')+'</p>'+independent;
   return;
 }
 const strategies=scorecardStrategies(allRows);
 const forecasts=Object.entries(strategies).flatMap(([key,{rows}])=>rows.map(row=>({...row,displayVersion:key.replace('paper',' paper').toUpperCase()})))
   .sort((a,b)=>b.publishedAt-a.publishedAt);
 const comparisonBody=entryPerformanceView==='comparison'
   ?'<p class="small">The 70+ and 75+ rules may include the same breakout; do not add their results together.</p>':'';
 const cohorts=[['live','75+'],['comparison','70+']].map(([cohort,label])=>[label,scorecardStrategies(data.rows,cohort).v2]).filter(([,strategy])=>strategy);
 const comparison=entryPerformanceView==='comparison'&&cohorts.length===2?'<details class="performanceComparison" open>'+
   '<summary>Compare 75+ and 70+ rules</summary><p class="small">V2 modeled fills only</p>'+
   '<div class="performanceScroll"><table><thead><tr><th scope="col">Rule</th><th scope="col">Entries</th><th scope="col">Closed</th><th scope="col">Target-hit rate</th><th scope="col">Average net return</th></tr></thead><tbody>'+
   cohorts.map(([label,strategy])=>{
     const m=summarizePerformance(strategy.rows);
     return '<tr><th scope="row">'+label+'</th><td>'+m.filled+'</td><td>'+m.closed+'</td><td>'+esc(performancePercent(m.targetRate,true))+'</td><td>'+esc(performancePercent(m.average))+'</td></tr>';
   }).join('')+'</tbody></table></div></details>':'';
 const rows=forecasts.slice(0,entryPerformanceLimit).map(signal=>{
   const row=signal;
   const filled=Number.isFinite(row.entryPrice);
   const closed=completedPerformance.has(row.status);
   const pending=row.status==='pending';
   const status=(pending&&row.modeledReplay?'Awaiting historical price replay':(performanceStatuses[row.status]||'Data pending'));
   const priceTime=(price,time)=>esc(money(price))+'<br><small>'+performanceDate(time)+'</small>';
   const mark=closed?priceTime(row.exitPrice,row.exitAt):row.status==='open'&&Number.isFinite(row.markPrice)?priceTime(row.markPrice,row.markAt):'';
   const outcome=mark+(Number.isFinite(row.netReturn)?
     '<br><strong>'+esc(performancePercent(row.netReturn))+'</strong><br><small>'+
     (closed?'Realized P/L ':'Open P/L ')+esc(money(modeledProfit(row.netReturn)))+'</small>':'');
   const target=row.profitExitPrice??(row.exitPolicy==='daily'?row.target:null);
   return '<tr><th scope="row">'+esc(row.symbol)+'<br><small>'+esc(signal.displayVersion)+' · '+esc(status)+'</small></th>'+
     '<td>'+performanceDate(signal.publishedAt)+'</td><td>'+esc(performanceScores(signal))+'</td>'+
     '<td>'+(filled?priceTime(row.entryPrice,row.entryAt):pending?'Awaiting modeled entry':'No modeled fill')+'</td>'+
     '<td>'+esc(money(target))+(filled?'<br><small>'+esc(performanceExitStrategy(row))+'</small>':Number.isFinite(target)?'<br><small>Signal target</small>':'')+'</td>'+
     '<td>'+(outcome||esc(row.reason||status))+(closed?'<br><small>'+esc(performanceDuration(row))+'</small>':'')+'</td>'+
     '<td>'+performancePeak(row)+'</td></tr>';
 }).join('');
 const results=rows?'<div class="performanceScroll" tabindex="0" role="region" aria-label="Signal outcomes">'+
   '<table><thead><tr><th scope="col">Ticker</th><th scope="col">Published</th><th scope="col">Technical scores</th>'+
   '<th scope="col">First modeled entry</th><th scope="col">Profit exit price</th><th scope="col">Latest mark or exit · P/L after costs</th><th scope="col">Peak return after entry</th></tr></thead>'+
   '<tbody>'+rows+'</tbody></table></div>':'<p role="status">No confirmations recorded in this view.</p>';
 const v3Status=currentV3Performance();
 const v3Note=v3Status?(v3Status.enabled?'Simulation enabled':'Simulation disabled · saved results remain visible'):
   (v3PerformanceError||'Loading private V3 scorecard…');
 const v4Note=v3Status?.v4?(v3Status.v4.enabled?'Schwab simulation enabled':'Simulation off · saved results remain visible'):(v3PerformanceError||'Awaiting private V4 data');
 const versionsPanel=(v3Status&&v3PerformanceError?'<p role="status">Refresh failed · showing saved results from '+performanceDate(v3Status.updatedAt)+'</p>':'')+'<div class="monitorTiles scorecardVersions">'+Object.entries(strategies).map(([key,{name,rows,available=true}])=>{
 if(!available)return '<div class="tile"><strong>'+name+'</strong><p>'+esc(key==='v4'?v4Note:v3Note)+'</p><p>Entries — · Closed — · Open —</p><p>Realized — · Open P/L —</p><p>Combined — · Average closed return —</p></div>';
 
 const s=summarizePerformance(rows),pl=paperPL(s);return '<button type="button" class="tile" data-performance-strategy="'+key+'" aria-haspopup="dialog"><strong>'+name+'</strong><p>'+s.filled+' entries · '+s.closed+' closed · '+s.open+' open</p><p>Realized '+money(s.realized)+' · Open P/L '+esc(pl.open)+'</p><p>Combined '+esc([pl.combined,pl.note].filter(Boolean).join(' · '))+(s.closed?' · Average closed return '+performancePercent(s.average):'')+'</p></button>'}).join('')+'</div>';
 const strategyDetails=Object.entries(strategies).map(([key,{name,rows,available=true}])=>
   '<section aria-labelledby="scorecard-'+key+'"><h3 id="scorecard-'+key+'">'+esc(name)+'</h3>'+
   (key.endsWith('paper')?'<p class="small">'+(v3Status[key.slice(0,2)].enabled?'Simulation enabled':'Simulation off · saved results retained')+' · Schwab five-minute bars · <a href="'+schwabCardsOrigin+'/api/schwab/settings#paper">Paper settings</a></p>':'')+
   (key==='v4'?'<p class="small" role="status">'+esc(v4Note)+' · Private Schwab paper fills. Target-only exits. <a href="'+schwabCardsOrigin+'/api/schwab/settings">V4 settings</a></p>':'')+
   (key==='v3'?'<p class="small" role="status">'+esc(v3Note)+' · Private Schwab paper trading. '+
     (!available&&(!validSchwabSession(schwabCardSession)||v3PerformanceError.startsWith('Connect Schwab'))?'<a href="'+schwabCardsOrigin+'/api/schwab/card-connect">Connect Schwab</a>':'<a href="'+schwabCardsOrigin+'/api/schwab/settings">V3 trading settings</a>')+
     '</p>':'')+
   strategyMetricTiles(key,rows,available)+'</section>').join('');
 const sourceNote=entryPerformanceView==='paper'?'Private paper simulation · not actual Schwab orders.':'Published modeled outcomes · not actual Schwab orders.';
 const asOf=entryPerformanceView==='paper'?v3Status?.updatedAt:data.updatedAt;
 const notice='<p class="small" role="status">'+sourceNote+' '+(Number.isFinite(asOf)?'Ledger as of '+performanceDate(asOf)+'. ':'')+
   'Only priced entries with identifiable strategies are shown. Pending, skipped and incomplete records remain in the ledger. $10,000 modeled per entry. Target-only exits exclude open losses from the closed-trade win rate.'+
   (entryPerformanceView!=='paper'&&data.removedLossOrders>0?' '+esc(data.removedLossOrders)+' legacy loss closures were excluded by a previous ledger reset; this is not a complete historical track record.':'')+'</p>';
 settingsPanel.innerHTML=top+notice+versionsPanel+strategyDetails+comparisonBody+comparison+results+independent+
   (forecasts.length>entryPerformanceLimit?'<button id="moreEntryPerformance">Show more trades</button>':'')+
   '<details class="performanceComparison"><summary>How outcomes are measured</summary><p class="small">Each stock can have one open order per strategy and view. For new V1–V3 entries at or above 99% of the prior 52-week high, the target is 1% net after estimated costs. Otherwise, daily exits use 14-day ATR from completed daily candles, capped below nearby daily resistance, with at least 1.5× estimated reward to risk. If the daily target does not qualify, the order uses a 1% net profit target.</p>'+
   '<p class="small">This is a profit-only model. The closed-order win rate excludes all open positions, including positions with unrealized losses. Peak return uses available highs after the modeled entry and is shown after estimated costs. V3 records the peak from available replay bars through its final simulation update; it does not continue updating after closure.</p>'+
   '<p class="small">Estimated round-trip costs: '+esc(data.costBps??'Not reported')+' basis points. Legacy loss-closed orders removed at reset: '+esc(data.removedLossOrders??'Not reported')+'.</p></details>'+
   (entryPerformanceError?'<p role="status">The latest update could not load. Showing the last available scorecard.</p>':'');
}
function loadEntryPerformance(){
 if(entryPerformanceRequest)return entryPerformanceRequest;
 const privateUpdate=loadV3Performance().finally(()=>{renderEntryTrackerResults();if(settingsOpen&&settingsView==='entryPerformance')renderEntryPerformance()});
 entryPerformanceRequest=loadUpdateJSON(signalFeed+'entry-performance.json?v='+Math.floor(Date.now()/60000))
   .then(result=>{
     if(!Array.isArray(result.rows)||result.performanceVersion!==2)throw Error();
     entryPerformanceData=result;
     livePositions=new Map();
     skippedEntryIds=new Set();
     for(const row of result.rows){
       if(row.cohort!=='live')continue;
       if(row.status==='skippedOpen'){skippedEntryIds.add(row.id);continue}
       const state=livePositions.get(row.symbol)||{open:false,closedAt:0};
       if(['open','pending','dataMissing'].includes(row.status))state.open=true;
       if(row.status==='target')state.closedAt=Math.max(state.closedAt,row.exitAt||0);
       livePositions.set(row.symbol,state);
     }
     refreshEntryView();
     renderEntryTrackerResults();
     document.querySelectorAll('[data-signal]').forEach(el=>{
       const symbol=el.dataset.signal;
       el.innerHTML=cardSignal(signalCache.get(symbol)?.value,symbol);
     });
     drawSignalDetail();
     entryPerformanceError=false;
   })
   .catch(()=>{entryPerformanceError=true;renderEntryTrackerResults()})
   .then(()=>privateUpdate)
   .finally(()=>{
     entryPerformanceRequest=null;
     if(settingsOpen&&settingsView==='entryPerformance')renderEntryPerformance();
   });
 return entryPerformanceRequest;
}

function renderMonitor(){
 if(!settingsOpen)return;
 if(settingsView==='trading'){renderTradingSettings();return}
 if(settingsView==='gradeHistory'){renderGradeHistory();return}
 if(settingsView==='entryTracker'){renderEntryTracker();return}
 if(settingsView==='entryPerformance'){renderEntryPerformance();return}
 const scan=monitorStatus, now=Date.now()/1000;
 const sessions=scan?.sessions||[];
 const marketOpen=sessions.some(([start,end])=>now>=start&&now<=end);
 const offset=7*60; // Primary scan slots at :07, :22, :37 and :52.
 const interval=15*60, grace=interval-1;
 const next=sessions.map(([start])=>Math.ceil((Math.max(now,start)-offset)/interval)*interval+offset)
   .find((slot,i)=>slot<=sessions[i][1]+grace);
 const count=scan?scan.complete+scan.partial:null;
 const state=!scan?'Awaiting scan data':!marketOpen&&sessions.length?'Outside market hours':now-scan.finished>interval+grace?'Scan delayed':count?'Recent scan completed':'Scan could not get data';
 const today=scanIsToday(scan);
 const stamp=t=>t?chartTime(t):'—';
 const tile=(label,value,tone='')=>'<div class="tile '+tone+'"><span>'+label+'</span><strong>'+esc(value??'—')+'</strong></div>';
 const signalTile=(side,tone)=>'<button type="button" class="tile '+tone+'" data-daily-signal="'+side+'" aria-haspopup="dialog"><span>'+
   side+' signals today</span><strong>'+esc(scan?(today?(side==='BUY'?(scan.dailySignals?.BUY||[]).filter(event=>allowBuySignal(event.symbol,{...event,side})).length:scan.signals?.[side]??0):0):'—')+'</strong></button>';
 settingsPanel.innerHTML=settingsTabs()+renderRefreshAll()+
   '<label class="rankfolioAppearance">Appearance <select id="rankfolioTheme"><option value="light"'+
   (document.documentElement.dataset.theme!=='dark'?' selected':'')+'>Light</option><option value="dark"'+
   (document.documentElement.dataset.theme==='dark'?' selected':'')+'>Dark</option></select></label>'+scoreSettings()+alertFrequencySettings()+'<h2>Signal Engine Monitor</h2><div class="monitorTiles">'+tile('Engine status',state)+tile('Stocks monitored',scan?count+' / '+scan.universe:'—')+signalTile('BUY','gain')+signalTile('SELL','loss')+tile('Last successful scan',stamp(scan?.lastSuccess||(count?scan.finished:null)))+tile('Next scheduled scan',stamp(next))+'</div><p class="small">Scans scheduled 7 minutes after each 15-minute candle closes during market hours. Automatic runs can arrive late.</p><dl class="monitorChecks"><dt>Market data, last scan</dt><dd>'+(!scan?'Awaiting scan':scan.rateLimited?'Rate limited':count===scan.universe&&scan.complete===scan.universe?'Connected':count?'Partial coverage':'Unavailable')+'</dd><dt>Notification service</dt><dd>'+(pushStatus?.configured?'Configured':pushStatus===false?'Unavailable':'Checking')+'</dd><dt>Failed notifications</dt><dd>'+esc(pushStatus?.failed??'—')+'</dd></dl><p class="small">Delivery failures in the last 24 hours recorded by the current service instance.</p><div class="monitorActions"><button id="alertToggle" aria-pressed="'+alertsEnabled+'">'+(alertsEnabled?'Disable':'Enable')+' device notifications</button><button id="testSignal">Send test notification</button><a class="monitorRun" href="https://github.com/pbraza07/Stock_ETF-Tracker/actions/workflows/rankfolio_monitor.yml" target="_blank" rel="noopener">Run scanner now ↗</a><button id="refreshMonitor">Refresh</button></div><p class="small">On GitHub, select Run workflow while signed into an account with repository access.</p><p role="status">'+esc(pushMessage)+'</p>'+renderDataUpdates();
 renderDailySignals(scan);
}
async function loadUpdateJSON(url){
 const response=await fetch(url,{signal:AbortSignal.timeout(18000),cache:'no-cache'});
 if(!response.ok)throw Error();
 return response.json();
}
function refreshDataUpdates(force){
 if(dataCheckPending||(!force&&Date.now()-lastDataCheck<120000))return;
 lastDataCheck=Date.now();
 const [base,target]=fxBase===fxTarget?['USD','BRL']:[fxBase,fxTarget];
 const pair=base+' / '+target;
 const checks=[(async()=>{
   if(schwabCardSession)await refreshSchwabCards(new Set(Object.values(schwabCheckSymbols)));
   await Promise.allSettled(Object.entries(quoteChecks).map(async ([key,[path]])=>{
     const q=schwabCard(schwabCheckSymbols[key]);
     if(Number.isFinite(q?.price)&&Number.isFinite(q?.at)&&q.at>0){
       checkedQuotes[key]=q.at/1000;
       checkedQuoteSources[key]=q.retained||schwabCardProblem?'Schwab last known quote':q.realtime===true?'Schwab real-time':q.realtime===false?'Schwab delayed':'Schwab entitlement unverified';
       return;
     }
     const publicQuote=await loadUpdateJSON(data.api+path);
     if(Number.isFinite(publicQuote.time)&&publicQuote.time>0){
       checkedQuotes[key]=publicQuote.time;
       checkedQuoteSources[key]='Public fallback quote';
     }
   }));
 })()];
 checks.push(loadUpdateJSON(data.api+'/fx/'+base+'/'+target+'/1D').then(q=>{
   if(Number.isFinite(q.time)&&(fxUpdate?.pair!==pair||q.time>=fxUpdate.time))fxUpdate={time:q.time,pair};
 }));
 if(force||Date.now()-lastReferenceCheck>=300000){
   lastReferenceCheck=Date.now();
   checks.push(refreshFxReference());
 }
 dataCheckPending=Promise.allSettled(checks).finally(()=>{
   dataCheckPending=null;
   if(!settingsOpen)return;
   const panel=settingsPanel.querySelector('.dataUpdates');
   panel?.insertAdjacentHTML('afterend',renderDataUpdates());
   panel?.remove();
 });
}
let monitorRequest=0;
async function refreshMonitor(force=false){
 pollHistoricalRefresh(force);
 const request=++monitorRequest;
 refreshDataUpdates(force);
 const [scan,push,published]=await Promise.allSettled([
   loadUpdateJSON(signalFeed+'status.json?v='+Math.floor(Date.now()/60000)),
   loadUpdateJSON(data.api+'/push/status'),
   loadUpdateJSON('data-updates.json'),
 ]);
 if(request!==monitorRequest)return;
 if(scan.status==='fulfilled')monitorStatus=scan.value;
 if(published.status==='fulfilled'&&published.value?.snapshot)publishedUpdates=published.value;
 pushStatus=push.status==='fulfilled'?push.value:false;
 renderMonitor();
}
function openMonitor(){
 $('heading').textContent=settingsView==='entryPerformance'?'Signal Scorecard':'Settings';
 $('stamp').textContent=settingsView==='entryPerformance'?'Published entries and modeled outcomes':'Signal monitoring, device notifications and data updates';
 $('more').hidden=true;
 document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav===(settingsView==='entryPerformance'?'scorecard':'settings')?'page':'false'));
 renderMonitor();
 if(settingsView==='gradeHistory'){loadGradeHistory();return}
 if(settingsView==='entryTracker'){refreshEntryTracker();return}
 if(settingsView==='entryPerformance'){loadEntryPerformance();return}
 syncAlertFrames(true);
 refreshMonitor();
}
setInterval(()=>{
 if(!settingsOpen||document.hidden)return;
 if(settingsView==='entryPerformance')return;
 else if(settingsView==='settings')refreshMonitor();else loadGradeHistory();
},60000);

let signalChartSelection='', signalChartOpen=false;
function drawSignalDetail(){
 const host=$('signalDetail');if(!host)return;
 const record=signalCache.get(selected)?.value, frame=record?.[signalFrame];
 const archived=(archiveCache.get(selected)||[]).filter(e=>e.frame===signalFrame&&allowBuySignal(selected,e));
 const marks=Array.from(new Map([...(frame?.signals||[]).filter(event=>allowBuySignal(selected,event)),...archived].map(e=>[e.time,e])).values()).sort((a,b)=>a.time-b.time);
 const historicPoints=archived.map(e=>[e.time,e.price]);
 const history=archived.length?'<details><summary>Signal history ('+archived.length+')</summary>'+archived.slice().reverse().map(e=>'<p>'+esc(chartTime(e.time)+' · '+e.side+' · '+money(e.price)+' · score '+e.score+'% · '+e.indicators.join(' + '))+'</p>').join('')+'</details>':'';
 const status=monitorStatus?'Last scan '+chartTime(monitorStatus.finished)+' · '+monitorStatus.complete+'/'+monitorStatus.universe+' stocks scored across all '+(monitorStatus.scoreFrames||6)+' timeframes.':'Awaiting published scan status.';
 const selection=selected+'/'+signalFrame;
 if(selection!==signalChartSelection){
   signalChartSelection=selection;
   signalChartOpen=false;
 }
 const hasPrices=Boolean(frame?.points?.length);
 const hasChart=marks.length>0&&(hasPrices||historicPoints.length>0);
 const chartOpen=hasChart&&signalChartOpen;
 host.innerHTML='<h3>Trade signals</h3>'+badges(record,selected)+'<button id="alertToggle" aria-pressed="'+alertsEnabled+'">'+(alertsEnabled?'Disable':'Enable')+' device notifications</button><button id="testSignal">Test notification</button><p class="small">'+esc(pushMessage||status)+'</p>'+history+'<div class="ranges">'+frameNames.map(f=>'<button data-frame="'+f+'" aria-pressed="'+(f===signalFrame)+'">'+f+'</button>').join('')+'</div>';
 const latest=marks.at(-1);
 const summary=hasPrices?(latest?'Latest '+latest.side+' · '+new Date(latest.time*1000).toLocaleString(rankfolioLocale)+' · '+
   money(latest.price)+' ('+latest.indicators.join(' + ')+') · '+latest.rate+'% across '+latest.samples+' held-out historical signals.':
   'No qualifying signal in this window.'):frame?.state||(record===undefined?'Checking signals…':'Signal data unavailable');
 host.insertAdjacentHTML('beforeend','<p>'+esc(summary)+'</p>');
 if(hasChart){
   host.insertAdjacentHTML('beforeend','<button type="button" data-signal-chart-toggle aria-expanded="'+chartOpen+
     '" aria-controls="signalChartPanel">'+(chartOpen?'Hide signal chart':'Show signal chart')+'</button>'+
     '<section id="signalChartPanel"'+(chartOpen?'':' hidden')+'></section>');
 }
 if(hasPrices)host.insertAdjacentHTML('beforeend','<details><summary>Signal criteria</summary><p>Each timeframe tests three trend and momentum combinations separately for buys and sells. The strongest historical lower confidence bound in the training period selects the combination. A later sample needs at least 20 non-overlapping signals, 65% directional moves exceeding 0.1% after four bars, and a 95% Wilson lower bound above 50%. Markers follow that validation window. Historical results exclude trading costs and do not predict a guaranteed return.</p></details>');
 host.onclick=event=>{
   const button=event.target.closest('[data-signal-chart-toggle]');
   if(!button)return;
   signalChartOpen=!chartOpen;
   drawSignalDetail();
   host.querySelector('[data-signal-chart-toggle]')?.focus({preventScroll:true});
 };
 if(!chartOpen)return;
 const panel=host.querySelector('#signalChartPanel');
 if(archived.length){
   panel.insertAdjacentHTML('beforeend','<section class="historicSignals">'+
     chartLine(historicPoints,1,archived,'Archived trigger prices · '+signalFrame)+'</section>');
   enableChartScrub(panel.querySelector('.historicSignals'),historicPoints,archived);
 }
 if(!hasPrices)return;
 panel.insertAdjacentHTML('beforeend','<div class="signalPricePlot"></div>'+
   Object.entries(indicatorNames).map(([code,label],index)=>chartLine(frame.points,index+2,
     marks.filter(event=>event.indicators.includes(code)),label+' ('+code+')')).join(''));
 const pricePlot=panel.querySelector('.signalPricePlot');
 const priceFrame=signalPriceFrame||(priceChartStyle==='candles'?signalFrame:'');
 chartControls(pricePlot,priceFrame,next=>{signalPriceFrame=next},drawSignalDetail);
 if(priceFrame)renderIntervalChart(pricePlot,selected,priceFrame,{marks:priceFrame===signalFrame?marks:[]});
 else pricePlot.insertAdjacentHTML('afterend',chartLine(frame.points,1,marks,'Closing price · '+signalFrame));
 enableChartScrub(panel,frame.points,marks);
}
async function refreshSignals(s){
 const priorGrade=technicalScore(scoreReadings(s));
 signalPending.add(s);
 try{
   const res=await fetch(data.api+'/signals/'+encodeURIComponent(s),{signal:AbortSignal.timeout(30000)});
   if(!res.ok)throw Error();
   const value=await res.json();
   signalCache.set(s,{time:Date.now(),value});


 }catch{signalCache.set(s,{time:Date.now(),value:null})}
   try{
     const [archive,status]=await Promise.all([s+'.json','status.json'].map(async file=>{
       const r=await fetch(signalFeed+file+'?v='+Math.floor(Date.now()/300000),{signal:AbortSignal.timeout(5000)});
       return r.ok?r.json():null;
     }));
     if(archive)archiveCache.set(s,archive);
     if(status)monitorStatus=status;
   }catch{}
 {signalPending.delete(s);
 if(priorGrade!==technicalScore(scoreReadings(s)))refreshGradeOrder(s);else renderScoreBoxes(s);document.querySelectorAll('[data-signal="'+s+'"]').forEach(el=>el.innerHTML=cardSignal(signalCache.get(s)?.value,s));if(s===selected)drawSignalDetail();scheduleSignalScan()}
}
let signalTimer;
function scheduleSignalScan(){
 clearTimeout(signalTimer);
 signalTimer=setTimeout(()=>{
   if(document.hidden||!data?.api)return;
   const scope=new Set([...(fxOpen||changesOpen||(settingsOpen&&!gradeHistoryStock)?[]:visibleSymbols()),...(alertsEnabled?saved:[])]);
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
 if(b.id==='allScoreFrames'){scoreFrames=gradeFrames.slice();saveScoreFrames();renderMonitor()}
 if(b.dataset.dailySignal){
   history.replaceState(null,'','#daily-signals/'+b.dataset.dailySignal);
   openSettingsLink();
   renderDailySignals(monitorStatus);
   return;
 }
 if(b.dataset.dailyStock||b.dataset.settingsStock){
   history.pushState({fromSettingsResults:true},'',settingsResultsHash()+'/stock/'+encodeURIComponent(b.dataset.dailyStock||b.dataset.settingsStock));
   openSettingsLink();
   $('detailPane').querySelector('.scroll').scrollTop=0;
   update();$('back').focus({preventScroll:true});return;
 }
 if(b.dataset.settingsView){
   dailySignalSide=null;
   if(gradeHistoryStock){gradeHistoryStock=null;document.body.classList.remove('detail-open')}
   settingsView=b.dataset.settingsView;
   gradeHistorySlot=null;
   history.replaceState(null,'',location.pathname+location.search+settingsResultsHash());
   update();
   settingsPanel.querySelector('[data-settings-view="'+settingsView+'"]')?.focus();
 }
 if(b.id==='showAllGradeHistory'){
   gradeHistorySlot=null;
   history.replaceState(null,'',location.pathname+location.search+gradeHistoryHash);
   renderGradeHistory();
 }
 if(b.id==='refreshGradeHistory')loadGradeHistory();
 if(b.id==='refreshEntryTracker'){
   b.disabled=true;
   try{await refreshEntryTracker()}finally{b.disabled=false}
 }
 if(b.id==='refreshMonitor')refreshMonitor(true);
 if(b.id==='refreshAllButton')await refreshAllMarketData();
 if(b.id==='refreshFundamentalsButton')await refreshFundamentals();
 if(b.id==='refreshHistoricalButton')await requestHistoricalRefresh();
 if(b.dataset.frame){signalFrame=b.dataset.frame;signalPriceFrame='';drawSignalDetail()}
 if(b.id==='alertToggle'||b.id==='testSignal'){
   const test=b.id==='testSignal';
   try{
     if(!('serviceWorker' in navigator)||!window.PushManager||!window.Notification)throw Error('For iPhone alerts, add RankFolio to your Home Screen and open it there.');
     if((test||!alertsEnabled)&&await Notification.requestPermission()!=='granted')throw Error('Allow notifications in device settings to receive alerts.');
     await navigator.serviceWorker.register('/signal-sw.js');
     const reg=await navigator.serviceWorker.ready;
     let sub=await reg.pushManager.getSubscription();
     if(alertsEnabled&&!test){
       await preferenceSync;
       if(sub){await postDevice('remove',sub);await sub.unsubscribe()}
       alertsEnabled=false;pushMessage='Device alerts disabled.';
     }else{
       const subscribe=async()=>{
         const config=await fetch(data.api+'/push/config').then(r=>r.json());
         if(!config.key)throw Error('Push service unavailable.');
         const key=Uint8Array.from(atob(config.key.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0));
         return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
       }
       if(!sub)sub=await subscribe();
       await postDevice('register',sub);
       if(test){
         try{await postDevice('test',sub)}catch(error){
           if(error.status!==410)throw error;
           await sub.unsubscribe();
           sub=await subscribe();
           await postDevice('test',sub);
         }
       }
       alertsEnabled=true;
       await syncConnectionAlerts(true);
       pushMessage=test?'Test submitted to your device.':'Device alerts enabled for all tracked stocks.';
     }
     localStorage.setItem('rf-alerts',alertsEnabled?'on':'off');
   }catch(error){pushMessage=error.message}
   if(settingsOpen){renderMonitor();refreshMonitor()}else drawSignalDetail();
 }
});

document.addEventListener('click',event=>{
 const strategy=event.target.closest('[data-performance-strategy]');
 if(strategy){showStrategyOrders(strategy.dataset.performanceStrategy);return}
 const metric=event.target.closest('[data-performance-metric]');
 if(metric){showPerformanceMetric(metric.dataset.performanceMetric,metric.dataset.metricStrategy);return}
 const button=event.target.closest('[data-performance-view], #refreshEntryPerformance, #moreEntryPerformance');
 if(!button)return;
 if(button.id==='refreshEntryPerformance'){loadEntryPerformance();return}
 if(button.id==='moreEntryPerformance')entryPerformanceLimit+=30;
 else {entryPerformanceView=button.dataset.performanceView;entryPerformanceLimit=30}
 renderEntryPerformance();
 const active=button.id?'#'+button.id:'[data-performance-view="'+entryPerformanceView+'"]';
 settingsPanel.querySelector(active)?.focus({preventScroll:true});
});

loadEntryPerformance();
setInterval(()=>{if(!document.hidden)loadEntryPerformance()},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&settingsOpen&&settingsView==='entryPerformance')loadEntryPerformance()});
initializeRankfolioLanguage();




// Bind owner-scoped renewal notifications when a previously enabled device opens RankFolio.
syncConnectionAlerts();
