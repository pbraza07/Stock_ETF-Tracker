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
  const rows = items.filter(([symbol]) => symbol.includes(query)).map(([symbol,q]) => {
    let coverage = q.realtime ? 'Real-time entitlement' : 'Unverified';
    if (q.realtime && q.at && Date.now() - q.at > 120000) coverage += ' · last quote older than 2 min';
    return [symbol,dollars(q.price),Number.isFinite(q.change) ? percent.format(q.change/100) : '—',when(q.at),coverage];
  });
  fill('quotes',rows,'No symbols match.',5);
}

function renderTrades(data) {
  element('ledger').textContent = 'Published Scorecard updated '+when(data.ledgerAt*1000)+'.';
  const rows = data.trades.map(row => {
    const strategy = row.cohort==='v1-live'?'V1':row.cohort==='comparison'?'V2 · 70+':'V2';
    let result = 'Waiting for a Schwab bar after the published mark';
    if (row.unavailable) result = 'Schwab history unavailable';
    else if (row.exitAt) result = 'Target observed · '+dollars(row.exitPrice);
    else if (row.markAt) result = 'Open in available bars · '+dollars(row.markPrice);
    if (row.partial) result += ' · partial history';
    const stamp=row.exitAt||row.markAt;
    return [row.symbol,strategy,dollars(row.entry),dollars(row.target),result,stamp?when(stamp*1000):'—'];
  });
  fill('trades',rows,'The published Scorecard has no open trades with a target to check.',6);
}

function renderActivity(activity) {
  element('accountStatus').textContent = activity
    ? activity.positions.length+' positions · '+activity.orders.length+' recent orders (up to 100 over seven days)'
    : 'Schwab account activity is temporarily unavailable.';
  fill('positions',(activity?.positions||[]).map(row=>[row.symbol,row.long??'—',row.short??'—']),
    activity?'No positions.':'Positions unavailable.',3);
  fill('orders',(activity?.orders||[]).map(row=>[
    when(Date.parse(row.enteredAt)),
    row.legs.map(leg=>[leg.side,leg.quantity,leg.symbol].filter(value=>value!=null).join(' ')).join(' / ')||'—',
    row.status||'—',row.filled??'—'
  ]),activity?'No recent orders.':'Orders unavailable.',4);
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
