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
  if(activity){recent=activity.completed||[];recentPending=activity.pending||[];}
  statement();
  if(activity&&(!firstMonth||Date.now()-lastCheck>300000))historyReport(true,false);
}

const yearPick=element('sy'),monthPick=element('sm'),groupPick=element('sg');
const fmtUSD=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const dayFmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'});
const exitDay=r=>dayFmt.format(new Date(r.exitFill));
const cache=new Map(),pendingCache=new Map(),limited=new Set();
let recentPending=[],exportRows=[],exportBasis='gross',exportURL=null;
let firstMonth='',lastMonth='',recent=[],orderIndex=6,direction=-1,loading=false,lastCheck=0;
const headers=[...element('completed').closest('table').querySelectorAll('th')];
const collator=new Intl.Collator('en',{numeric:true});
const returnPct=r=>Number.isFinite(r.net)?r.netPct:r.grossPct;
const returnLabel=r=>Number.isFinite(returnPct(r))?percent.format(returnPct(r)/100)+(Number.isFinite(r.net)?' net':' gross'):'—';
const pnlClass=v=>Number.isFinite(v)?v>0?'pnl-gain':v<0?'pnl-loss':'':'';
const capitalValue=(r,basis)=>{const v=r[basis==='net'?'netCost':'grossCost'];return Number.isFinite(v)&&v>0?v:null};
const capitalLabel=(r,basis)=>{const v=capitalValue(r,basis);return v===null?'—':fmtUSD.format(v)+' '+basis};
const sumCapital=(rows,basis)=>{
 if(!rows.length)return 0;
 const amounts=rows.map(r=>capitalValue(r,basis));
 return amounts.some(v=>v===null)?null:amounts.reduce((n,v)=>n+Math.round(v*100),0)/100;
};
const capitalTotalLabel=v=>v===null?'Unavailable':fmtUSD.format(v);
const byTrade=r=>[r.symbol+' '+r.strategy,r.net??r.gross,returnPct(r)??NaN,capitalValue(r,Number.isFinite(r.net)?'net':'gross')??NaN,Date.parse(r.entryFill),Date.parse(r.targetFill),Date.parse(r.exitFill),r.shares,r.entryPrice,r.exitPrice,r.gross,r.buyIds.join(),r.sellIds.join()][orderIndex];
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
// Weighted return on matched purchase cost, in percent (not average trade return).
const periodReturn=(cents,capital)=>Number.isFinite(cents)&&Number.isFinite(capital)&&capital>0?cents/capital:null;
const periodReturnLabel=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'—';
function summarizeCapital(trades,basis){
 const cents=trades.reduce((n,r)=>n+Math.round(r[basis]*100),0),capital=sumCapital(trades,basis);
 return {count:trades.length,cents,capital,pct:periodReturn(cents,capital)};
}
function groupStocks(trades,basis){
 const stocks=new Map();
 for(const r of trades){
   const symbol=r.symbol||'Unknown';
   if(!stocks.has(symbol))stocks.set(symbol,[]);
   stocks.get(symbol).push(r);
 }
 return [...stocks].sort(([a],[b])=>a.localeCompare(b)).map(([symbol,items])=>({symbol,...summarizeCapital(items,basis)}));
}
function groupCapital(rows,basis,period){
 const grouped=new Map();
 for(const r of rows){
   const key=bucketKey(exitDay(r),period);
   if(!grouped.has(key))grouped.set(key,[]);
   grouped.get(key).push(r);
 }
 return [...grouped].sort(([a],[b])=>a.localeCompare(b)).map(([key,trades])=>({
   key,...summarizeCapital(trades,basis),stocks:groupStocks(trades,basis)
 }));
}
const expandedPeriods=new Set();
let expansionScope='';
function renderPeriodTable(groups,basis,period){
 const scope=[period,yearPick.value,monthPick.value,basis].join('|');
 if(scope!==expansionScope){expandedPeriods.clear();expansionScope=scope;}
 const body=element('period-capital-rows'),focus=document.activeElement?.dataset?.periodKey;
 element('period-pct-heading').textContent=basis==='net'?'Net %':'Gross %';
 const output=document.createDocumentFragment();
 if(!groups.length){
   const row=output.appendChild(document.createElement('tr')),cell=row.insertCell();
   cell.colSpan=6;cell.textContent='No matched trades for this selection.';
 }
 for(const [i,g] of groups.entries()){
   const row=output.appendChild(document.createElement('tr'));
   row.className='period-summary';
   const values=[g.key,g.count,capitalTotalLabel(g.capital),fmtUSD.format(g.cents/100),periodReturnLabel(g.pct)];
   values.forEach((v,j)=>{const c=row.insertCell();c.textContent=v;if(j===3)c.className=pnlClass(g.cents);if(j===4)c.className=pnlClass(g.pct);});
   const button=row.insertCell().appendChild(document.createElement('button'));
   button.type='button';button.className='period-stocks-button';button.dataset.periodKey=g.key;
   const details=output.appendChild(document.createElement('tr'));details.className='period-stock-detail';details.id='period-stock-detail-'+i;
   const cell=details.insertCell();cell.colSpan=6;
   const heading=document.createElement('div');heading.className='period-stock-heading';heading.textContent=g.key+' · '+g.stocks.length+' stocks';cell.append(heading);
   const list=document.createElement('div');list.className='period-stock-list';cell.append(list);
   for(const stock of g.stocks){
     const item=document.createElement('div');item.className='period-stock-item';
     const name=document.createElement('strong');name.textContent=stock.symbol;item.append(name);
     for(const [label,value,style] of [['Trades',stock.count,''],['Capital',capitalTotalLabel(stock.capital),''],['P/L',fmtUSD.format(stock.cents/100),pnlClass(stock.cents)],[basis==='net'?'Net %':'Gross %',periodReturnLabel(stock.pct),pnlClass(stock.pct)]]){
       const detail=document.createElement('span'),caption=document.createElement('small'),amount=document.createElement('strong');
       caption.textContent=label;amount.textContent=value;amount.className=style;detail.append(caption,amount);item.append(detail);
     }
     list.append(item);
   }
   const sync=()=>{const open=expandedPeriods.has(g.key);details.hidden=!open;button.textContent=open?'Hide stocks':'View stocks ('+g.stocks.length+')';button.setAttribute('aria-expanded',String(open));button.setAttribute('aria-label',(open?'Hide':'View')+' stocks for '+g.key);};
   button.setAttribute('aria-controls',details.id);button.onclick=()=>{if(expandedPeriods.has(g.key))expandedPeriods.delete(g.key);else expandedPeriods.add(g.key);sync();};sync();
 }
 body.replaceChildren(output);
 if(focus)Array.from(body.querySelectorAll('button')).find(b=>b.dataset.periodKey===focus)?.focus({preventScroll:true});
}
function drawBars(rows,basis){
 const period=groupPick.value,groups=groupCapital(rows,basis,period);
 element('chart-title').textContent=groupPick.selectedOptions[0].text+' realized P/L · '+basis+(period==='week'?' · Monday start':'');
 const chart=element('bars'),left=chart.scrollLeft;
 chart.replaceChildren();
 const max=Math.max(1,...groups.map(g=>Math.abs(g.cents)));
 for(const {key,cents,capital,count} of groups){
   const btn=document.createElement('button'),plot=document.createElement('span'),bar=document.createElement('i'),invested=document.createElement('span');
   plot.className='plot';bar.className=cents<0?'loss':'';
   bar.style.height=(Math.abs(cents)/max*47)+'%';
   plot.append(bar);
   const label=fmtUSD.format(cents/100),capitalText='Capital: '+capitalTotalLabel(capital);
   invested.className='capital-label';invested.textContent=capitalText;
   btn.append(label,plot,key,invested);btn.title=key+' · P/L '+label+' · '+capitalText;
   btn.onclick=()=>{element('bucket').textContent=(period==='week'?'Week starting ':'')+btn.title+' · '+count+' trades'};
   chart.append(btn);
 }
 if(!groups.length)chart.textContent='No completed trades to chart.';
 chart.scrollLeft=left;
 renderPeriodTable(groups,basis,period);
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
 exportRows=done;
 const basis=done.every(r=>Number.isFinite(r.net))?'net':'gross';
 exportBasis=basis;
 const cents=done.map(r=>Math.round(100*r[basis]));
 const total=cents.reduce((a,b)=>a+b,0)/100;
 const issues=periods.filter(k=>!cache.has(k)||limited.has(k));
 element('range').textContent=monthPick.selectedOptions[0].text+' · '+yearPick.selectedOptions[0].text+' · Eastern time';
 element('coverage').textContent=(loading?'Loading brokerage history… ':!firstMonth?'Recent orders only. History unavailable. ':issues.length?'Incomplete history for '+issues.join(', ')+'. ':'')+
    (firstMonth?'Available history from '+firstMonth+' through '+lastMonth+'. ':'')+'Only periods with matched trades are charted.';
 element('export').disabled=loading||!done.length;
 const pending=new Map(),closedIds=new Set(done.flatMap(r=>r.buyIds));
 for(const p of [...recentPending,...periods.flatMap(k=>pendingCache.get(k)||[])]){
   if(!closedIds.has(p.entryOrderId))pending.set(p.entryOrderId,p);
 }
 element('reconcile').textContent=pending.size?Array.from(pending.values()).map(p=>p.symbol+': '+p.reason).join(' | '):'No unmatched linked entries reported for this view.';

 const box=element('metrics');box.replaceChildren();
 for(const [title,val] of [['Completed',done.length],['Winning trades',cents.filter(c=>c>0).length],['Losing trades',cents.filter(c=>c<0).length],['Realized '+basis,fmtUSD.format(total)],['Capital invested · '+basis,capitalTotalLabel(sumCapital(done,basis))]]){
   const item=document.createElement('div'),big=document.createElement('strong');
   big.textContent=val;item.append(title,big);box.append(item);
 }
 element('completed-total').textContent=basis==='gross'?'Some fees are unverified. Summary and chart use gross P/L and gross buy cost for every trade.':'';
 headers.forEach((h,i)=>{
   if(i===orderIndex)h.setAttribute('aria-sort',direction===1?'ascending':'descending');else h.removeAttribute('aria-sort');
   h.firstChild.textContent=h.dataset.label+(i===orderIndex?(direction===1?' ↑':' ↓'):' ↕');
 });
 drawBars(done,basis);
 fill('completed',done.map(r=>[r.symbol+' · '+(r.strategy||'Unknown')+(r.reconciledManual?' · Reconciled':''),profit(r),returnLabel(r),capitalLabel(r,Number.isFinite(r.net)?'net':'gross'),tradeTime(r.entryFill),
    tradeTime(r.targetFill),tradeTime(r.exitFill),r.shares,dollars(r.entryPrice),dollars(r.exitPrice),
    dollars(r.gross),r.buyIds.join(', '),r.sellIds.join(', ')]),'No matched trades for this selection.',13,
    (i,j)=>j===1?pnlClass(done[i].net??done[i].gross):j===2?pnlClass(returnPct(done[i])):j===10?pnlClass(done[i].gross):'');
}
async function requestMonth(key){
 const res=await fetch('/api/schwab/live-data/statement?month='+key,{cache:'no-store',signal:AbortSignal.timeout(90000)});
 if(!res.ok)throw Error('History unavailable');
 const r=await res.json();
 if(!firstMonth||lastMonth!==r.current||firstMonth!==r.first){
   const saved=yearPick.value;
   firstMonth=r.first;lastMonth=r.current;
   yearPick.length=1;
   for(let y=Number(lastMonth.slice(0,4));y>=Number(firstMonth.slice(0,4));y--)yearPick.add(new Option(String(y),String(y)));
   yearPick.value=saved;
 }
 cache.set(r.month,r.completed);pendingCache.set(r.month,r.pending||[]);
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
function makeStatementPDF(rows,basis,range,period,coverage){
 const W=792,H=612,pages=[];
 const clean=v=>String(v??'').normalize('NFKD').replace(/[^\x20-\x7E]/g,' ').replace(/[\\()]/g,c=>'\\'+c);
 const fmt=v=>Number.isFinite(v)?fmtUSD.format(v):'n/a';
 const dt=v=>v?new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(v)):'-';
 let cmd=[],y=0;
 const text=(x,y,v,size=9,bold=false,color='0.12 0.19 0.23')=>cmd.push(color+' rg BT /'+(bold?'F2':'F1')+' '+size+' Tf '+x+' '+y+' Td ('+clean(v)+') Tj ET');
 const rect=(x,y,w,h,c)=>cmd.push(c+' rg '+x+' '+y+' '+w+' '+h+' re f');
 function page(){
   if(cmd.length)pages.push(cmd.join('\n'));
   cmd=[];rect(0,554,W,58,'0.07 0.25 0.27');
   text(28,580,'RANKFOLIO / TRADING ACTIVITY',17,true,'1 1 1');
   text(28,562,range+' | '+new Date().toISOString().slice(0,10),10,false,'1 1 1');
   text(28,534,'Completed trade statement',14,true);y=513;
 }
 function line(v){text(28,y,v,9);y-=15}
 function footer(){text(28,17,'RankFolio activity report - not an official brokerage or tax statement. Times Eastern.',8);text(704,17,'Page '+(pages.length+1),8);}
 const total=rows.reduce((a,r)=>a+Math.round(100*r[basis]),0)/100;
 page();line(rows.length+' completed | '+rows.filter(r=>r[basis]>0).length+' wins | '+rows.filter(r=>r[basis]<0).length+' losses | Realized '+basis+' P/L: '+fmt(total));
 line('Capital invested ('+basis+'): '+capitalTotalLabel(sumCapital(rows,basis))+' | Completed trades grouped by final exit.');
 line('Reused capital counts per completed trade; not peak exposure or account equity.');
 line(coverage.slice(0,120));if(coverage.length>120)line(coverage.slice(120,240));
 line('Net uses verified Schwab transactions; gross excludes fees. Manual reconciliation is labeled.');
 const amounts=new Map();
 for(const r of rows){const k=bucketKey(exitDay(r),period);amounts.set(k,(amounts.get(k)||0)+Math.round(100*r[basis]));}
 const chartEntries=[...amounts].sort(([a],[b])=>a.localeCompare(b));
 const max=Math.max(1,...chartEntries.map(([,v])=>Math.abs(v)));
 for(let off=0;off<chartEntries.length;off+=12){
   if(y<165){footer();page();}
   text(28,y,period.toUpperCase()+' REALIZED '+basis.toUpperCase()+' P/L',10,true);y-=22;
   const baseline=y-44;
   rect(28,baseline,736,1,'0.65 0.72 0.75');
   chartEntries.slice(off,off+12).forEach(([k,v],i)=>{
    const x=34+i*61,height=Math.max(1,Math.abs(v)/max*36);
    rect(x+12,v<0?baseline-height:baseline,27,height,v<0?'0.75 0.19 0.24':'0.05 0.56 0.38');
    text(x,baseline+44,fmt(v/100),7,true);text(x,baseline-49,k,6.5);
   });y=baseline-70;
 }
 const entries=groupCapital(rows,basis,period);
 for(let off=0;off<entries.length;off+=12){
   if(y<210){footer();page();}
   text(28,y,period.toUpperCase()+' REALIZED '+basis.toUpperCase()+' P/L AND CAPITAL INVESTED',10,true);y-=21;
   const chunk=entries.slice(off,off+12);
   for(const g of chunk){
     if(y<60){footer();page();}
     text(32,y,g.key,8,true);text(154,y,g.count+' trades',8);text(250,y,'Capital: '+capitalTotalLabel(g.capital),9);text(500,y,'P/L: '+fmt(g.cents/100),9,true);text(650,y,(basis==='net'?'Net %: ':'Gross %: ')+periodReturnLabel(g.pct),9,true);y-=15;
   }y-=10;
 }
 function headers(){rect(28,y-6,736,20,'0.87 0.93 0.93');['Stock / strategy','Entry ET','Target ET','Exit ET','Qty','Capital invested','P/L ('+basis+')','P/L %'].forEach((v,i)=>text([32,125,235,345,455,500,624,704][i],y,v,8,true));y-=23;}
 if(y<80){footer();page();}headers();
 rows.forEach((r,i)=>{
   if(y<54){footer();page();headers();}
   if(i%2===0)rect(28,y-8,736,29,'0.96 0.97 0.97');
   const pct=basis==='net'?r.netPct:r.grossPct;
   const v=[r.symbol+' / '+(r.strategy||'?')+(r.reconciledManual?' *':''),dt(r.entryFill),dt(r.targetFill),dt(r.exitFill),r.shares,capitalTotalLabel(capitalValue(r,basis)),fmt(r[basis]),Number.isFinite(pct)?pct.toFixed(2)+'%':'n/a'];
   v.forEach((item,j)=>text([32,125,235,345,455,500,624,704][j],y,item,8,j>=6,j>=6?(r[basis]<0?'0.72 0.12 0.16':'0.03 0.45 0.26'):undefined));
   text(32,y-12,'Buy avg: '+fmt(r.entryPrice)+' | Sell avg: '+fmt(r.exitPrice)+'  | Buy: '+r.buyIds.join(', ')+'   Sell: '+r.sellIds.join(', ')+(r.reconciledManual?'  * Reconciled manual exit':''),7);y-=31;
 });
 footer();pages.push(cmd.join('\n'));
 const objects=['<< /Type /Catalog /Pages 2 0 R >>','', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>'],kids=[];
 for(const stream of pages){
   const pid=objects.length+1,cid=pid+1;kids.push(pid+' 0 R');
   objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 '+W+' '+H+'] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents '+cid+' 0 R >>','<< /Length '+stream.length+' >>\nstream\n'+stream+'\nendstream');
 }
 objects[1]='<< /Type /Pages /Kids ['+kids.join(' ')+'] /Count '+kids.length+' >>';
 let pdf='%PDF-1.4\n',offsets=[0];
 objects.forEach((o,i)=>{offsets.push(pdf.length);pdf+=(i+1)+' 0 obj\n'+o+'\nendobj\n';});
 const xref=pdf.length;pdf+='xref\n0 '+offsets.length+'\n0000000000 65535 f \n'+offsets.slice(1).map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size '+offsets.length+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n';
 return new TextEncoder().encode(pdf);
}

element('export').onclick=()=>{
 const name='RankFolio-Statement-'+(yearPick.value||'all-years')+'-'+(monthPick.value||'all-months')+'.pdf';
 try{
  const bytes=makeStatementPDF(exportRows,exportBasis,element('range').textContent,groupPick.value,element('coverage').textContent);
  const blob=new Blob([bytes],{type:'application/pdf'});
  if(exportURL)URL.revokeObjectURL(exportURL);
  exportURL=URL.createObjectURL(blob);
  const link=element('pdf-link');link.href=exportURL;link.download=name;link.hidden=false;
  element('pdf-status').textContent='PDF ready. Tap Download PDF or share it to Files.';
  const file=typeof File==='function'?new File([blob],name,{type:'application/pdf'}):null;
  if(file&&typeof navigator.share==='function'&&navigator.canShare?.({files:[file]})){
   navigator.share({files:[file],title:'RankFolio statement'}).catch(()=>{});
  }else{link.click();}
 }catch(error){element('pdf-status').textContent='PDF creation failed. Please refresh and try again.';}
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
      snapshot=null;recent=[];recentPending=[];cache.clear();pendingCache.clear();renderActivity(null);fill('quotes',[],'Reconnect Schwab.',5);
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



