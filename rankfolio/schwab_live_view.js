'use strict';
const element = id => document.getElementById(id);
const money = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:3});
const percent = new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2,signDisplay:'exceptZero'});
const eastern = new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:'America/New_York'});
const when = time => Number.isFinite(time) ? eastern.format(time)+' ET' : '—';
const dollars = value => Number.isFinite(value) ? money.format(value) : '—';
let snapshot, running = false;
function retainQuotes(previous,incoming,now=Date.now()){
  const result={};
  for(const symbol of new Set([...Object.keys(previous||{}),...Object.keys(incoming||{})])){
    const old=previous?.[symbol], next=incoming?.[symbol];
    const valid=q=>Number.isFinite(q?.price)&&q.price>0&&Number.isFinite(q.at)&&q.at>0&&q.at<=now+5000;
    if(valid(next)&&(!valid(old)||next.at>=old.at&&(Number.isFinite(next.change)||!Number.isFinite(old.change))))
      result[symbol]={...next,retained:false};
    else if(valid(old))result[symbol]={...old,retained:true};
    else if(next)result[symbol]=next;
  }
  return result;
}
const refresh = element('refresh');
const search = element('symbolSearch');
const selected = new URLSearchParams(location.hash.slice(1)).get('stock') || '';
if (/^[A-Z][A-Z0-9.\-]{0,14}$/.test(selected)) {
  search.value = selected;
  element('selectedQuote').hidden = false;
  element('selectedTitle').textContent = selected+' · Schwab quote';
  element('selectedStamp').textContent = 'Waiting for Schwab…';
}

const tradeClock=new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'medium',timeZone:'America/New_York'});
const tradeTime=t=>Number.isFinite(Date.parse(t))?tradeClock.format(Date.parse(t))+' ET':'—';
const profit=r=>Number.isFinite(r.net)?dollars(r.net)+' net':Number.isFinite(r.gross)?dollars(r.gross)+' gross':'—';
function fill(id, rows, message, columns, cellClass) {
  const table = element(id);
  const output = document.createDocumentFragment();
  if (!rows.length) {
    const row = output.appendChild(document.createElement('tr'));
    const cell = row.insertCell();
    cell.colSpan = columns;
    cell.textContent = message;
  }
  for (const [i,row] of rows.entries()) {
    const tr = output.appendChild(document.createElement('tr'));
    for (const [j,value] of row.entries()) {
      const cell=tr.insertCell();
      cell.textContent=value;
      if(cellClass)cell.className=cellClass(i,j);
    }
  }
  table.replaceChildren(output);
}

function renderQuotes() {
  if (!snapshot) return;
  const query = search.value.trim().toUpperCase();
  const items = Object.entries(snapshot.quotes);
  const entitled = items.filter(([,q]) => q.realtime).length;
  element('coverage').textContent = entitled+' of '+items.length+' symbols have real-time entitlement.';
  if (!element('selectedQuote').hidden) {
    const quote = snapshot.quotes[selected];
    element('selectedPrice').textContent = dollars(quote?.price);
    element('selectedStamp').textContent = quote?.at
      ? when(quote.at)+(quote.realtime?' · Real-time entitlement':' · Entitlement unverified')+
        (Date.now()-quote.at>120000?' · Quote older than 2 min':'')+(quote.retained?' · Last known Schwab quote':'')
      : 'A quote timestamp was unavailable.';
  }
  const rows = items.filter(([symbol]) => symbol.includes(query)).map(([symbol,q]) => {
    let coverage = q.realtime ? 'Real-time entitlement' : 'Unverified';
    if(q.retained)coverage+=' · Last known Schwab quote';
    if (q.realtime && q.at && Date.now() - q.at > 120000) coverage += ' · last quote older than 2 min';
    return [symbol,dollars(q.price),Number.isFinite(q.change) ? percent.format(q.change/100) : '—',when(q.at),coverage];
  });
  fill('quotes',rows,'No symbols match.',5);
}

