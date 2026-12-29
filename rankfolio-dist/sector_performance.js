'use strict';

const sectorPeriods = {
 '1D':'Day', '5D':'Week · 5 trading days', '1M':'1 month', YTD:'Year to date',
 '1Y':'1 year', '2Y':'2 years', '5Y':'5 years', '10Y':'10 years'
};
const sectorPanel = $('sectorPerformance');
const sectorRankPeriod = $('sectorRankPeriod');
const sectorHoldingSelect = $('sectorHoldingSelect');
let sectorData, sectorLoading, sectorRenderTimer;
const sectorDailyUpdates = new Map();
const sectorDate = /^\d{4}-\d{2}-\d{2}$/;
const sectorIsoDay = date => date.toISOString().slice(0,10);
const sectorPrice = value => Number.isFinite(value) && value > 0;

function sectorCutoff(session, months) {
 const date = new Date(session+'T00:00:00Z');
 const day = date.getUTCDate();
 date.setUTCDate(1);
 date.setUTCMonth(date.getUTCMonth()-months+1,0);
 date.setUTCDate(Math.min(day,date.getUTCDate()));
 return sectorIsoDay(date);
}
function sectorBaseline(closes, cutoff, maxAge) {
 const point = closes.findLast(([day]) => day <= cutoff);
 if(!point || Date.parse(cutoff)-Date.parse(point[0]) > maxAge*86400000)return null;
 return point[1];
}
function sectorReturns(session, latest, reference) {
 const daily = reference.daily;
 const previous = daily.filter(([day]) => day < session);
 const priorYearEnd = (Number(session.slice(0,4))-1)+'-12-31';
 const monthly = reference.monthly.map(([month,price]) => [
   sectorIsoDay(new Date(Date.UTC(Number(month.slice(0,4)),Number(month.slice(5,7)),0))),price
 ]);
 const bases = {
   '1D':latest.prev ?? sectorBaseline(previous,session,7),
   '5D':latest.weekReady ? previous.at(-5)?.[1] : null,
   '1M':sectorBaseline(previous,sectorCutoff(session,1),7),
   YTD:sectorBaseline(previous,priorYearEnd,7),
   '1Y':sectorBaseline(previous,sectorCutoff(session,12),7)
 };
 for(const years of [2,5,10]){
   const cutoff=sectorCutoff(session,years*12);
   bases[years+'Y']=sectorBaseline(monthly,cutoff,40);
 }
 return Object.fromEntries(Object.entries(bases).map(([period,base])=>[
   period,sectorPrice(base)?(latest.price/base-1)*100:null
 ]));
}
function sectorAverage(holdings, period) {
 const values=holdings.map(stock=>stock.returns?.[period]).filter(Number.isFinite);
 return {value:values.length?values.reduce((sum,value)=>sum+value,0)/values.length:null,count:values.length};
}
function sectorCurrentStock(symbol){
 const settled=data.stocks[symbol].settled;
 const quote=quotes.get(symbol)?.value;
 if(sectorDate.test(quote?.trade)&&quote.trade>=settled.trade&&sectorPrice(quote.price)){
   return {day:quote.trade,price:quote.price,prev:sectorPrice(quote.prev)?quote.prev:null,
     prevDate:quote.prevDate,time:quote.time,live:true};
 }
 return {day:settled.trade,price:settled.close,prev:settled.prev,prevDate:settled.prevDate};
}
function sectorHoldingReturns(symbol,session,latest){
 if(latest.day!==session||!sectorPrice(latest.price))return null;
 const reference=sectorData.prices[symbol];
 if(!reference)return null;
 const daily=new Map(reference.daily);
 const extra=sectorDailyUpdates.get(symbol);
 for(const [date,close] of extra?.closes||[])daily.set(date,close);
 const latestKnown=Array.from(daily.keys()).sort().findLast(day=>day<session);
 const weekReady=Boolean(latestKnown&&latestKnown===latest.prevDate);
 if(sectorDate.test(latest.prevDate)&&sectorPrice(latest.prev))daily.set(latest.prevDate,latest.prev);
 return sectorReturns(session,{...latest,weekReady},{
   daily:[...daily].sort(([a],[b])=>a.localeCompare(b)), monthly:reference.monthly
 });
}
function sectorQuoteSymbols(){
 return Object.values(sectorData?.sectors||{}).flat();
}
function queueSectorRender(){
 if(!sectorsOpen||sectorRenderTimer)return;
 sectorRenderTimer=setTimeout(()=>{
   sectorRenderTimer=null;
   if(sectorsOpen)renderSectorResults();
 },450);
}
function updateSectorQuote(symbol,quote){
 if(!sectorsOpen||!sectorData?.prices[symbol])return;
 queueSectorRender();
 const baseline=sectorData.prices[symbol].daily.at(-1)?.[0]||'';
 if(!sectorDate.test(quote.prevDate)||quote.prevDate<=baseline)return;
 const previous=sectorDailyUpdates.get(symbol);
 const through=quote.prevDate;
 if(previous?.through===through)return;
 sectorDailyUpdates.set(symbol,{through,closes:previous?.closes||[]});
 loadCandles(symbol,'1D').then(record=>{
   const date=new Intl.DateTimeFormat('sv-SE',{timeZone:record.zone,year:'numeric',month:'2-digit',day:'2-digit'});
   const closes=record.candles.filter(([stamp,,,,close])=>Number.isFinite(stamp)&&sectorPrice(close))
     .map(([stamp,,,,close])=>[date.format(stamp*1000),close]).filter(([day])=>day<=through);
   if(sectorDailyUpdates.get(symbol)?.through===through)sectorDailyUpdates.set(symbol,{through,closes});
   queueSectorRender();
 }).catch(()=>{
   if(sectorDailyUpdates.get(symbol)?.through===through)sectorDailyUpdates.delete(symbol);
 });
}

