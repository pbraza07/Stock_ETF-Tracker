'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const storageKey='rankfolio-watchlist-v1', quotes=new Map(), pending=new Set();
let saved=new Set();
try{saved=new Set(JSON.parse(localStorage.getItem(storageKey)||'[]'))}catch{}
let data,mode=0,watch=false,selected='',limit=18,visible=[];
const money=(v,c='USD')=>Number.isFinite(v)?new Intl.NumberFormat('en-US',{style:'currency',currency:c}).format(v):'—';
const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'—';
const pill=(text,v)=>'<span class="pill '+(v<0?'negative':'')+'">'+esc(text)+'</span>';
const names={AAPL:'Apple',MSFT:'Microsoft',NVDA:'NVIDIA',GOOG:'Alphabet',GOOGL:'Alphabet',DUK:'Duke Energy',LIN:'Linde',SONY:'Sony Group',WELL:'Welltower'};
const domains=Object.fromEntries(('AAPL:apple.com MSFT:microsoft.com NVDA:nvidia.com GOOG:abc.xyz GOOGL:abc.xyz AMZN:amazon.com TSM:tsmc.com META:meta.com TSLA:tesla.com AVGO:broadcom.com LLY:lilly.com BRK-A:berkshirehathaway.com BRK-B:berkshirehathaway.com WMT:walmart.com JPM:jpmorganchase.com V:visa.com MU:micron.com AMD:amd.com JNJ:jnj.com XOM:exxonmobil.com MA:mastercard.com ABBV:abbvie.com ASML:asml.com COST:costco.com KO:coca-colacompany.com CVX:chevron.com PLTR:palantir.com PG:pg.com CSCO:cisco.com HD:homedepot.com MRK:merck.com BAC:bankofamerica.com GE:geaerospace.com ORCL:oracle.com UNH:unitedhealthgroup.com INTC:intel.com PANW:paloaltonetworks.com NVS:novartis.com PM:pmi.com HSBC:hsbc.com AZN:astrazeneca.com TM:toyota.com SHEL:shell.com RTX:rtx.com MS:morganstanley.com SAP:sap.com RY:rbc.com CAT:caterpillar.com TXN:ti.com AMGN:amgen.com AMAT:appliedmaterials.com TMO:thermofisher.com NFLX:netflix.com WFC:wellsfargo.com LIN:linde.com LRCX:lamresearch.com GS:goldmansachs.com IBM:ibm.com MUFG:mufg.jp CRWD:crowdstrike.com ANET:arista.com GILD:gilead.com DIS:thewaltdisneycompany.com BABA:alibabagroup.com AXP:americanexpress.com DELL:dell.com MCD:mcdonalds.com PEP:pepsico.com VZ:verizon.com GEV:gevernova.com QCOM:qualcomm.com C:citigroup.com TD:td.com TTE:totalenergies.com BHP:bhp.com ABT:abbott.com APH:amphenol.com KLAC:kla.com WELL:welltower.com ARM:arm.com SHOP:shopify.com NVO:novonordisk.com BLK:blackrock.com TMUS:t-mobile.com NEE:nexteraenergy.com UNP:up.com DE:deere.com SAN:santander.com WMB:williams.com ADI:analog.com SONY:sony.com CRM:salesforce.com PFE:pfizer.com SCHW:schwab.com ACN:accenture.com COP:conocophillips.com DHR:danaher.com TJX:tjx.com T:att.com BUD:ab-inbev.com ISRG:intuitive.com SMFG:smfg.co.jp HDB:hdfcbank.com CB:chubb.com UL:unilever.com UBS:ubs.com LMT:lockheedmartin.com PGR:progressive.com BBVA:bbva.com UBER:uber.com VRTX:vrtx.com SPGI:spglobal.com LOW:lowes.com BA:boeing.com APP:applovin.com SPOT:spotify.com BTI:bat.com SNY:sanofi.com IBN:icicibank.com MO:altria.com SYK:stryker.com ETN:eaton.com ADP:adp.com PDD:pddholdings.com BMY:bms.com MCK:mckesson.com SCCO:southerncoppercorp.com SBUX:starbucks.com MRVL:marvell.com MDT:medtronic.com PLD:prologis.com MFG:mizuhogroup.com STX:seagate.com PH:parker.com BP:bp.com CME:cmegroup.com BKNG:bookingholdings.com COF:capitalone.com NEM:newmont.com SO:southerncompany.com BMO:bmo.com WDC:westerndigital.com SNDK:sandisk.com PBR:petrobras.com.br MAR:marriott.com NET:cloudflare.com CVS:cvshealth.com ABNB:airbnb.com ENB:enbridge.com HCA:hcahealthcare.com BNS:scotiabank.com GSK:gsk.com DUK:duke-energy.com REGN:regeneron.com FTNT:fortinet.com BNY:bny.com').split(' ').map(x=>x.split(':')));
const name=s=>names[s]||(data.stocks[s].name||s).replace(/ (Common Stock|Ordinary Shares).*$/i,'');
function logo(s){const domain=domains[s];return '<span class="logoBox"><span class="fallback" '+(domain?'hidden':'')+'>'+esc(s)+'</span>'+(domain?'<img class="logo" alt="" loading="lazy" width="38" height="38" src="https://www.google.com/s2/favicons?sz=128&amp;domain='+domain+'">':'')+'</span>'}
document.addEventListener('error',e=>{if(e.target.matches?.('.logo')){e.target.previousElementSibling.hidden=false;e.target.remove()}},true);
function driver(row){
 const clauses=String(row.driver||'').split(';').filter(part=>!/\bnan\b|\bnull\b/i.test(part));
 return clauses.join(';').trim().replace(/[.; ]+$/,'')+'.';
}
function rankingDate(value){
 if(!value)return 'Awaiting model run';
 const date=new Date(value);
 return Number.isNaN(date.getTime())?value:date.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
}
const save=s=>'<button class="save" data-save="'+esc(s)+'" aria-pressed="'+saved.has(s)+'" aria-label="'+(saved.has(s)?'Remove ':'Save ')+esc(s)+' '+(saved.has(s)?'from':'to')+' watchlist"><span class="book"></span></button>';
document.querySelectorAll('header').forEach(el=>el.append($('brand').content.cloneNode(true)));
document.querySelectorAll('footer').forEach(el=>el.append($('navigation').content.cloneNode(true)));
const criteria = [
 'Market Leaders averages a stock’s percentile standing among sector peers over 1, 3 and 6 months. Each period counts equally. Outperforming more peers over several periods raises the score.',
 'Recession Resilience weights defense during stress (30%), smaller drawdowns (20%), recovery (15%), bear-market projections (15%), consistency (10%), current strength (5%) and profitability (5%). High risk and gaps in stress or recovery evidence reduce the score.',
 'Profit Potential weights historical returns (25%), median projected return (20%), recent returns (15%), the 75th-percentile projected return (15%), fundamentals (10%), consistency (5%), relative strength (5%) and downside quality (5%). Excessive risk reduces the score.'
];
function orderStocks(group, stocks, sector, sort) {
 const scoped = group.filter(row => sector === 'All sectors' || row.sector === sector);
 const value = row => sort === 'score' ? row.score : stocks[row.symbol]?.change;
 scoped.sort((a,b) => {
   const x=value(a), y=value(b);
   if(Number.isFinite(x)!==Number.isFinite(y)) return Number.isFinite(x)?-1:1;
   if(Number.isFinite(x)&&x!==y) return sort==='dailyLow'?x-y:y-x;
   return a.symbol.localeCompare(b.symbol,'en');
 });
 return scoped.map((row,index)=>({...row, rank:Number.isFinite(value(row))?index+1:null}));
}
const controls=document.createElement('div');
controls.style.margin='0 0 12px';
controls.innerHTML='<label>Sort by <select id="ordering" style="padding:8px;border:1px solid #cad1d5;border-radius:8px;background:white"><option value="score">Model score</option><option value="dailyHigh">Daily return · highest first</option><option value="dailyLow">Daily return · lowest first</option></select></label><details><summary style="padding:6px 0">How stocks are ranked</summary><p id="rankGuide"></p></details>';
$('cards').before(controls);
$('ordering').addEventListener('change',()=>{limit=18;update()});
let changesOpen=false, historyFilter='All changes';
const histories=new Map(), loadingHistory=new Set(), failedHistory=new Set();
function cagrCard(stock){
 const cells=[1,5,10,20].map((years,i)=>'<span>'+years+'Y<b>'+pct(stock.cagr?.[i])+'</b></span>').join('');
 return '<span class="cagr"><small>Annualized return · through Dec '+data.cagrYear+'</small><span class="cagr-grid">'+cells+'</span></span>';
}
const historyPanel=document.createElement('section');
historyPanel.hidden=true;
historyPanel.innerHTML='<label>Show <select aria-label="Change type"><option>All changes</option><option>Added</option><option>Removed</option><option>Rank changed</option></select></label><p class="small"></p><div aria-live="polite"></div>';
$('cards').before(historyPanel);
historyPanel.querySelector('select').onchange=e=>{historyFilter=e.target.value;limit=18;renderHistory()};
const changeTime=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
function renderHistory(){
 const category=mode, ledger=histories.get(category), output=historyPanel.querySelector('div');
 const info=historyPanel.querySelector('p');
 if(!ledger){
   info.textContent='';$('more').hidden=true;
   if(failedHistory.has(category)){output.innerHTML='<button id="retryHistory">Reload change history</button>';return}
   output.textContent='Loading recorded ranking changes…';
   if(loadingHistory.has(category))return;
   loadingHistory.add(category);
   fetch('changes-'+category+'.json').then(r=>{if(!r.ok)throw Error();return r.json()})
     .then(value=>histories.set(category,value)).catch(()=>failedHistory.add(category))
     .finally(()=>{loadingHistory.delete(category);if(changesOpen&&mode===category)renderHistory()});
   return;
 }
 info.textContent=ledger.first?'All-sector model ranks · Baseline '+changeTime.format(new Date(ledger.first))+' · Latest observation '+changeTime.format(new Date(ledger.last)):'No recorded baseline yet.';
 const type=([,,old,next])=>old==null?'Added':next==null?'Removed':'Rank changed';
 const items=ledger.events.filter(event=>historyFilter==='All changes'||type(event)===historyFilter);
 output.innerHTML=items.slice(0,limit).map(event=>{
   const [stamp,symbol,old,next]=event;
   return '<div class="change-row"><b>'+esc(symbol)+'</b><span>'+type(event)+' · '+(old==null?'#'+next:next==null?'from #'+old:'#'+old+' → #'+next)+'</span><small>'+changeTime.format(new Date(stamp))+'</small></div>'
 }).join('')||'<p class="empty">No matching changes between recorded observations.</p>';
 $('more').textContent='Show more changes';$('more').hidden=items.length<=limit;
}
function update(){
 if(!data)return;
 document.body.classList.toggle('changes-view',changesOpen);
 historyPanel.hidden=!changesOpen;
 controls.style.display=changesOpen?'none':'';
 $('search').closest('.filters').style.display=changesOpen?'none':'';
 $('cards').hidden=changesOpen;
 if(changesOpen){
   $('heading').textContent='Ranking changes';
   $('stamp').textContent='MarketScope · '+['Market Leaders','Recession Resilience','Profit Potential'][mode];
   document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.mode)===mode));
   document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav==='changes'?'page':'false'));
   renderHistory();return;
 }
 $('more').textContent='Show more stocks';
 const query=$('search').value.trim().toLowerCase(),sector=$('sector').value;
 const sort=$('ordering').value;
 const rows=orderStocks(data.groups[mode],data.stocks,sector,sort);
 let pool=rows;
 if(watch){
   const included=new Set(rows.map(row=>row.symbol));
   const extra=[...saved].filter(s=>data.stocks[s]&&!included.has(s)&&(sector==='All sectors'||data.stocks[s].sector===sector)).map(s=>({symbol:s,sector:data.stocks[s].sector,driver:'Outside this model selection.'}));
   pool=rows.filter(row=>saved.has(row.symbol)).concat(extra);
   if(sort!=='score')pool=orderStocks(pool,data.stocks,sector,sort);
 }
 visible=pool.filter(r=>!query||(r.symbol+' '+name(r.symbol)).toLowerCase().includes(query));
 $('rankGuide').textContent=criteria[mode]+' '+(mode?'MarketScope selects up to five stocks per sector for this list. ':'')+'Model score sorts highest first. Daily return sorts the dated MarketScope snapshot’s one-day total return, highest or lowest first. Equal values are ordered by ticker. Missing values appear last.';
 if(!visible.some(r=>r.symbol===selected))selected=visible[0]?.symbol||'';
 $('heading').textContent=watch?'Watchlist':'Top Stocks Today';
 $('stamp').textContent='MarketScope · '+rankingDate(data.dates[mode]);
 document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.mode)===mode));
 document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav===(watch?'watch':'top')?'page':'false'));
 $('cards').innerHTML=visible.slice(0,limit).map(r=>{
 const s=r.symbol,d=data.stocks[s];
 return '<div class="card '+(s===selected?'active':'')+'"><button class="open" data-open="'+esc(s)+'"><span class="row"><span class="rank">'+(r.rank?'#'+r.rank:'—')+'</span>'+logo(s)+'<span><span class="company">'+esc(name(s))+'</span><br><span class="ticker">'+esc(s)+' · '+esc(r.sector)+'</span></span></span><span class="prices"><b class="price">'+money(d.price)+'</b>'+pill(pct(d.change),d.change)+'</span><span class="driver"><b>Ranking driver</b> · '+esc(driver(r))+'</span>'+cagrCard(d)+'</button>'+save(s)+'</div>'
 }).join('')||'<p class="empty">'+(watch&&!saved.size?'Save a stock using its bookmark to see it here.':!rows.length?'No completed MarketScope run is available for this ranking.':'No stocks match these filters.')+'</p>';
 $('more').hidden=visible.length<=limit;
 detail();
}
function plot(points){
 if(points.length<2)return '<p class="empty">Intraday chart unavailable.</p>';
 const values=points.map(p=>p[1]),lo=Math.min(...values),hi=Math.max(...values);
 const xy=points.map(([t,v])=>[(35+260*(t-points[0][0])/(points.at(-1)[0]-points[0][0])).toFixed(1),(114-99*(v-lo)/(hi-lo||1)).toFixed(1)]);
 const line=xy.map(p=>p.join(',')).join(' ');
 const grids=[0,.5,1].map(n=>'<path d="M35 '+(15+99*n)+'h260" stroke="#dce5e6"/><text x="0" y="'+(18+99*n)+'" font-size="8">'+(hi-(hi-lo)*n).toFixed(2)+'</text>').join('');
 return '<svg class="chart" role="img" aria-label="Intraday price chart" viewBox="0 0 300 122">'+grids+'<polygon fill="#d8f4ea" points="35,114 '+line+' 295,114"/><polyline fill="none" stroke="#088674" stroke-width="2.3" points="'+line+'"/></svg>'
}
const fmtTime=t=>new Date(t*1000).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'America/New_York'});
function detail(){
 const s=selected,r=visible.find(x=>x.symbol===s);
 if(!r){$('detail').innerHTML='<p class="empty">Select a ranked stock to view its snapshot.</p>';return}
 const d=data.stocks[s], q=quotes.get(s)?.value, currency=q?.currency||'USD',delta=q?.prev>0?q.price-q.prev:null,move=delta!==null?delta/q.prev*100:null;
 const cc=q?.close!=null&&q.prev>0?(q.close/q.prev-1)*100:null;
 const tile=(label,value,date='')=>'<div class="tile"><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong><small>'+esc(date)+'</small></div>';
 $('detail').innerHTML='<div class="identity">'+logo(s)+'<div><h2>'+esc(name(s))+'</h2><span class="ticker">'+esc(s)+' · '+esc(q?.exchange||d.sector)+'</span></div>'+save(s)+'</div><p class="muted">'+esc(q?q.status+' · '+q.trade+' '+fmtTime(q.time)+' ET · regular-session quote':'MarketScope snapshot · '+(d.date||data.updated))+'</p><div class="headline"><div>'+(q?'Current price':'Snapshot price')+'<div class="price">'+money(q?.price??d.price,currency)+'</div></div><div>'+(q?'Day change':'1D total return')+'<br>'+pill(q?(delta!==null?((delta>0?'+':'')+money(delta,currency)+' ('+pct(move)+')'):'—'):pct(d.change),q?delta:d.change)+'</div></div><div class="tiles">'+tile('Previous close',money(q?.prev,currency),q?.prevDate)+tile(q&&q.trade!==q.today?'Latest close':'Today’s close',q&&!q.close&&q.trade===q.today?'Pending':money(q?.close,currency),q?.close?q.trade:'')+tile('Closing change',pct(cc))+'</div>'+plot(q?.points||[])+(q?.points?.length?'<div class="chartnote">'+q.trade+' · '+fmtTime(q.points[0][0])+' – '+fmtTime(q.points.at(-1)[0])+' ET</div>':'')+'<section class="reason"><h3>'+(r.rank?($('ordering').value==='score'?'Model rank #':'Daily return rank #')+r.rank:'Ranking context')+'</h3><small>'+esc(($('sector').value==='All sectors'?'All sectors':r.sector)+($('ordering').value==='score'?(Number.isFinite(r.score)?' · Score '+r.score.toFixed(2)+'/100':''):' · 1D total return '+pct(d.change)))+'</small><p><b>Ranking driver</b> · '+esc(driver(r))+'</p>'+(r.drawdown!=null?'<p><b>Historical drawdown</b> · '+pct(r.drawdown)+'</p>':'')+'</section><details><summary>More financials &amp; methodology</summary><p>Market cap · '+(d.cap?new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",notation:"compact"}).format(d.cap):'Unavailable')+'</p><p>'+['1M','3M','6M','YTD'].map((k,i)=>k+' '+pct(d.returns?.[i])).join(' · ')+'</p><p>'+esc($('rankGuide').textContent)+'</p><p>Snapshot updated '+esc(data.updated)+'</p></details>';
 if(data.api&&(!matchMedia('(max-width:760px)').matches||document.body.classList.contains('detail-open'))&&!pending.has(s)&&(!quotes.has(s)||Date.now()-quotes.get(s).at>120000)){
 pending.add(s);fetch(data.api+'/quote/'+encodeURIComponent(s),{signal:AbortSignal.timeout(20000)}).then(res=>{if(!res.ok)throw Error();return res.json()}).then(v=>quotes.set(s,{value:v,at:Date.now()})).catch(()=>quotes.set(s,{value:null,at:Date.now()})).finally(()=>{pending.delete(s);if(selected===s)detail()})
 }
}
function closeDetail(){document.body.classList.remove('detail-open');if(location.hash)history.replaceState(null,'',location.pathname+location.search)}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||!data)return;
 if(b.dataset.save){const s=b.dataset.save;saved.has(s)?saved.delete(s):saved.add(s);try{localStorage.setItem(storageKey,JSON.stringify([...saved]))}catch{}update();return}
 if(b.dataset.open){selected=b.dataset.open;if(matchMedia('(max-width:760px)').matches){history.pushState(null,'','#'+encodeURIComponent(selected));document.body.classList.add('detail-open')}$('detailPane').querySelector('.scroll').scrollTop=0;update();$('back').focus({preventScroll:true});return}
 if(b.id==='back'){closeDetail();$('listPane').querySelector('.active .open')?.focus({preventScroll:true});return}
 if('mode' in b.dataset){mode=Number(b.dataset.mode);limit=18;update()}
 if(b.id==='retryHistory'){failedHistory.delete(mode);renderHistory();return}
 if(b.dataset.nav){changesOpen=b.dataset.nav==='changes';watch=b.dataset.nav==='watch';closeDetail();limit=18;$('search').value='';$('sector').selectedIndex=0;update()}
 if(b.id==='more'){limit+=24;update()}
});
window.addEventListener('popstate',()=>{document.body.classList.toggle('detail-open',!!location.hash);detail()});
for(const [id,event] of [['search','input'],['sector','change']])$(id).addEventListener(event,()=>{limit=18;update()});
fetch('market.json').then(r=>{if(!r.ok)throw Error();return r.json()}).then(payload=>{data=payload;for(const s of [...new Set(Object.values(data.stocks).map(d=>d.sector))].sort())$('sector').add(new Option(s,s));update()}).catch(()=>{$('stamp').textContent='Rankings could not load. Reload to try again.'});