function renderTrades(data) {
  element('ledger').textContent = 'Published Scorecard updated '+when(data.ledgerAt*1000)+'.';
  const summary = [['V1','v1-live'],['V2','live'],['V3 · Simulated','v3-paper']].map(([label,cohort])=>{
    const sample=data.trades.filter(r=>r.cohort===cohort);
    const closed=sample.filter(r=>r.exitAt&&Number.isFinite(r.netReturn)&&!r.partial);
    const entered=sample.filter(r=>Number.isFinite(r.entry)).length;
    const avg=closed.length?closed.reduce((n,r)=>n+r.netReturn,0)/closed.length:null;
    return [label,entered,closed.length,sample.length-closed.length,avg===null?'—':percent.format(avg/100)];
  });
  fill('strategyComparison',summary,'No modeled samples.',5);
  const rows = data.trades.map(row => {
    const strategy = row.cohort==='v3-paper'?'V3 · Simulated':row.cohort==='v1-live'?'V1':row.cohort==='comparison'?'V2 · 70+':'V2';
    let result = 'Awaiting Schwab entry bar';
    if (row.unavailable) result = 'Schwab history unavailable';
    else if (row.exitAt) result = 'Target observed · '+dollars(row.exitPrice);
    else if (row.markAt) result = 'Open in available bars · '+dollars(row.markPrice);
    if (!row.unavailable && row.reason==='daily-history') result='Waiting for Schwab daily history';
    if (row.reason==='legacy-target') result='Published target does not qualify at this entry price';
    if (row.reason==='bar-gap') result='Replay paused at a missing five-minute bar';
    if (row.partial) result += ' · partial history';
    const stamp=row.exitAt||row.markAt;
    return [row.symbol,strategy,dollars(row.entry),dollars(row.target),result,
      Number.isFinite(row.netReturn)?percent.format(row.netReturn/100):'—',stamp?when(stamp*1000):'—'];
  });
  fill('trades',rows,'No eligible published trades to replay.',7);
}

function renderActivity(activity) {
  element('accountStatus').textContent = activity
    ? activity.positions.length+' positions · '+activity.orders.length+' recent orders (up to 100 over seven days)'
    : 'Schwab account activity is temporarily unavailable.';
  const balances=element('balances');
  balances.replaceChildren();
  const fields=[['Liquidation value','liquidationValue'],['Account equity','equity'],
    ['Cash balance','cashBalance'],['Cash available to trade','cashAvailableForTrading'],
    ['Settled cash','settledCash'],['Buying power','buyingPower'],['Available funds','availableFunds'],
    ['Maintenance requirement','maintenanceRequirement'],['Margin balance','marginBalance']];
  for(const [label,key] of fields){
    const value=activity?.balances?.[key];
    if(!Number.isFinite(value))continue;
    const card=document.createElement('div'),caption=document.createElement('small'),amount=document.createElement('strong');
    caption.textContent=label;amount.textContent=dollars(value);card.append(caption,amount);balances.append(card);
  }
  const risk=element('portfolioRisk');risk.replaceChildren();
  const positions=activity?.positions, equity=activity?.balances?.liquidationValue;
  const complete=Array.isArray(positions)&&positions.every(p=>Number.isFinite(p.marketValue));
  const percentage=n=>Number.isFinite(n)?n.toFixed(1)+'%':'—';
  const rows=[];
  if(complete){
    const gross=positions.reduce((a,p)=>a+Math.abs(p.marketValue),0),net=positions.reduce((a,p)=>a+p.marketValue,0);
    const sorted=[...positions].sort((a,b)=>Math.abs(b.marketValue)-Math.abs(a.marketValue));
    rows.push(['Gross market value',dollars(gross)],['Net reported market value',dollars(net)],['Gross / liquidation value',percentage(equity>0?100*gross/equity:null)]);
    if(gross>0)rows.push(['Largest position · '+sorted[0].symbol,percentage(100*Math.abs(sorted[0].marketValue)/gross)],['Top 5 concentration',percentage(100*sorted.slice(0,5).reduce((a,p)=>a+Math.abs(p.marketValue),0)/gross)]);
  }else rows.push(['Exposure','Unavailable · incomplete position data']);
  const cash=activity?.balances?.cashBalance, maintenance=activity?.balances?.maintenanceRequirement;
  if(equity>0&&Number.isFinite(cash))rows.push(['Cash / liquidation value',percentage(100*cash/equity)]);
  if(equity>0&&Number.isFinite(maintenance))rows.push(['Maintenance / liquidation value',percentage(100*maintenance/equity)]);
  for(const [label,value] of rows){const card=document.createElement('div'),caption=document.createElement('small'),amount=document.createElement('strong');caption.textContent=label;amount.textContent=value;card.append(caption,amount);risk.append(card);}
  fill('positions',(activity?.positions||[]).map(row=>[row.symbol,row.long??'—',row.short??'—',
    dollars(row.averagePrice),dollars(row.marketValue),dollars(row.openProfit),dollars(row.dayProfit),
    dollars(row.maintenance)]), activity?'No positions.':'Positions unavailable.',8);
  fill('orders',(activity?.orders||[]).map(row=>[
    row.description||row.legs.map(leg=>[leg.side,leg.quantity,leg.symbol].filter(value=>value!=null).join(' ')).join(' / ')||'—',
    tradeTime(row.entryFill),tradeTime(row.targetFill),profit(row),
    tradeTime(row.enteredAt),row.status||'—',row.filled??'—',row.orderId||'—',row.type||'—',dollars(row.limit),
    row.remaining??'—',row.duration||'—',(row.fills||[]).map(fill=>
      [fill.quantity??'—',dollars(fill.price),tradeTime(fill.at)].join(' · ')).join(' / ')||'—',
    tradeTime(row.closedAt)
  ]),activity?'No recent orders.':'Orders unavailable.',14);
  if(activity)recent=activity.completed||[];
  statement();
  if(activity&&(!firstMonth||Date.now()-lastCheck>300000))historyReport(true,false);
}