const sectorPercent = rankfolioFormatter(Intl.NumberFormat,{style:'percent',signDisplay:'exceptZero',maximumFractionDigits:2});
const formatSectorReturn = value => Number.isFinite(value)?sectorPercent.format(value/100):'—';

function renderSectorResults(){
 if(!sectorData)return;
 const period=sectorRankPeriod.value;
 const tickers=sectorQuoteSymbols();
 const prices=Object.fromEntries(tickers.map(symbol=>[symbol,sectorCurrentStock(symbol)]));
 const current=Object.values(prices);
 const session=current.map(stock=>stock.day).filter(day=>sectorDate.test(day)).sort().at(-1);
 const updated=current.filter(stock=>stock.day===session&&stock.live).map(stock=>stock.time);
 $('sectorPerformanceStamp').innerHTML=session?
   '<span>Market session</span> · '+esc(rankingDate(session))+
   (updated.length?' · <span>Latest quote</span> · '+esc(changeTime.format(Math.max(...updated)*1000))+' · <span>May be delayed</span>':' · <span>Closing prices</span>'):
   'Sector price history is unavailable.';
 const sectors=Object.entries(sectorData.sectors).map(([sector,symbols])=>{
   const holdings=symbols.map(symbol=>({symbol,returns:sectorHoldingReturns(symbol,session,prices[symbol])}));
   return {sector,holdings,...sectorAverage(holdings,period)};
 }).sort((a,b)=>(b.value??-Infinity)-(a.value??-Infinity)||a.sector.localeCompare(b.sector,rankfolioLocale));
 if(!sectorHoldingSelect.value)sectorHoldingSelect.value=sectors[0].sector;
 const selectedSector=sectorHoldingSelect.value;
 const max=Math.max(0.001,...sectors.map(row=>Math.abs(row.value??0)));
 const focusedSector=document.activeElement?.dataset?.sectorBar;
 const graph=$('sectorRankChart');
 graph.innerHTML=sectors.map((row,index)=>{
   const available=Number.isFinite(row.value);
   const width=available?50*Math.abs(row.value)/max:0;
   return '<li><button type="button" data-sector-bar="'+esc(row.sector)+'" aria-pressed="'+(row.sector===selectedSector)+'">'+
     '<span class="sectorRank">'+(available?index+1:'—')+'</span><strong>'+esc(row.sector)+'</strong>'+
     '<span class="sectorChartValue '+performanceTone(row.value)+'">'+formatSectorReturn(row.value)+'</span>'+
     '<span class="sectorChartTrack" aria-hidden="true"><span class="'+performanceTone(row.value)+'" style="width:'+width+'%;'+
       (row.value<0?'right':'left')+':50%"></span></span><small>'+row.count+'/'+row.holdings.length+'</small></button></li>';
 }).join('');
 if(focusedSector)Array.from(graph.querySelectorAll('button')).find(button=>button.dataset.sectorBar===focusedSector)?.focus({preventScroll:true});
 const spotlight=sectors.find(row=>row.sector===selectedSector);
 if(!spotlight)return;
 const metrics=Object.entries(sectorPeriods).map(([key,label])=>{
   const {value,count}=sectorAverage(spotlight.holdings,key);
   return '<div><dt>'+label+'</dt><dd class="'+performanceTone(value)+'">'+formatSectorReturn(value)+'</dd><small>'+
     count+'/'+spotlight.holdings.length+'</small></div>';
 }).join('');
 $('sectorReturnTiles').innerHTML=metrics;
 $('sectorHoldingsTable').innerHTML='<thead><tr><th scope="col">Stock</th>'+
   Object.values(sectorPeriods).map(label=>'<th scope="col">'+label+'</th>').join('')+'</tr></thead><tbody>'+
   [...spotlight.holdings].sort((a,b)=>rfCompare(a.returns?.[period],b.returns?.[period],a.symbol,b.symbol,rfDirection.value)).map(({symbol,returns})=>'<tr><th scope="row"><strong>'+esc(symbol)+'</strong><small>'+
   esc(name(symbol))+'</small></th>'+Object.keys(sectorPeriods).map(key=>'<td class="'+performanceTone(returns?.[key])+'">'+
   formatSectorReturn(returns?.[key])+'</td>').join('')+'</tr>').join('')+'</tbody>';
}

