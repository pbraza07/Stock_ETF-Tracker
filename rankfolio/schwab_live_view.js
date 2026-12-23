'use strict';
const element = id => document.getElementById(id);
const money = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:3});
const percent = new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2,signDisplay:'exceptZero'});
const eastern = new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:'America/New_York'});
const when = time => Number.isFinite(time) ? eastern.format(time)+' ET' : '—';
const dollars = value => Number.isFinite(value) ? money.format(value) : '—';
let snapshot, running = false;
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
function fill(id, rows, message, columns) {
  const table = element(id);
  const output = document.createDocumentFragment();
  if (!rows.length) {
    const row = output.appendChild(document.createElement('tr'));
    const cell = row.insertCell();
    cell.colSpan = columns;
    cell.textContent = message;
  }
  for (const row of rows) {
    const tr = output.appendChild(document.createElement('tr'));
    for (const value of row) tr.insertCell().textContent = value;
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
        (Date.now()-quote.at>120000?' · Quote older than 2 min':'')
      : 'A quote timestamp was unavailable.';
  }
  const rows = items.filter(([symbol]) => symbol.includes(query)).map(([symbol,q]) => {
    let coverage = q.realtime ? 'Real-time entitlement' : 'Unverified';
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
  const done=activity?.completed||[];
  const allNet=done.every(r=>Number.isFinite(r.net));
  const total=done.reduce((sum,r)=>sum+Math.round(100*(allNet?r.net:r.gross)),0)/100;
  element('completed-total').textContent=done.length?done.length+' completed · '+dollars(total)+(allNet?' net':' gross'):'';
  fill('completed',done.map(r=>[r.symbol+' · '+(r.strategy||'Unknown'),profit(r),tradeTime(r.entryFill),
    tradeTime(r.targetFill),tradeTime(r.exitFill),r.shares,dollars(r.entryPrice),dollars(r.exitPrice),
    dollars(r.gross),r.buyIds.join(', '),r.sellIds.join(', ')]),
    activity?'No fully matched trades in recent history.':'Order history unavailable.',11);
}

async function load() {
  if (running || document.hidden) return;
  running = true;
  refresh.disabled = true;
  try {
    const response = await fetch('/api/schwab/live-data/snapshot',{cache:'no-store',signal:AbortSignal.timeout(50000)});
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Schwab did not return data.');
    snapshot = data;
    renderQuotes();
    renderTrades(data);
    renderActivity(data.activity);
    element('status').textContent = 'Last Schwab refresh '+when(data.retrievedAt)+'.';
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