const yearPick=element('sy'),monthPick=element('sm'),groupPick=element('sg');
const fmtUSD=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const dayFmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'});
const exitDay=r=>dayFmt.format(new Date(r.exitFill));
const cache=new Map(),limited=new Set();
let firstMonth='',lastMonth='',recent=[],orderIndex=5,direction=-1,loading=false,lastCheck=0;
const headers=[...element('completed').closest('table').querySelectorAll('th')];
const collator=new Intl.Collator('en',{numeric:true});
const returnPct=r=>Number.isFinite(r.net)?r.netPct:r.grossPct;
const returnLabel=r=>Number.isFinite(returnPct(r))?percent.format(returnPct(r)/100)+(Number.isFinite(r.net)?' net':' gross'):'—';
const pnlClass=v=>Number.isFinite(v)?v>0?'pnl-gain':v<0?'pnl-loss':'':'';
const byTrade=r=>[r.symbol+' '+r.strategy,r.net??r.gross,returnPct(r)??NaN,Date.parse(r.entryFill),Date.parse(r.targetFill),Date.parse(r.exitFill),r.shares,r.entryPrice,r.exitPrice,r.gross,r.buyIds.join(),r.sellIds.join()][orderIndex];
function sortTrades(a,b){
 const x=byTrade(a),y=byTrade(b);
 if(Number.isNaN(x)||Number.isNaN(y))return Number(Number.isNaN(x))-Number(Number.isNaN(y));
 return direction*(typeof x==='number'?x-y:collator.compare(x,y));
}
function bucketKey(day,period){
 if(period==='year')return day.slice(0,4);
 if(period==='month')return day.slice(0,7);
 if(period==='week'){
   const d=new Date(day+'T00:00:00Z');
   d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);
   return d.toISOString().slice(0,10);
 }
 return day;
}
function periodList(){
 const out=[];
 if(!firstMonth)return out;
 let d=new Date(firstMonth+'-01T00:00:00Z');
 while(d.toISOString().slice(0,7)<=lastMonth){
   const key=d.toISOString().slice(0,7);
   if((!yearPick.value||key.startsWith(yearPick.value))&&(!monthPick.value||key.endsWith(monthPick.value)))out.push(key);
   d.setUTCMonth(d.getUTCMonth()+1);
 }
 return out;
}
function drawBars(rows,basis){
 const amounts=new Map(),period=groupPick.value;
 for(const r of rows){
   const key=bucketKey(exitDay(r),period);
   amounts.set(key,(amounts.get(key)||0)+Math.round(100*r[basis]));
 }
 element('chart-title').textContent=groupPick.selectedOptions[0].text+' realized P/L · '+basis+(period==='week'?' · Monday start':'');
 const chart=element('bars'),left=chart.scrollLeft;
 chart.replaceChildren();
 const max=Math.max(1,...Array.from(amounts.values(),Math.abs));
 for(const [key,cents] of [...amounts].sort(([a],[b])=>a.localeCompare(b))){
   const btn=document.createElement('button'),plot=document.createElement('span'),bar=document.createElement('i');
   plot.className='plot';bar.className=cents<0?'loss':'';
   bar.style.height=(Math.abs(cents)/max*47)+'%';
   plot.append(bar);
   const label=fmtUSD.format(cents/100);
   btn.append(label,plot,key);btn.title=key+' · '+label;
   btn.onclick=()=>{element('bucket').textContent=(period==='week'?'Week starting ':'')+btn.title+' · '+rows.filter(r=>bucketKey(exitDay(r),period)===key).length+' trades'};
   chart.append(btn);
 }
 if(!amounts.size)chart.textContent='No completed trades to chart.';
 chart.scrollLeft=left;
}
function statement(){
 const periods=periodList(),wanted=new Set(periods);
 const rows=new Map();
 for(const r of [...recent,...periods.flatMap(k=>cache.get(k)||[])]){
   const day=exitDay(r);
   if((firstMonth&&!wanted.has(day.slice(0,7)))||(!firstMonth&&monthPick.value&&monthPick.value!==day.slice(5,7)))continue;
   rows.set(r.buyIds.join(','),r);
 }
 const done=[...rows.values()].sort(sortTrades);
 const basis=done.every(r=>Number.isFinite(r.net))?'net':'gross';
 const cents=done.map(r=>Math.round(100*r[basis]));
 const total=cents.reduce((a,b)=>a+b,0)/100;
 const issues=periods.filter(k=>!cache.has(k)||limited.has(k));
 element('range').textContent=monthPick.selectedOptions[0].text+' · '+yearPick.selectedOptions[0].text+' · Eastern time';
 element('coverage').textContent=(loading?'Loading brokerage history… ':!firstMonth?'Recent orders only. History unavailable. ':issues.length?'Incomplete history for '+issues.join(', ')+'. ':'')+
    (firstMonth?'Available history from '+firstMonth+' through '+lastMonth+'. ':'')+'Only periods with matched trades are charted.';
 element('export').disabled=loading||!done.length;
 const box=element('metrics');box.replaceChildren();
 for(const [title,val] of [['Completed',done.length],['Winning trades',cents.filter(c=>c>0).length],['Losing trades',cents.filter(c=>c<0).length],['Realized '+basis,fmtUSD.format(total)]]){
   const item=document.createElement('div'),big=document.createElement('strong');
   big.textContent=val;item.append(title,big);box.append(item);
 }
 element('completed-total').textContent=basis==='gross'?'Some fees are unverified. Summary and chart use gross P/L for every trade.':'';
 headers.forEach((h,i)=>{
   if(i===orderIndex)h.setAttribute('aria-sort',direction===1?'ascending':'descending');else h.removeAttribute('aria-sort');
   h.firstChild.textContent=h.dataset.label+(i===orderIndex?(direction===1?' ↑':' ↓'):' ↕');
 });
 drawBars(done,basis);
 fill('completed',done.map(r=>[r.symbol+' · '+(r.strategy||'Unknown'),profit(r),returnLabel(r),tradeTime(r.entryFill),
    tradeTime(r.targetFill),tradeTime(r.exitFill),r.shares,dollars(r.entryPrice),dollars(r.exitPrice),
    dollars(r.gross),r.buyIds.join(', '),r.sellIds.join(', ')]),'No matched trades for this selection.',12,
    (i,j)=>j===1?pnlClass(done[i].net??done[i].gross):j===2?pnlClass(returnPct(done[i])):j===9?pnlClass(done[i].gross):'');
}
async function requestMonth(key){
 const res=await fetch('/api/schwab/live-data/statement?month='+key,{cache:'no-store',signal:AbortSignal.timeout(30000)});
 if(!res.ok)throw Error('History unavailable');
 const r=await res.json();
 if(!firstMonth||lastMonth!==r.current||firstMonth!==r.first){
   const saved=yearPick.value;
   firstMonth=r.first;lastMonth=r.current;
   yearPick.length=1;
   for(let y=Number(lastMonth.slice(0,4));y>=Number(firstMonth.slice(0,4));y--)yearPick.add(new Option(String(y),String(y)));
   yearPick.value=saved;
 }
 cache.set(r.month,r.completed);
 if(r.limited)limited.add(r.month);else limited.delete(r.month);
}
async function historyReport(force=false,all=true){
 if(loading)return;
 loading=true;statement();
 try{
   if(!firstMonth||force)await requestMonth('');
   for(const key of periodList().reverse()){
     if(!periodList().includes(key))continue;
     if(!cache.has(key)||all&&force&&key!==lastMonth)try{await requestMonth(key)}catch{limited.add(key)}
   }
   lastCheck=Date.now();
 }catch{if(lastMonth)limited.add(lastMonth)}
 finally{loading=false;statement()}
}
headers.forEach((h,i)=>{
 h.dataset.label=h.textContent;
 const b=document.createElement('button');
 b.onclick=()=>{direction=i===orderIndex?-direction:1;orderIndex=i;statement()};
 h.replaceChildren(b);
});
for(let i=0;i<12;i++)monthPick.add(new Option(new Date(2020,i,1).toLocaleString('en-US',{month:'long'}),String(i+1).padStart(2,'0')));
for(const pick of [yearPick,monthPick,groupPick])pick.onchange=()=>{
 element('bucket').textContent='';statement();if(!loading)historyReport();
};
element('export').onclick=()=>{
 element('printed').textContent='Prepared '+tradeTime(new Date().toISOString());
 const original=document.title;
 document.title='RankFolio Statement '+(yearPick.value||'All years')+' '+monthPick.selectedOptions[0].text;
 window.print();document.title=original;
};
refresh.addEventListener('click',()=>historyReport(true));