function showSectorPerformance(){
 $('heading').textContent='Top Sectors';
 $('stamp').textContent='Compare all tracked stocks by sector.';
 if(sectorData){renderSectorResults();return}
 if(sectorLoading)return;
 const status=$('sectorLoadStatus');
 status.textContent='Loading sector performance…';
 sectorLoading=fetch('sector-performance.json',{signal:AbortSignal.timeout(20000)}).then(response=>{
   if(!response.ok)throw Error();
   return response.json();
 }).then(result=>{
   const sectors=Object.keys(result.sectors).sort((a,b)=>a.localeCompare(b,rankfolioLocale));
   if(!sectors.length)throw Error();
   sectorData=result;
   for(const sector of sectors)sectorHoldingSelect.add(new Option(sector,sector));
   sectorHoldingSelect.selectedIndex=-1;
   $('sectorResults').hidden=false;
   status.hidden=true;
   if(sectorsOpen){
     for(const symbol of sectorQuoteSymbols()){
       const quote=quotes.get(symbol)?.value;
       if(quote)updateSectorQuote(symbol,quote);
     }
     renderSectorResults();
     scheduleQuotes();
   }
 }).catch(()=>{
   status.innerHTML='Sector data could not load. <button type="button" data-sector-retry>Retry</button>';
 }).finally(()=>{sectorLoading=null});
}
for(const [key,label] of Object.entries(sectorPeriods))sectorRankPeriod.add(new Option(label,key));
const rfDirection=document.createElement('select');
rfDirection.setAttribute('aria-label','Stock return order');
rfDirection.add(new Option('Highest return first','High'));
rfDirection.add(new Option('Lowest return first','Low'));
sectorHoldingSelect.parentElement.after(rfDirection);
sectorPanel.addEventListener('change' ,renderSectorResults);
sectorPanel.addEventListener('click',event=>{
 const button=event.target.closest('button');
 if(button?.hasAttribute('data-sector-retry'))showSectorPerformance();
 if(!button?.dataset.sectorBar)return;
 sectorHoldingSelect.value=button.dataset.sectorBar;
 renderSectorResults();
 sectorHoldingSelect.focus({preventScroll:true});
 sectorHoldingSelect.scrollIntoView({block:'nearest'});
});