async function load() {
  if (running || document.hidden) return;
  running = true;
  refresh.disabled = true;
  try {
    const response = await fetch('/api/schwab/live-data/snapshot',{cache:'no-store',signal:AbortSignal.timeout(50000)});
    const data = await response.json();
    if(response.status===401){
      snapshot=null;recent=[];cache.clear();renderActivity(null);fill('quotes',[],'Reconnect Schwab.',5);
      element('selectedPrice').textContent='—';element('selectedStamp').textContent='Reconnect Schwab.';
    }
    if (!response.ok) throw Error(data.error || 'Schwab did not return data.');
    const previous=snapshot;
    data.quotes=retainQuotes(previous?.quotes,data.quotes);
    if(!data.activity&&previous?.activity){
      data.activity=previous.activity;data.activityAt=previous.activityAt||previous.retrievedAt;data.activityRetained=true;
    }else data.activityAt=data.retrievedAt;
    snapshot = data;
    renderQuotes();
    renderTrades(data);
    renderActivity(data.activity);
    if(data.activityRetained)element('accountStatus').textContent+=' · Last available activity from '+when(data.activityAt)+'; refresh unavailable.';
    const retained=Object.values(data.quotes).filter(q=>q.retained).length;
    element('status').textContent = 'Last Schwab refresh '+when(data.retrievedAt)+'.'+(retained?' '+retained+' quote(s) retained from earlier refreshes.':'');
  } catch (error) {
    element('status').textContent = (error.message||'Schwab refresh failed.')+
      (snapshot?' Showing the last successful refresh at '+when(snapshot.retrievedAt)+'.':'');
  } finally {
    running = false;
    refresh.disabled = false;
  }
}
refresh.addEventListener('click',load);
search.addEventListener('input',renderQuotes);
document.addEventListener('visibilitychange',load);
setInterval(load,30000);
load();

if(location.hash==='#recent-orders')element('recent-orders').open=true;


