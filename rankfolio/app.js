'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const storageKey='rankfolio-watchlist-v1', quotes=new Map(), pending=new Set();
let saved=new Set();
try{saved=new Set(JSON.parse(localStorage.getItem(storageKey)||'[]'))}catch{}
let data,mode=0,etfsOpen=false,watch=false,selected='',limit=18,visible=[];
const minorCurrencies={GBp:'GBP',GBX:'GBP',ZAc:'ZAR',ILA:'ILS',ILa:'ILS'};
function money(value,currency='USD',precision=2,compact=false){
 if(!Number.isFinite(value))return '—';
 if(minorCurrencies[currency]){value/=100;currency=minorCurrencies[currency]}
 return new Intl.NumberFormat(rankfolioLocale,{
   ...(/^[A-Z]{3}$/.test(currency)?{style:'currency',currency}:{}),
   notation:compact?'compact':'standard',maximumFractionDigits:precision
 }).format(value);
}
const dividendAmount=value=>money(value,'USD',6);
const yieldPercent=v=>Number.isFinite(v)?v.toFixed(2)+'%':'—';
const dividendFrequency=rate=>({0:'None',1:'Annual',2:'Semiannual',4:'Quarterly',12:'Monthly'})[rate]||'—';
const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'—';
const pill=(text,v)=>'<span class="pill '+(v<0?'negative':'')+'">'+esc(text)+'</span>';
const names={AAPL:'Apple',MSFT:'Microsoft',NVDA:'NVIDIA',GOOG:'Alphabet',GOOGL:'Alphabet',DUK:'Duke Energy',LIN:'Linde',SONY:'Sony Group',WELL:'Welltower'};
const domains=Object.fromEntries(('AAPL:apple.com MSFT:microsoft.com NVDA:nvidia.com GOOG:abc.xyz GOOGL:abc.xyz AMZN:amazon.com TSM:tsmc.com META:meta.com TSLA:tesla.com AVGO:broadcom.com LLY:lilly.com BRK-A:berkshirehathaway.com BRK-B:berkshirehathaway.com WMT:walmart.com JPM:jpmorganchase.com V:visa.com MU:micron.com AMD:amd.com JNJ:jnj.com XOM:exxonmobil.com MA:mastercard.com ABBV:abbvie.com ASML:asml.com COST:costco.com KO:coca-colacompany.com CVX:chevron.com PLTR:palantir.com PG:pg.com CSCO:cisco.com HD:homedepot.com MRK:merck.com BAC:bankofamerica.com GE:geaerospace.com ORCL:oracle.com UNH:unitedhealthgroup.com INTC:intel.com PANW:paloaltonetworks.com NVS:novartis.com PM:pmi.com HSBC:hsbc.com AZN:astrazeneca.com TM:toyota.com SHEL:shell.com RTX:rtx.com MS:morganstanley.com SAP:sap.com RY:rbc.com CAT:caterpillar.com TXN:ti.com AMGN:amgen.com AMAT:appliedmaterials.com TMO:thermofisher.com NFLX:netflix.com WFC:wellsfargo.com LIN:linde.com LRCX:lamresearch.com GS:goldmansachs.com IBM:ibm.com MUFG:mufg.jp CRWD:crowdstrike.com ANET:arista.com GILD:gilead.com DIS:thewaltdisneycompany.com BABA:alibabagroup.com AXP:americanexpress.com DELL:dell.com MCD:mcdonalds.com PEP:pepsico.com VZ:verizon.com GEV:gevernova.com QCOM:qualcomm.com C:citigroup.com TD:td.com TTE:totalenergies.com BHP:bhp.com ABT:abbott.com APH:amphenol.com KLAC:kla.com WELL:welltower.com ARM:arm.com SHOP:shopify.com NVO:novonordisk.com BLK:blackrock.com TMUS:t-mobile.com NEE:nexteraenergy.com UNP:up.com DE:deere.com SAN:santander.com WMB:williams.com ADI:analog.com SONY:sony.com CRM:salesforce.com PFE:pfizer.com SCHW:schwab.com ACN:accenture.com COP:conocophillips.com DHR:danaher.com TJX:tjx.com T:att.com BUD:ab-inbev.com ISRG:intuitive.com SMFG:smfg.co.jp HDB:hdfcbank.com CB:chubb.com UL:unilever.com UBS:ubs.com LMT:lockheedmartin.com PGR:progressive.com BBVA:bbva.com UBER:uber.com VRTX:vrtx.com SPGI:spglobal.com LOW:lowes.com BA:boeing.com APP:applovin.com SPOT:spotify.com BTI:bat.com SNY:sanofi.com IBN:icicibank.com MO:altria.com SYK:stryker.com ETN:eaton.com ADP:adp.com PDD:pddholdings.com BMY:bms.com MCK:mckesson.com SCCO:southerncoppercorp.com SBUX:starbucks.com MRVL:marvell.com MDT:medtronic.com PLD:prologis.com MFG:mizuhogroup.com STX:seagate.com PH:parker.com BP:bp.com CME:cmegroup.com BKNG:bookingholdings.com COF:capitalone.com NEM:newmont.com SO:southerncompany.com BMO:bmo.com WDC:westerndigital.com SNDK:sandisk.com PBR:petrobras.com.br MAR:marriott.com NET:cloudflare.com CVS:cvshealth.com ABNB:airbnb.com ENB:enbridge.com HCA:hcahealthcare.com BNS:scotiabank.com GSK:gsk.com DUK:duke-energy.com REGN:regeneron.com FTNT:fortinet.com BNY:bny.com').split(' ').map(x=>x.split(':')));
const instrument=s=>data.stocks[s]||data.funds?.[s];
const name=s=>names[s]||(instrument(s).name||s).replace(/ (Common Stock|Ordinary Shares).*$/i,'');
function logo(s){const domain=domains[s];return '<span class="logoBox"><span class="fallback" '+(domain?'hidden':'')+'>'+esc(s)+'</span>'+(domain?'<img class="logo" alt="" loading="lazy" width="38" height="38" src="https://www.google.com/s2/favicons?sz=128&amp;domain='+domain+'">':'')+'</span>'}
document.addEventListener('error',e=>{if(e.target.matches?.('.logo')){e.target.previousElementSibling.hidden=false;e.target.remove()}},true);
function driver(row){
 const clauses=String(row.driver||'').split(';').filter(part=>!/\bnan\b|\bnull\b/i.test(part));
 return clauses.join(';').trim().replace(/[.; ]+$/,'')+'.';
}
function rankingDate(value){
 if(!value)return 'Awaiting model run';
 const date=new Date(value);
 return Number.isNaN(date.getTime())?value:date.toLocaleDateString(rankfolioLocale,{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
}
const save=s=>'<button class="save" data-save="'+esc(s)+'" aria-pressed="'+saved.has(s)+'" aria-label="'+(saved.has(s)?'Remove ':'Save ')+esc(s)+' '+(saved.has(s)?'from':'to')+(data?.funds?.[s]?' ETF watchlist':' watchlist')+'"><span class="book"></span></button>';
document.querySelectorAll('header').forEach(el=>el.append($('brand').content.cloneNode(true),$('language').content.cloneNode(true)));
document.querySelectorAll('footer').forEach(el=>el.append($('navigation').content.cloneNode(true)));
// Keep every former destination, grouped by task. Each pane owns its menu.
function closeNavMenus(restore=false){
 for(const shell of document.querySelectorAll('.rf-nav-shell')){
   const active=shell.querySelector('[aria-expanded="true"]');
   shell.querySelector('.rf-nav-panel').hidden=true;
   shell.querySelectorAll('[data-nav-group]').forEach(b=>b.setAttribute('aria-expanded','false'));
   if(restore&&active)active.focus({preventScroll:true});
 }
}
function syncNavGroups(){
 const group=settingsOpen?(settingsView==='entryPerformance'||settingsView==='entryTracker'||settingsView==='gradeHistory'?'signals':'account'):watch?'watchlists':'markets';
 for(const b of document.querySelectorAll('[data-nav-group]')){
   b.classList.toggle('rf-current',b.dataset.navGroup===group);
 }
 for(const b of document.querySelectorAll('[data-nav-link]')){
   const selected=b.dataset.navLink==='etfs'?etfsOpen&&!watch:settingsOpen&&settingsResultsHash()===b.dataset.navLink;
   b.setAttribute('aria-current',selected?'page':'false');
 }
}
document.addEventListener('click',e=>{
 const group=e.target.closest('[data-nav-group]');
 if(group){
   const shell=group.closest('.rf-nav-shell'), panel=shell.querySelector('.rf-nav-panel');
   const wasOpen=group.getAttribute('aria-expanded')==='true';
   closeNavMenus();
   if(!wasOpen){
     panel.hidden=false;
     group.setAttribute('aria-expanded','true');
     panel.querySelectorAll('[data-nav-section]').forEach(section=>section.hidden=section.dataset.navSection!==group.dataset.navGroup);
     syncNavGroups();
     panel.querySelector('section:not([hidden]) button, section:not([hidden]) a')?.focus({preventScroll:true});
   }
 }else if(!e.target.closest('.rf-nav-panel')||e.target.closest('[data-nav], [data-nav-link], .rf-nav-panel a')){
   closeNavMenus();
 }
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&document.querySelector('.rf-nav-panel:not([hidden])')){e.preventDefault();closeNavMenus(true)}
});

const modelNames=['Market Leaders','Recession Resilience','Profit Potential'];
const criteria = [
 'Market Leaders averages a stock’s percentile standing among sector peers over 1, 3 and 6 months. Each period counts equally. Outperforming more peers over several periods raises the score.',
 'Recession Resilience weights defense during stress (30%), smaller drawdowns (20%), recovery (15%), bear-market projections (15%), consistency (10%), current strength (5%) and profitability (5%). High risk and gaps in stress or recovery evidence reduce the score.',
 'Profit Potential weights historical returns (25%), median projected return (20%), recent returns (15%), the 75th-percentile projected return (15%), fundamentals (10%), consistency (5%), relative strength (5%) and downside quality (5%). Excessive risk reduces the score.'
];
function targetMetrics(stock,price=stock.price){
 const targets=stock.targets||{};
 const {low,average,high}=targets;
 const upside=Number.isFinite(price)&&price>0&&average>0?(average/price-1)*100:null;
 const difference=Number.isFinite(price)&&price>0&&low>0?price-low:null;
 return {price,low:low>0?low:null,average,high,upside,difference};
}
function formatScore(value){return Number.isFinite(value)?value+'/100':'—'}
const cagrPeriods=[1,5,10,20];
const rfPeriods={'1D':'Day','5D':'Week','1M':'1M',YTD:'YTD','1Y':'1Y','2Y':'2Y','5Y':'5Y','10Y':'10Y'};
function rfCompare(a,b,x,y,order){
 if(Number.isFinite(a)!==Number.isFinite(b))return Number.isFinite(a)?-1:1;
 return (Number.isFinite(a)&&a!==b?(order==='Low'?a-b:b-a):x.localeCompare(y));
}
function rfHeat(rows){
 const period=$('heatPeriod').value,order=$('heatOrder').value;
 const groups=new Map();
 for(const {symbol} of rows){
   const stock=data.stocks[symbol],key=stock.displaySector||stock.sector||'Unclassified';
   if(!groups.has(key))groups.set(key,[]);
   groups.get(key).push({symbol,value:stock.periodReturns?.[period]});
 }
 const scale=[4,8,15,30,45,75,150,300][Object.keys(rfPeriods).indexOf(period)];
 return '<p class="small">Price returns · '+esc(data.updated)+' · Week = 5 sessions · Long ranges may use prior month-end · — unavailable</p>'+
 [...groups.keys()].sort().map(key=>{
 const items=groups.get(key).sort((a,b)=>rfCompare(a.value,b.value,a.symbol,b.symbol,order));
 return '<h3>'+esc(key)+' · '+items.length+'</h3><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(88px,1fr));gap:4px">'+items.map(({symbol,value})=>{
 const valid=Number.isFinite(value),level=valid?Math.min(4,Math.ceil(4*Math.sqrt(Math.abs(value)/scale))):0;
 const bg=!valid?'#edf0f3':!level?'#d9e0e5':(value>0?['#d6f6e6','#8fdfb9','#137750','#06472e']:['#ffe1df','#ffa7a2','#b43939','#731a28'])[level-1];
 return '<button data-open="'+esc(symbol)+'" title="'+esc(name(symbol))+'" style="border:0;border-radius:6px;padding:12px 2px;background:'+bg+';color:'+(level>=3?'white':'#132332')+'"><strong>'+esc(symbol)+'</strong><br>'+(valid?pct(value):'—')+'</button>';
 }).join('')+'</div>';
 }).join('');
}
const sortFields={
 ...Object.fromEntries(Object.entries(rfPeriods).filter(([k])=>k!=='1D').map(([k,label])=>['period'+k,{stockOnly:true,label:label+' price return',value:s=>s.periodReturns?.[k],format:pct}])),
 score:{label:'Model score',value:(stock,row)=>row.score,format:v=>Number.isFinite(v)?v.toFixed(2)+'/100':'—'},
 technical:{stockOnly:true,label:'Technical grade',value:(_stock,row)=>technicalScore(scoreReadings(row.symbol)),format:v=>Number.isFinite(v)?v+'/100':'—'},
 fundamental:{stockOnly:true,label:'Fundamental investment grade',value:(_stock,row)=>figGrade(row.symbol)?.score,format:formatScore},
 combined:{stockOnly:true,label:'Combined investment grade',value:(_stock,row)=>figCombined(row.symbol),format:formatScore},
 coveredCall:{stockOnly:true,label:'Covered Call score',value:(_stock,row)=>optionEvaluation(row.symbol,'call')?.score,format:formatScore},
 cashPut:{stockOnly:true,label:'Cash-Secured Put score',value:(_stock,row)=>optionEvaluation(row.symbol,'put')?.score,format:formatScore},
 earnings:{stockOnly:true,label:'Earnings date',date:true,value:stock=>Date.parse(nextEarnings(stock)?.date),format:v=>Number.isFinite(v)?rankingDate(v):'—'},
 dividendYield:{label:'Dividend yield',value:stock=>stock.dividendYield,format:yieldPercent},
 dividendAmount:{label:'Dividend per share',value:stock=>stock.dividend?.status==='none'?0:stock.dividend?.amount,format:dividendAmount},
 dividendFrequency:{label:'Dividend frequency',value:stock=>stock.dividend?.status==='none'?0:stock.dividend?.payments,format:dividendFrequency},
 dividendDate:{label:'Dividend ex-date',date:true,value:stock=>Date.parse(stock.dividend?.exDate),format:v=>Number.isFinite(v)?rankingDate(v):'—'},
 dividendPayDate:{label:'Dividend payment date',date:true,value:stock=>Date.parse(stock.dividend?.payDate),format:v=>Number.isFinite(v)?rankingDate(v):'—'},
 daily:{label:'Daily return',value:stock=>stock.change,format:pct},
 cagr10:{label:'10-year return (CAGR)',value:stock=>stock.cagr?.[cagrPeriods.indexOf(10)],format:pct},
 lowTarget:{stockOnly:true,label:'Low target',value:stock=>targetMetrics(stock).low,format:money},
 spread:{stockOnly:true,label:'Price − low target',value:stock=>targetMetrics(stock).difference,format:v=>(v>0?'+':'')+money(v)},
 upside:{stockOnly:true,label:'Avg. target upside',value:stock=>targetMetrics(stock).upside,format:pct}
};
function fieldFor(sort){return sortFields[sort.replace(/(High|Low)$/,'')]}
function sortRows(rows, stocks, sort) {
 const field=fieldFor(sort);
 return rows.map(row=>{
   const security=stocks[row.symbol];
   return {row,value:field.stockOnly&&security.kind==='ETF'?null:field.value(security,row)};
 }).sort((a,b) => {
   const x=a.value,y=b.value;
   if(Number.isFinite(x)!==Number.isFinite(y)) return Number.isFinite(x)?-1:1;
   if(Number.isFinite(x)&&x!==y) return sort.endsWith('Low')?x-y:y-x;
   return a.row.symbol.localeCompare(b.row.symbol,'en');
 }).map(entry=>entry.row);
}
function modelRows(group, stocks, sector){
 const scoped=group.map(row=>({...row,sector:stocks[row.symbol]?.displaySector||row.sector})).filter(row=>sector==='All sectors'||row.sector===sector);
 return sortRows(scoped,stocks,'score').map((row,index)=>({...row,rank:Number.isFinite(row.score)?index+1:null}));
}
const controls=document.createElement('div');
controls.className='market-list-controls';
controls.style.margin='0 0 12px';
controls.innerHTML='<label class="market-sort-label">Sort by <select id="ordering"><option value="score">Model score</option><option value="technicalHigh">Technical grade · highest first</option><option value="technicalLow">Technical grade · lowest first</option><option value="dailyHigh">Daily return · highest first</option><option value="dailyLow">Daily return · lowest first</option>'+Object.entries(sortFields).filter(([key])=>!['score','daily','technical'].includes(key)).map(([key,field])=>['High','Low'].map(dir=>'<option value="'+key+dir+'">'+field.label+' · '+(field.date?(dir==='High'?'latest':'earliest'):(dir==='High'?'highest':'lowest'))+' first</option>').join('')).join('')+'</select></label><label class="market-grade-filter" id="technicalFilterLabel">Technical grade <select id="technicalFilter"><option value="all">All technical grades</option><option value="above85">Above 85 (86–100)</option><option value="strongBuy">Strong Buy (85–100)</option><option value="buy">Buy (70–84)</option><option value="neutral">Watch / Neutral (31–69)</option><option value="sell">Sell (16–30)</option><option value="strongSell">Strong Sell (0–15)</option><option value="unrated">Technical grade unavailable</option></select></label><label class="market-grade-filter" id="figFilterLabel"> Fundamental grade <select id="figFilter"><option value="all">All grades</option><option value="A+">A+ Exceptional</option><option value="A">A Strong</option><option value="B">B Favorable</option><option value="C">C Moderate</option><option value="D">D Weak</option><option value="F">F Elevated risk</option><option value="unrated">Provisional / unavailable</option></select></label><details><summary style="padding:6px 0">How stocks are ranked</summary><p id="rankGuide"></p></details>';
$('cards').before(controls);
const heatTools=document.createElement('div');
heatTools.hidden=true;
heatTools.innerHTML='<label>Return period<select id="heatPeriod">'+Object.entries(rfPeriods).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select></label><label>Sort within sectors<select id="heatOrder"><option value="High">Highest first</option><option value="Low">Lowest first</option></select></label>';
heatTools.addEventListener('change',()=>update());
controls.prepend(heatTools);
$('ordering').addEventListener('change',()=>{limit=18;update()});
$('figFilter').addEventListener('change',()=>{limit=18;update()});
$('technicalFilter').addEventListener('change',()=>{limit=18;update()});
let changesOpen=false, sectorsOpen=false, historyFilter='All changes';
const histories=new Map(), loadingHistory=new Set(), failedHistory=new Set();
function cagrCard(stock,future=false){
 const cells=cagrPeriods.map((years,i)=>{
   const value=stock.cagr?.[i], missing=Number.isFinite(value)?'':' title="Insufficient history for this period"';
   return '<span class="'+performanceTone(value)+'"'+missing+'>'+years+'Y<b>'+pct(value)+'</b></span>';
 }).join('');
 return '<span class="cagr"><small>'+(future?'Annualized price change':'Annualized return (CAGR)')+' · through Dec '+(stock.cagrYear||data.cagrYear)+'</small><span class="cagr-grid">'+cells+'</span></span>';
}
const historyPanel=document.createElement('section');
historyPanel.hidden=true;
historyPanel.innerHTML='<label>Show <select aria-label="Change type"><option>All changes</option><option>Added</option><option>Removed</option><option>Rank changed</option></select></label><p class="small"></p><div aria-live="polite"></div>';
$('cards').before(historyPanel);
historyPanel.querySelector('select').onchange=e=>{historyFilter=e.target.value;limit=18;renderHistory()};
const changeTime=rankfolioFormatter(Intl.DateTimeFormat,{timeZone:'America/New_York',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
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
const futureNames={ES:'E-mini S&P 500',YM:'E-mini Dow Jones Industrial Average',NQ:'E-mini Nasdaq-100'};
const futuresPanel=document.createElement('section');
futuresPanel.hidden=true;
$('cards').before(futuresPanel);
let futuresOpen=false;
const indexPoints=rankfolioFormatter(Intl.NumberFormat,{minimumFractionDigits:2,maximumFractionDigits:2});
function futureDetails(root){
 const q=futureDisplayQuote(root);
 const format=n=>Number.isFinite(n)?indexPoints.format(n):'Unavailable';
 return '<p>'+esc(q.contract||futureNames[root])+'</p><dl><dt>Previous close</dt><dd>'+format(q.previous)+'</dd><dt>Session low</dt><dd>'+format(q.low)+'</dd><dt>Session high</dt><dd>'+format(q.high)+'</dd></dl>'+(q.schwab?'<details class="rf-market-details"><summary>Schwab quote details</summary>'+schwabMetrics(q,'')+'</details>':'<a href="https://finance.yahoo.com/quote/'+root+'%3DF/" target="_blank" rel="noopener">View delayed contract quote ↗</a>');
}
let futureRoot='ES', watchFuture=false;
const multipliers={ES:50,YM:5,NQ:20};
const pointPrice=n=>Number.isFinite(n)?indexPoints.format(n)+' pts':'—';
function futuresDetailActive(){return futuresOpen||(watch&&watchFuture&&saved.has('/'+futureRoot))}
function currentChartSymbol(){return futuresDetailActive()?futureRoot+'=F':selected}
function futureDisplayQuote(root){
 const original=data.futures[root]||{}, privateQuote=schwabCard('/'+root);
 if(!privateQuote)return {...original,schwab:false};
 // Do not mix delayed contract values with a Schwab quote.
 return {...privateQuote,schwab:true,history:original.history,contract:privateQuote.contract||'/'+root};
}
function futureQuoteStamp(q){
 if(!q.schwab)return 'Delayed quote · '+(Number.isFinite(q.time)?changeTime.format(new Date(q.time*1000)):'Time unavailable');
 if(q.error)return q.error;
 if(!Number.isFinite(q.price))return schwabCardProblem||'Waiting for Schwab futures quote';
 const source=q.realtime===true?(q.stream?'Schwab stream · Real-time trade':'Schwab · Real-time entitlement'):q.realtime===false?'Schwab · Delayed quote':'Schwab · Entitlement unverified';
 return source+' · '+(Number.isFinite(q.at)?changeTime.format(q.at)+(Date.now()-q.at>120000?' · Quote older than 2 min':''):'Quote timestamp unavailable')+(q.serverCached?' · Server cached Schwab quote':q.retained?' · Last known Schwab quote':'')+(schwabCardProblem?' · '+schwabCardProblem:'');
}
function futureCard(root){
 const q=futureDisplayQuote(root),h=q.history,change=q.previous>0&&Number.isFinite(q.price)?100*(q.price/q.previous-1):null;
 const stats=[['Previous close',q.previous],['Session low',q.low],['Session high',q.high]];
 return '<article class="card '+(futuresDetailActive()&&futureRoot===root?'active':'')+'"><button class="open" data-future="'+root+'"><span class="row"><span class="futureSymbol">/'+root+'</span><span><span class="company">'+esc(futureNames[root])+'</span><br><span class="ticker">'+esc(q.contract)+'</span></span></span><span class="prices"><b class="price">'+pointPrice(q.price)+'</b>'+pill(pct(change),change)+'</span><span class="target-grid">'+stats.map(([label,n])=>'<span class="card-stat"><small>'+label+'</small><strong>'+pointPrice(n)+'</strong></span>').join('')+'</span><span class="small">'+esc(futureQuoteStamp(q))+'</span>'+cagrCard(h,true)+'</button>'+save('/'+root)+'</article>';
}
function futureHeadline(root){
 const q=futureDisplayQuote(root);
 const delta=q.previous>0&&Number.isFinite(q.price)?q.price-q.previous:null;
 const move=delta===null?null:100*delta/q.previous;
 return '<p class="muted">'+esc(futureQuoteStamp(q))+'</p><div class="headline"><div>'+(q.schwab?'Schwab price':'Current price')+'<div class="price">'+pointPrice(q.price)+'</div></div><div>Day change<br>'+pill(delta===null?'—':(delta>0?'+':'')+pointPrice(delta)+' ('+pct(move)+')',delta)+'</div></div>';
}
function futureDetail(){
 const root=futureRoot,q=futureDisplayQuote(root),h=q.history;
 const stats=[['Historical previous close',pointPrice(h.prev),h.prevDate],['Historical latest close',pointPrice(h.close),h.trade],['Historical closing change',pct(100*(h.close/h.prev-1)),'',performanceTone(h.close-h.prev)]];
 $('detail').innerHTML='<div class="identity"><span class="futureSymbol">/'+root+'</span><div><h2>'+esc(futureNames[root])+'</h2><span class="ticker" data-future-contract>'+esc(q.contract)+'</span></div>'+save('/'+root)+'</div><div data-future-headline>'+futureHeadline(root)+'</div><div data-schwab-connection>'+schwabConnectionLink()+'</div><div class="tiles">'+stats.map(([label,v,date,tone])=>'<div class="tile '+(tone||'')+'"><span>'+label+'</span><strong>'+v+'</strong><small>'+date+'</small></div>').join('')+'</div><section id="priceChart"></section><section class="reason"><h3>Contract details</h3><div data-future-details>'+futureDetails(root)+'</div><p>One index point is worth '+money(multipliers[root])+' per E-mini contract.</p></section>'+financialTiles(h,true)+cagrCard(h,true)+'<p class="small">Historical changes track the front-month price series across contract rolls. Actual trade results depend on entry, exit and roll prices.</p>';
 if(!matchMedia('(max-width:760px)').matches||document.body.classList.contains('detail-open'))renderPriceChart(root+'=F');
}
function refreshFutureDisplay(root){
 for(const b of document.querySelectorAll('[data-future="'+root+'"]'))b.innerHTML=cardContents(futureCard(root));
 if(detailVisible()&&futuresDetailActive()&&futureRoot===root){
   const detail=$('detail'), quote=futureDisplayQuote(root), hero=detail.querySelector('[data-future-headline]'), contract=detail.querySelector('[data-future-contract]'), details=detail.querySelector('[data-future-details]');
   if(hero)hero.innerHTML=futureHeadline(root);
   if(contract)contract.textContent=quote.contract;
   if(details){const expanded=details.querySelector('details')?.open;details.innerHTML=futureDetails(root);if(expanded&&details.querySelector('details'))details.querySelector('details').open=true;}
 }
}
function showFutures(){
 $('heading').textContent='Index futures';
 $('stamp').textContent=schwabCardSession?'Schwab futures quotes · Check timestamp and entitlement':'Quotes may be delayed · Connect Schwab in contract details';
 $('more').hidden=true;
 document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav==='futures'?'page':'false'));
 futuresPanel.innerHTML=Object.keys(futureNames).map(futureCard).join('');
 futureDetail();
}
const refreshMs=120000, attempts=new Map();
let catalogRequest, catalogReady=false, catalogError=false;
function loadEtfCatalog(){
 if(catalogReady||catalogRequest)return;
 catalogError=false;
 catalogRequest=fetch('etf-catalog.json').then(response=>{
   if(!response.ok)throw Error();
   return response.json();
 }).then(payload=>{
   if(!Array.isArray(payload.rows)||!payload.fields?.includes('symbol'))throw Error();
   const fields=Object.fromEntries(payload.fields.map((field,i)=>[field,i]));
   for(const row of payload.rows){
     const symbol=row[fields.symbol];
     if(row[fields.currency]!=='USD'||data.stocks[symbol]||data.funds[symbol])continue;
     const time=row[fields.time], tz=row[fields.tz]||'UTC';
     const date=Number.isFinite(time)?new Date(time*1000).toISOString().slice(0,10):'';
     const dividendYield=row[fields.dividendYield];
     data.funds[symbol]={kind:'ETF',fromCatalog:true,name:row[fields.name],sector:row[fields.category]||'Unclassified',
       exchange:row[fields.exchange],family:row[fields.family],assets:row[fields.assets],date,price:row[fields.price],
       change:row[fields.change],dividendYield,yieldSource:Number.isFinite(dividendYield)?'Yahoo Finance':null,
       returns:[null,row[fields.threeMonths],null,row[fields.ytd]],settled:{tz,currency:row[fields.currency]||'USD',trade:''}};
   }
   catalogReady=true;
 }).catch(()=>{catalogError=true}).finally(()=>{
   catalogRequest=null;
   if(etfsOpen||watch)update();
 });
}
function watchlistCounts(stocks,funds,futures,bookmarks){
 const rootSymbols=Object.keys(futures).map(root=>'/'+root);
 const groups=[['Stocks',Object.keys(stocks)],['USD ETFs',Object.keys(funds)],['Futures',rootSymbols]];
 return groups.map(([label,symbols])=>[label,symbols.filter(symbol=>bookmarks.has(symbol)).length,symbols.length]);
}
function renderWatchTotals(){
 const section=$('watchTotals');
 section.hidden=!watch;
 if(!watch)return;
 const rows=watchlistCounts(data.stocks,data.funds,data.futures,saved);
 const totals=rows.reduce((sum,[,saved,tracked])=>[sum[0]+saved,sum[1]+tracked],[0,0]);
 rows.unshift(['Total assets',...totals]);
 const format=new Intl.NumberFormat(rankfolioLocale);
 const count=(value,needsCatalog)=>needsCatalog&&!catalogReady?(catalogError?'Unavailable':'Loading…'):format.format(value);
 section.innerHTML='<table><thead><tr><th scope="col">Asset type</th><th scope="col">Saved</th><th scope="col">Tracked</th></tr></thead><tbody>'+
   rows.map(([label,bookmarked,tracked])=>{
     const needsCatalog=label==='USD ETFs'||label==='Total assets';
     return '<tr><th scope="row">'+label+'</th><td>'+count(bookmarked,needsCatalog)+'</td><td>'+count(tracked,needsCatalog)+'</td></tr>';
   }).join('')+'</tbody></table>';
}
const fundHistoryRequests=new Map();
const fundHistoryAttempts=new Map();
function loadFundHistory(symbol){
 if(fundHistoryRequests.has(symbol))return fundHistoryRequests.get(symbol);
 const request=fetch(data.api+'/etf/'+encodeURIComponent(symbol)+'/history',{signal:AbortSignal.timeout(45000)}).then(response=>{
   if(!response.ok)throw Error();
   return response.json();
 }).then(({fund,chart})=>{
   if(!chart?.series||!fund?.settled)throw Error();
   chartCache.set(symbol,chart);
   const d=data.funds[symbol];
   const previous=d.returns||[], returns=fund.returns||[];
   Object.assign(d,fund,{returns:previous.map((v,i)=>returns[i]??v)});
   if(!Number.isFinite(d.dividendYield)&&Number.isFinite(d.price)&&d.price>0){
     const amount=d.dividend?.status==='none'?0:d.dividend?.trailingCash;
     if(Number.isFinite(amount))d.dividendYield=100*amount/d.price;
   }
 }).catch(()=>{chartCache.set(symbol,null)}).finally(()=>{
   fundHistoryAttempts.set(symbol,Date.now());
   fundHistoryRequests.delete(symbol);
 });
 fundHistoryRequests.set(symbol,request);
 return request;
}
function refreshFundCard(symbol){
 const fund=data.funds[symbol];
 for(const el of document.querySelectorAll('[data-quote="'+symbol+'"]'))el.innerHTML=stockQuoteLine(symbol);
 refreshWeeklyRanges(symbol);
 for(const el of document.querySelectorAll('[data-fund-facts="'+symbol+'"]'))el.innerHTML=fundFacts(fund);
}

function rollingRanges(stock,quote,expanded=false){
 const live=quote?.weeklyRanges, record=live||stock.weeklyRanges;
 if(!record?.weeks?.length)return '<span class="small">Weekly ranges unavailable</span>';
 const currency=quote?.currency||stock.settled?.currency||'USD';
 const rows=record.weeks.map(w=>{
   const available=Number.isFinite(w.low)&&Number.isFinite(w.high);
   const value=n=>available?money(n,currency):'—';
   return '<span class="weeklyRow" role="row"><span role="cell">'+esc(rankingDate(w.start))+'</span><span role="cell">'+value(w.low)+'</span><span role="cell">'+value(w.high)+'</span><strong role="cell">'+value(w.high-w.low)+'</strong></span>';
 }).join('');
 const ranges=record.weeks.filter(w=>Number.isFinite(w.low)&&Number.isFinite(w.high)&&w.high>=w.low)
   .map(w=>w.high-w.low);
 const average=ranges.length?money(ranges.reduce((sum,range)=>sum+range,0)/ranges.length,currency):'—';
 const averageRow='<span class="weeklyRow weeklyAverage" role="row"><span role="rowheader" aria-colspan="3">Average weekly range ('+ranges.length+'/'+record.weeks.length+')</span><strong role="cell">'+average+'</strong></span>';
 return '<details class="weeklyDisclosure"'+(expanded?' open':'')+'><summary>Weekly price ranges</summary><span class="weeklyRanges" role="table" aria-label="Ten weekly trading ranges"><span class="weeklyRow weeklyHeader" role="row"><span role="columnheader">Week of</span><span role="columnheader">Low</span><span role="columnheader">High</span><span role="columnheader">High − low</span></span>'+rows+averageRow+'</span><span class="small">Prices through '+esc(rankingDate(record.through))+'</span></details>';
}
function refreshWeeklyRanges(symbol){
 for(const el of document.querySelectorAll('[data-weekly-ranges="'+symbol+'"]')){
   el.innerHTML=rollingRanges(instrument(symbol),quotes.get(symbol)?.value,el.querySelector('details')?.open);
 }
}
function dividendCard(instrument, expanded=false){
 const dividend=instrument.dividend||{};
 const {status,amount,frequency,exDate,payDate,historical}=dividend;
 const today=strategyDate.format(new Date());
 let rows='<strong>Data unavailable</strong>';
 if(status==='none'){
   rows='<strong>'+ (instrument.kind==='ETF'?'No distribution':'No dividend')+'</strong>';
 }else if(status==='reported'){
   const label=exDate>=today?'Next ex-date':'Last ex-date';
   rows='<strong>'+esc(money(amount,instrument.settled?.currency||'USD',6))+' / share</strong><small>'+esc(historical?(frequency?'Historical · '+frequency:'Historical payout'):(frequency||'Frequency unconfirmed'))+'</small>'+
     '<small>'+label+' · '+esc(rankingDate(exDate))+'</small>'+
     (payDate||expanded?'<small>Payment date · '+esc(payDate?rankingDate(payDate):'Unavailable')+'</small>':'');
 }
 const tag=expanded?'section':'span';
 const fund=instrument.kind==='ETF';
 const yieldText='<span class="dividendYield" title="'+(instrument.yieldSource?'Distribution yield reported by Yahoo Finance':'Cash distributions over the past 12 months divided by the snapshot price')+'"><small>'+(fund?'Distribution yield':'Dividend yield')+'</small><strong>'+yieldPercent(instrument.dividendYield)+'</strong></span>';
 return '<'+tag+' class="cardDividend"><small>'+(fund?'Distribution':'Dividend')+'</small>'+rows+yieldText+'</'+tag+'>';
}
function snapshotLabel(d){
 return (d.fromCatalog?'Yahoo Finance snapshot':'MarketScope snapshot')+' · '+(d.date||'Date unavailable');
}
const schwabCardsOrigin='https://rankfolio-quotes.onrender.com';
const schwabCardSessionKey='rankfolio-schwab-card-quotes';
const schwabProbeKey='rankfolio-schwab-auto-probe';
const schwabReturnKey='rankfolio-schwab-return-hash';
const schwabCardPrices=new Map();
const instrumentFundamentalRecords=new Map();
let figBook=null,figDevice='',figWeight=60;
try{const value=localStorage.getItem('rfFIGWeightV1');if(value!==null&&Number.isFinite(Number(value)))figWeight=Math.max(0,Math.min(100,Number(value)));}catch{}
function figGrade(symbol){return figBook?.grades?.[symbol]||null}
function figCombined(symbol){
 const f=figGrade(symbol)?.score,t=technicalScore(scoreReadings(symbol));
 return Number.isFinite(f)&&Number.isFinite(t)?Math.round((f*figWeight+t*(100-figWeight))/100):null;
}
function figTone(score){
 return !Number.isFinite(score)?'unavailable':score>=80?'fig-good':score>=70?'fig-favorable':score>=60?'fig-moderate':score>=45?'fig-weak':'fig-risk';
}
function figBadge(symbol){
 const g=figGrade(symbol),combined=figCombined(symbol),score=g?.score;
 return '<span class="fig-badge '+figTone(score)+'"><small>Fundamental investment grade</small><strong>'+
  esc(Number.isFinite(score)?g.grade+' · '+score+'/100':g?.grade==='Sector model unavailable'?'Sector model unavailable':Number.isFinite(g?.provisional)?'Provisional · '+g.provisional+'/100':'Awaiting verified data')+
  '</strong><small>'+esc(g?g.coverage+'% weighted coverage · '+g.peerCount+' sector stocks':'Schwab research data')+
  (Number.isFinite(combined)?' · Combined '+combined+'/100':'')+'</small></span>';
}
function figFilterMatches(symbol,filter){
 if(filter==='all')return true;const g=figGrade(symbol);
 return filter==='unrated'?!Number.isFinite(g?.score):Number.isFinite(g?.score)&&g.grade===filter;
}
function refreshFIGDisplays(){
 if(!data)return;
 const sort=$('ordering')?.value||'',filter=$('figFilter')?.value||'all';
 if((/^(fundamental|combined)/.test(sort)||filter!=='all')&&!settingsOpen&&!etfsOpen&&!fxOpen&&!sectorsOpen&&!futuresOpen&&!changesOpen&&!document.body.classList.contains('detail-open'))update();
 else{
   for(const el of document.querySelectorAll('[data-fig-card]'))el.innerHTML=figBadge(el.dataset.figCard);
   const detail=$('detail').querySelector('[data-fig-detail]');
   if(detail)detail.innerHTML=figDetailMarkup(detail.dataset.figDetail);
 }
}

function rememberInstrumentFundamental(symbol,record){
 if(!record||!Number.isFinite(record.checkedAt)||record.checkedAt<=0||record.checkedAt>Date.now()+5000||!record.fields||!record.fieldTimes)return false;
 const prior=instrumentFundamentalRecords.get(symbol);
 if(prior&&prior.checkedAt>=record.checkedAt)return false;
 const fields={...prior?.fields},fieldTimes={...prior?.fieldTimes};
 for(const [key,value] of Object.entries(record.fields)){
   const at=record.fieldTimes[key];
   if(Number.isFinite(value)&&Number.isFinite(at)&&at>0&&at<=record.checkedAt&&(!fieldTimes[key]||at>=fieldTimes[key])){
     fields[key]=value;fieldTimes[key]=at;
   }
 }
 instrumentFundamentalRecords.set(symbol,{fields,fieldTimes,checkedAt:record.checkedAt});
 return true;
}
function effectiveFundamentals(quote,symbol){
 return {...quote?.fundamentals,...instrumentFundamentalRecords.get(symbol)?.fields};
}
function fundamentalGrade(f,symbol){
 const d=data?.stocks?.[symbol];
 if(!d||/financ|real estate/i.test(d.sector||''))return null;
 const checks=[['Profitability',f.netProfitMarginTTM??f.netProfitMargin,v=>v>0],['Valuation (P/E)',f.peRatio,v=>v>0&&v<=30],['Liquidity (current ratio)',f.currentRatio,v=>v>=1],['Return on equity',f.returnOnEquity,v=>v>0]];
 const available=checks.filter(([,v])=>Number.isFinite(v)).length;
 return {checks,available,score:available===checks.length?checks.filter(([,v,test])=>test(v)).length*25:null};
}
const schwabQuoteCacheKey='rankfolio-schwab-last-quotes-v1';
const positiveQuoteValue=v=>Number.isFinite(v)&&v>0;
function quoteDay(at){
 return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(at);
}
function validQuoteValue(q,now=Date.now()){
 return positiveQuoteValue(q?.price)&&Number.isFinite(q.at)&&q.at>0&&q.at<=now+5000;
}
function retainQuote(q){
 return validQuoteValue(q)?{...q,retained:true}:q;
}
// Keep the price, change and reference close together. Never replace a valid
// snapshot with a missing symbol, empty response, or out-of-order observation.
function mergeRestQuote(prior,rest,now=Date.now()){
 if(!validQuoteValue(rest,now))return retainQuote(prior);
 const previous=[rest.previous,rest.market?.previous].find(positiveQuoteValue);
 const change=Number.isFinite(rest.change)?rest.change:previous?100*(rest.price/previous-1):null;
 if(validQuoteValue(prior,now)&&(!Number.isFinite(change)&&Number.isFinite(prior.change)||rest.at<prior.at)){
   // A stream tick may be newer than REST. Keep its original quote timestamp.
   return rest.at<prior.at&&prior.stream?prior:retainQuote(prior);
 }
 const sameContract=!prior?.contract||!rest.contract||prior.contract===rest.contract;
 const sameDay=validQuoteValue(prior,now)&&sameContract&&quoteDay(prior.at)===quoteDay(rest.at);
 const market={...(sameDay?prior.market:{}),...Object.fromEntries(Object.entries(rest.market||{}).filter(([,v])=>v!==null&&v!==undefined))};
 // A missing reference close can only be retained if it agrees with the
 // new price/change to within the provider's rounding precision.
 const oldClose=prior?.previous??prior?.market?.previous;
 const compatible=sameDay&&positiveQuoteValue(oldClose)&&Number.isFinite(change)&&Math.abs(100*(rest.price/oldClose-1)-change)<.015;
 if(!previous&&!compatible){
   if(validQuoteValue(prior,now)&&positiveQuoteValue(oldClose))return retainQuote(prior);
   delete market.previous;
 }
 const next={...rest,change,market,fundamentals:{...prior?.fundamentals,...Object.fromEntries(Object.entries(rest.fundamentals||{}).filter(([,v])=>v!=null))},
   retained:false,serverCached:false,stream:false,liquidityAt:positiveQuoteValue(rest.market?.bid)&&rest.market?.ask>=rest.market.bid?rest.at:null};
 if(previous||compatible){market.previous=previous||oldClose;if(rest.contract)next.previous=market.previous;}
 // Preserve a same-session market range if the provider omits it.
 if(sameDay)for(const key of ['low','high'])if(!positiveQuoteValue(next[key])&&positiveQuoteValue(prior[key]))next[key]=prior[key];
 return next;
}
function loadSchwabQuoteCache(device){
 try{
  const saved=JSON.parse(localStorage.getItem(schwabQuoteCacheKey)||'null');
  if(saved?.device!==device||!Array.isArray(saved.entries))return;
  for(const [symbol,value] of saved.entries.slice(0,750))if(typeof symbol==='string'&&/^(?:[A-Z][A-Z0-9.-]{0,14}|\/(?:ES|YM|NQ))$/.test(symbol)&&validQuoteValue(value))schwabCardPrices.set(symbol,{value:retainQuote(value),checked:0});
 }catch{}
}
function saveSchwabQuoteCache(){
 if(!validSchwabSession(schwabCardSession))return;
 try{
  const entries=[...schwabCardPrices].filter(([,e])=>validQuoteValue(e.value)).sort((a,b)=>b[1].value.at-a[1].value.at).slice(0,750).map(([s,e])=>[s,e.value]);
  localStorage.setItem(schwabQuoteCacheKey,JSON.stringify({device:schwabCardSession.split('.')[0],entries}));
 }catch{}
}
let schwabCardSession='', schwabCardRequest=false, schwabCardProblem='',schwabRetryAt=0;
let allQuotesRefreshing=false;
const schwabCardToken=/^[a-f0-9]{64}\.[0-9]{1,12}\.[a-f0-9]{64}$/;
function validSchwabSession(value){
 return typeof value==='string'&&schwabCardToken.test(value)&&Number(value.split('.')[1])*1000>Date.now();
}
function rememberSchwabSession(value){
 if(!validSchwabSession(value))return;
 const device=value.split('.')[0];
 if(schwabCardSession.split('.')[0]!==device){schwabCardPrices.clear();instrumentFundamentalRecords.clear();figBook=null;figDevice='';loadSchwabQuoteCache(device);}
 schwabCardSession=value;
 try{localStorage.setItem(schwabCardSessionKey,value)}catch{}
 try{sessionStorage.setItem(schwabCardSessionKey,value)}catch{}
}
function forgetSchwabSession(){
 schwabCardSession='';
 schwabCardPrices.clear();instrumentFundamentalRecords.clear();figBook=null;figDevice='';
 rfPrivateHistory.clear();candleCache.clear();
 try{localStorage.removeItem(schwabCardSessionKey);localStorage.removeItem(schwabQuoteCacheKey)}catch{}
 try{sessionStorage.removeItem(schwabCardSessionKey)}catch{}
}
function autoConnectSchwab(){
 let last=0;
 try{last=Number(localStorage.getItem(schwabProbeKey)||0)}catch{}
 if(Date.now()-last<86400000)return false;
 try{localStorage.setItem(schwabProbeKey,String(Date.now()))}catch{}
 try{sessionStorage.setItem(schwabReturnKey,location.hash)}catch{}
 location.replace(schwabCardsOrigin+'/api/schwab/card-auto-connect');
 return true;
}
const schwabCardParams=new URLSearchParams(location.hash.slice(1));
const schwabCardFragment=schwabCardParams.get('schwab-card-session'),schwabAutoUnavailable=schwabCardParams.has('schwab-card-unavailable');
if(schwabCardFragment!==null||schwabAutoUnavailable){
 let prior='';
 try{prior=sessionStorage.getItem(schwabReturnKey)||'';sessionStorage.removeItem(schwabReturnKey)}catch{}
 history.replaceState(null,'',location.pathname+location.search+(prior.startsWith('#')?prior:''));
 try{localStorage.setItem(schwabProbeKey,String(Date.now()))}catch{}
 if(validSchwabSession(schwabCardFragment))rememberSchwabSession(schwabCardFragment);
}
if(!schwabCardSession){
 let candidates=[];
 try{candidates.push(localStorage.getItem(schwabCardSessionKey))}catch{}
 try{candidates.push(sessionStorage.getItem(schwabCardSessionKey))}catch{}
 const saved=candidates.filter(validSchwabSession).sort((a,b)=>Number(b.split('.')[1])-Number(a.split('.')[1]))[0];
 if(saved)rememberSchwabSession(saved);
 else if(!schwabAutoUnavailable&&schwabCardFragment===null)autoConnectSchwab();
}
function schwabConnectionLink(){
 if(schwabCardProblem==='Renew Schwab authorization')return '<p><a href="'+schwabCardsOrigin+'/api/schwab/settings">Renew Schwab authorization</a></p>';
 if(schwabCardSession)return '<p class="small">Schwab quotes · '+esc(rfStreamStatus||'Automatic REST refresh')+'</p>';
 return '<p><a href="'+schwabCardsOrigin+'/api/schwab/card-connect">Connect Schwab prices</a></p>';
}

function schwabCardEligible(symbol){
 return Boolean(data.stocks[symbol]||(data.funds?.[symbol]&&/^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol)&&(data.funds[symbol].settled?.currency||'USD')==='USD')||(symbol.startsWith('/')&&Object.hasOwn(futureNames,symbol.slice(1))));
}
function schwabCard(symbol){
 if(!schwabCardSession||!schwabCardEligible(symbol))return null;
 const value=schwabCardPrices.get(symbol)?.value||{};
 return value;
}
function schwabCardStamp(quote){
 if(!Number.isFinite(quote.price))return schwabCardProblem||'Waiting for Schwab quote';
 if(!Number.isFinite(quote.at))return 'Schwab · Quote timestamp unavailable';
 const basis=quote.realtime===true?(quote.stream?'Schwab stream · Real-time trade':'Schwab · Real-time entitlement'):quote.realtime===false?'Schwab · Delayed quote':'Schwab · Entitlement unverified';
 return basis+' · '+changeTime.format(quote.at)+(Date.now()-quote.at>120000?' · Quote older than 2 min':'')+
   (quote.serverCached?' · Server cached Schwab quote':quote.retained?' · Last known Schwab quote':'')+(schwabCardProblem?' · '+schwabCardProblem:'');
}
const figMetricNames={operatingMarginTTM:'Operating margin TTM',netProfitMarginTTM:'Net margin TTM',returnOnEquity:'ROE',returnOnAssets:'ROA',grossMarginTTM:'Gross margin TTM',peRatio:'P/E',pbRatio:'P/B',pegRatio:'PEG',totalDebtToEquity:'Debt/equity',currentRatio:'Current ratio',beta:'Beta sensitivity',marketCap:'Market cap',avg10DaysVolume:'10-day dollar volume',avg3MonthsVolume:'3-month dollar volume',eps:'Positive earnings (EPS)',dividendYield:'Dividend yield',dividendAmount:'Dividend payout sustainability'};
function figDetailMarkup(symbol){
 const grade=figGrade(symbol),combined=figCombined(symbol);
 if(!grade)return figBadge(symbol)+'<p class="small">Awaiting the verified Schwab fundamental grade. Use Refresh Fundamentals &amp; Grade in Settings.</p>';
 const bar=g=>'<div class="fig-component"><div><span>'+esc(g.name)+' · '+g.weight+'%</span><b>'+esc(Number.isFinite(g.score)?g.score+'/100':g.weight?'Unavailable':'Not applicable')+'</b></div><div class="fig-track"><span class="'+figTone(g.score)+'" style="width:'+ (Number.isFinite(g.score)?Math.max(0,Math.min(100,g.score)):0)+'%"></span></div></div>';
 return figBadge(symbol)+'<p class="small">Sector: '+esc(grade.sector||'Unclassified')+' · '+esc(figBook?.version||'FIG')+' · '+esc(Number.isFinite(grade.asOf)?changeTime.format(grade.asOf):'Input timestamp unavailable')+'</p>'+
  '<div class="fig-components">'+grade.groups.map(bar).join('')+'</div>'+
  (grade.warnings.length?'<ul class="fig-warnings">'+grade.warnings.map(w=>'<li>'+esc(w)+'</li>').join('')+'</ul>':'')+
  '<h4>Combined investment grade</h4><p><b>'+esc(Number.isFinite(combined)?combined+'/100':'Unavailable')+'</b> · Fundamental '+figWeight+'% / Technical '+(100-figWeight)+'%</p><label>Fundamental weighting <input aria-label="Fundamental weighting" data-fig-weight type="range" min="0" max="100" step="5" value="'+figWeight+'"></label>'+
  '<details class="fig-checks"><summary>Individual scoring criteria</summary><dl class="rf-market-metrics">'+grade.checks.map(c=>'<div><dt>'+esc(figMetricNames[c.key]||c.key)+' · '+c.weight+'%</dt><dd>'+esc(Number.isFinite(c.score)?c.score+'/100':c.state)+'</dd><small>'+esc(c.peerCount+' valid sector comparisons')+'</small></div>').join('')+'</dl></details>'+
  '<div class="monitorActions"><button type="button" data-fig-history="'+esc(symbol)+'">Grade history</button><button type="button" data-fig-study>Forward study</button></div><p class="small">Research screening only, not a buy/sell instruction. Grades use sector-relative inputs with at least five valid peers, essential financial inputs and 80% weighted coverage. Current model is not backtested. Missing data is never assigned a fabricated score.</p>';
}
function fundamentalResearch(f,symbol){
 if(!data?.stocks?.[symbol])return '';
 return '<h3>Fundamental Investment Intelligence</h3><section data-fig-detail="'+esc(symbol)+'">'+figDetailMarkup(symbol)+'</section>';
}
function schwabMetrics(quote,currency='USD',symbol=''){
 const m=quote?.market||{}, f=effectiveFundamentals(quote,symbol);
 const price=v=>money(v,currency), count=v=>Number.isFinite(v)?new Intl.NumberFormat(rankfolioLocale,{maximumFractionDigits:2}).format(v):'—';
 const spread=Number.isFinite(m.bid)&&Number.isFinite(m.ask)&&m.bid>0&&m.ask>=m.bid?m.ask-m.bid:null;
 const rows=(items)=>items.map(([label,value])=>'<div><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>').join('');
 const market=[['Bid',price(m.bid)],['Ask',price(m.ask)],['Spread',price(spread)],['Bid size',count(m.bidSize)],['Ask size',count(m.askSize)],['Volume',count(m.volume)],['Open',price(m.open)],['Previous close',price(m.previous)],['Session high',price(m.high)],['Session low',price(m.low)],['Mark',price(m.mark)],['Last trade size',count(m.lastSize)],['52-week high',price(m.week52High)],['52-week low',price(m.week52Low)],['Open interest',count(m.openInterest)],['Security status',m.securityStatus||'—']];
 const fundamental=[['Market cap (provider units)',count(f.marketCap)],['P/E',count(f.peRatio)],['PEG',count(f.pegRatio)],['P/B',count(f.pbRatio)],['EPS',price(f.eps)],['Beta',count(f.beta)],['Dividend yield',Number.isFinite(f.dividendYield)?count(f.dividendYield)+'%':'—'],['Dividend amount',price(f.dividendAmount)],['Average volume (10 day)',count(f.avg10DaysVolume)],['Average volume (3 month)',count(f.avg3MonthsVolume)],['Gross margin TTM',count(f.grossMarginTTM)],['Net margin TTM',count(f.netProfitMarginTTM)],['Operating margin TTM',count(f.operatingMarginTTM)],['Current ratio',count(f.currentRatio)],['Debt/equity (provider units)',count(f.totalDebtToEquity??f.debtToEquity)],['Return on equity',count(f.returnOnEquity)],['Return on assets',count(f.returnOnAssets)]];
 const haveMarket=Object.values(m).some(v=>v!==null&&v!==undefined), haveFund=Object.values(f).some(v=>v!==null&&v!==undefined);
 const record=instrumentFundamentalRecords.get(symbol), retained=record?Object.values(record.fieldTimes).filter(t=>t<record.checkedAt).length:0;
 const fundStatus=record?'Instrument fundamentals checked '+changeTime.format(record.checkedAt)+' · '+Object.keys(record.fields).length+' fields available'+(retained?' · '+retained+' retained from earlier checks':''):'Detailed fundamentals not yet checked; quote fields shown if available.';
 const refreshButton=data?.stocks?.[symbol]?'<button type="button" data-fundamental-refresh="'+esc(symbol)+'" '+(fundamentalRefreshState.running||refreshAllState.running?'disabled':'')+'>'+ (fundamentalRefreshState.running?'Refreshing…':'↻ Refresh fundamentals &amp; grade')+'</button>':'';

 return '<p class="small">'+esc(schwabCardStamp(quote||{}))+'</p>'+
 (haveMarket?'<dl class="rf-market-metrics">'+rows(market)+'</dl><p class="small">Missing same-session fields may show their last available values.</p>':'<p class="small">Additional Schwab market fields unavailable.</p>')+
 ((haveFund||data?.stocks?.[symbol])?'<h3>Fundamentals</h3>'+refreshButton+(fundamentalRefreshState.symbol===symbol?'<p class="small" role="status">'+esc(fundamentalRefreshState.message)+'</p>':'')+'<p class="small">'+esc(fundStatus)+'</p><dl class="rf-market-metrics">'+rows(fundamental)+'</dl><p class="small">Schwab instrument data preferred; quote fields fill gaps. The check time is not the company reporting date. Missing values are not estimated.</p>'+fundamentalResearch(f,symbol):'');
}
// Research-only V3 composite. Never publishes signals or routes orders.
function v3Research(symbol,quote,now=Date.now()){
 const readings=publishedScores[symbol]||{};
 const context=readings['15M']?.entry, assessment=context?.entryChecks;
 const validScore=v=>Number.isFinite(v)&&v>=0&&v<=100;
 const clamp=v=>Math.max(0,Math.min(100,v));
 const frames=Object.entries(entryWeights);
 const fresh=!!context&&Number.isFinite(context.expires)&&now/1000<context.expires&&frames.every(([frame])=>
   validScore(readings[frame]?.score)&&Number.isFinite(context.expected?.[frame])&&readings[frame].time>=context.expected[frame]);
 const technical=fresh?frames.reduce((sum,[frame,weight])=>sum+readings[frame].score*weight/100,0):null;
 const volume=fresh&&validScore(readings['15M']?.components?.['Relative volume'])?readings['15M'].components['Relative volume']:null;
 const market=assessment?.market||{}, benchmark=['SPY','QQQ',assessment?.sectorETF];
 const unique=[...new Set(benchmark)];
 const direction=fresh&&assessment?.sectorETF&&unique.every(key=>typeof market[key]==='boolean')?100*unique.filter(key=>market[key]).length/unique.length:null;
 const atr=assessment?.atrPct,room=assessment?.roomPct;
 const range=fresh&&Number.isFinite(atr)&&atr>=0&&Number.isFinite(room)&&room>=0?50*clamp(100*atr)/100+50*clamp(100*room)/100:null;
 const bid=quote?.market?.bid,ask=quote?.market?.ask;
 const spread=Number.isFinite(bid)&&Number.isFinite(ask)&&bid>0&&ask>=bid?100*(ask-bid)/((ask+bid)/2):null;
 const live=!quote?.retained&&quote?.realtime===true&&Number.isFinite(quote.at)&&now-quote.at>=-5000&&now-quote.at<=120000&&!schwabCardProblem;
 const liquidity=live&&(Number.isFinite(quote.liquidityAt)&&now-quote.liquidityAt<=120000)&&spread!==null?clamp(100*(1-spread/.25)):null;
 const rows=[['Multi-timeframe grade',40,technical],['Closed-bar volume',20,volume],['Market and sector direction',15,direction],['ATR and resistance distance',15,range],['Live bid-ask liquidity',10,liquidity]];
 return {rows,score:rows.every(([, ,value])=>validScore(value))?Math.round(rows.reduce((sum,[,weight,value])=>sum+weight*value/100,0)):null};
}
function v3ResearchMarkup(symbol,quote){
 const result=v3Research(symbol,quote);
 return '<p class="small">Research preview only · not a published entry, backtest or brokerage order. Uses the existing closed-bar scan and fresh Schwab liquidity. Initial weights are unvalidated.</p>'+
 '<h3>'+ (result.score===null?'Insufficient fresh evidence':result.score+'/100 · Research composite')+'</h3>'+
 '<dl class="rf-market-metrics">'+result.rows.map(([name,weight,value])=>'<div><dt>'+esc(name)+' ('+weight+'%)</dt><dd>'+ (Number.isFinite(value)?Math.round(value)+'/100':'Unavailable')+'</dd></div>').join('')+'</dl>';
}
// Compute the tile from the same Schwab stock price and reference close as the live card.
function schwabClosingChange(quote){
 const price=quote?.price;
 const previous=[quote?.previous,quote?.market?.previous].find(v=>Number.isFinite(v)&&v>0);
 return {previous,change:Number.isFinite(price)&&price>0&&previous>0?100*(price/previous-1):null};
}
function schwabClosingChangeTile(symbol,quote){
 const {previous,change}=schwabClosingChange(quote);
 const basis=Number.isFinite(change)?'Schwab vs '+money(previous,'USD')+' close':'Schwab quote unavailable';
 return '<div class="tile '+performanceTone(change)+'" data-schwab-closing-change="'+esc(symbol)+'"><span>Closing change</span><strong>'+esc(pct(change))+'</strong><small>'+esc(basis)+'</small></div>';
}
function renderSchwabCards(symbols){
 const link=$('detail').querySelector('[data-schwab-connection]');
 if(link)link.innerHTML=schwabConnectionLink();
 for(const symbol of symbols){
   if(symbol.startsWith('/')){refreshFutureDisplay(symbol.slice(1));continue}
   for(const node of document.querySelectorAll('[data-quote="'+symbol+'"]'))node.innerHTML=stockQuoteLine(symbol);
   refreshTargetReference(symbol);
 }
 const hero=$('detail').querySelector('[data-schwab-card-quote]');
 const quote=schwabCard(selected);
 const closing=$('detail').querySelector('[data-schwab-closing-change]');
 if(closing&&closing.dataset.schwabClosingChange===selected)closing.outerHTML=schwabClosingChangeTile(selected,quote);
 const metrics=$('detail').querySelector('[data-schwab-metrics]');
 if(metrics&&quote)metrics.innerHTML=schwabMetrics(quote,stockPriceReference(selected).currency,selected);
 const v3=$('detail').querySelector('[data-v3-research]');if(v3)v3.innerHTML=v3ResearchMarkup(selected,quote);
 if(hero&&quote){
   hero.innerHTML='<p class="muted">'+esc(schwabCardStamp(quote))+'</p><div class="headline"><div>Schwab price<div class="price">'+
     money(stockPriceReference(selected).price,stockPriceReference(selected).currency)+'</div></div><div>Day change<br>'+pill(pct(quote.change),quote.change)+'</div></div>';
 }
}
// Display a server-maintained snapshot as soon as the app resumes; direct
// Schwab refresh remains independent and always wins at equal timestamps.
const serverQuoteChecks=new Map();
let serverQuoteBusy=false,serverQuoteDevice='';
async function hydrateSchwabCards(symbols){
 if(allQuotesRefreshing||serverQuoteBusy||!validSchwabSession(schwabCardSession)||document.hidden)return;
 const token=schwabCardSession,device=token.split('.')[0];
 if(serverQuoteDevice!==device){serverQuoteChecks.clear();serverQuoteDevice=device;}
 const requested=[...symbols].filter(s=>schwabCardEligible(s)&&Date.now()-(serverQuoteChecks.get(s)||0)>=120000).slice(0,50);
 if(!requested.length)return;
 serverQuoteBusy=true;
 for(const s of requested)serverQuoteChecks.set(s,Date.now());
 try{
   const response=await fetch(schwabCardsOrigin+'/api/schwab/card-cache',{
     method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
     body:JSON.stringify(requested),signal:AbortSignal.timeout(5000)
   });
   if(!response.ok)return;
   const quotes=await response.json();
   if(!validSchwabSession(schwabCardSession)||schwabCardSession.split('.')[0]!==device)return;
   const changed=[];
   for(const symbol of requested){
     const incoming=quotes?.[symbol],entry=schwabCardPrices.get(symbol),old=entry?.value;
     const fundamentalChanged=rememberInstrumentFundamental(symbol,incoming?.instrumentFundamental);
     if(!validQuoteValue(incoming)||(validQuoteValue(old)&&incoming.at<=old.at)){if(fundamentalChanged)changed.push(symbol);continue;}
     const value=mergeRestQuote(old,incoming);
     if(!validQuoteValue(value)||value.at!==incoming.at){if(fundamentalChanged)changed.push(symbol);continue;}
     schwabCardPrices.set(symbol,{value:{...value,retained:true,serverCached:true},checked:entry?.checked||0});
     changed.push(symbol);
   }
   if(changed.length){saveSchwabQuoteCache();renderSchwabCards(changed);}
 }catch{}finally{serverQuoteBusy=false;}
}
async function refreshSchwabCards(symbols){
 if(allQuotesRefreshing||schwabCardRequest||sectorsOpen||Date.now()<schwabRetryAt)return;
 if(!schwabCardSession)return;
 if(!validSchwabSession(schwabCardSession)){
   forgetSchwabSession();
   autoConnectSchwab();
   update();
   return;
 }
 const requested=[...symbols].filter(symbol=>schwabCardEligible(symbol)&&
   Date.now()-(schwabCardPrices.get(symbol)?.checked||0)>=10000).slice(0,50);
 if(!requested.length)return;
 const token=schwabCardSession;
 schwabCardRequest=true;
 for(const symbol of requested)schwabCardPrices.set(symbol,{value:schwabCardPrices.get(symbol)?.value||{},checked:Date.now()});
 try{
   const response=await fetch(schwabCardsOrigin+'/api/schwab/card-quotes',{
     method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
     body:JSON.stringify(requested),signal:AbortSignal.timeout(16000)
   });
   if(!schwabCardSession||schwabCardSession.split('.')[0]!==token.split('.')[0])return;
   if(response.status===401){
     forgetSchwabSession();
     schwabCardProblem='Schwab device authorization required';
     schwabRetryAt=Date.now()+60000;
     if(!autoConnectSchwab())update();
   }else if(response.status===409){
     schwabCardProblem='Renew Schwab authorization';
     schwabRetryAt=Date.now()+60000;
   }else if(response.ok){
     const result=await response.json();
     if(!schwabCardSession||schwabCardSession.split('.')[0]!==token.split('.')[0])return;
     const renewal=response.headers.get('X-RankFolio-Quote-Session');
     if(renewal)rememberSchwabSession(renewal);
     for(const symbol of requested){
       const prior=schwabCardPrices.get(symbol)?.value;
       const value=mergeRestQuote(prior,result?.[symbol]);
       schwabCardPrices.set(symbol,{value,checked:Date.now()});
     }
     saveSchwabQuoteCache();
     schwabCardProblem='';
   }else {schwabCardProblem='Schwab quotes are unavailable';schwabRetryAt=Date.now()+10000;}
 }catch{schwabCardProblem='Schwab quotes are unavailable';schwabRetryAt=Date.now()+10000}
 finally{
   if(schwabCardProblem&&schwabCardSession.split('.')[0]===token.split('.')[0]){
     for(const symbol of requested){const entry=schwabCardPrices.get(symbol);if(entry)entry.value=retainQuote(entry.value);}
     saveSchwabQuoteCache();
   }
   renderSchwabCards([...symbols].filter(schwabCardEligible));
   schwabCardRequest=false;
 }
}

// Explicit refresh: all ranked stocks, built-in ETFs, saved catalog ETFs and
// supported futures, regardless of the current filter or visible cards.
function allQuoteSymbols(snapshot,bookmarks){
 return [...new Set([...Object.keys(snapshot.stocks||{}),
   ...Object.entries(snapshot.funds||{}).filter(([s,f])=>!f.fromCatalog||bookmarks.has(s)).map(([s])=>s),
   ...Object.keys(snapshot.futures||{}).map(s=>'/'+s)])].filter(s=>schwabCardEligible(s)&&
     /^(?:[A-Z][A-Z0-9.-]{0,14}|\/(?:ES|YM|NQ))$/.test(s));
}
async function refreshAllSchwabQuotes(symbols,onProgress,cacheOnly=false){
 if(allQuotesRefreshing)throw Error('A full quote refresh is already running.');
 allQuotesRefreshing=true;
 const stats={total:symbols.length,checked:0,received:0,cached:0,cacheOnly,retained:0,unavailable:0,error:''};
 const pause=ms=>new Promise(r=>setTimeout(r,ms));
 let cacheChanged=false;
 const classify=(symbol,incoming,cached)=>{
   const prior=schwabCardPrices.get(symbol)?.value;
   const fundamentalChanged=rememberInstrumentFundamental(symbol,cached?.instrumentFundamental);
   if(cacheOnly){
     // Scheduled refresh hydrates from the independent background worker. Do
     // not downgrade a newer/equal direct or streaming quote to a cached one.
     let value=prior,accepted=false;
     if(validQuoteValue(cached)&&(!validQuoteValue(prior)||cached.at>prior.at)){
       const merged=mergeRestQuote(prior,cached);
       if(validQuoteValue(merged)&&merged.at===cached.at&&!merged.retained){
         value={...merged,retained:true,serverCached:true};accepted=true;cacheChanged=true;
       }
     }else if(validQuoteValue(cached)&&validQuoteValue(prior)&&cached.at===prior.at)accepted=true;
     if(validQuoteValue(value))schwabCardPrices.set(symbol,{value,checked:schwabCardPrices.get(symbol)?.checked||0});
     stats.checked++;
     if(accepted)stats.cached++;
     else if(validQuoteValue(value))stats.retained++;
     else stats.unavailable++;
     return value!==prior||fundamentalChanged;
   }
   let value=mergeRestQuote(prior,incoming);
   if(!validQuoteValue(incoming)&&validQuoteValue(cached)&&(!validQuoteValue(value)||cached.at>value.at)){
     const recovered=mergeRestQuote(value,cached);
     if(validQuoteValue(recovered))value={...recovered,retained:true,serverCached:true};
   }
   schwabCardPrices.set(symbol,{value,checked:Date.now()});
   stats.checked++;
   if(validQuoteValue(incoming)&&validQuoteValue(value)&&!value.retained&&value.at>=incoming.at)stats.received++;
   else if(validQuoteValue(value))stats.retained++;
   else stats.unavailable++;
 };
 try{
   // Let the existing read-only quote request finish; never overlap bulk batches.
   for(let waited=0;(schwabCardRequest||serverQuoteBusy)&&waited<18000;waited+=200)await pause(200);
   if(schwabCardRequest||serverQuoteBusy)throw Error('Another quote request is still running. Please retry.');
   if(!validSchwabSession(schwabCardSession))throw Error('Connect or renew Schwab to refresh all quotes.');
   const device=schwabCardSession.split('.')[0];
   for(let i=0;i<symbols.length;i+=50){
     const batch=symbols.slice(i,i+50),token=schwabCardSession;
     if(!validSchwabSession(token)||token.split('.')[0]!==device)throw Error('Schwab authorization changed. Connect again.');
     let incoming={};
     if(cacheOnly){
       let cached={};
       try{
         const response=await fetch(schwabCardsOrigin+'/api/schwab/card-cache',{
           method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
           body:JSON.stringify(batch),signal:AbortSignal.timeout(6000)});
         if(response.status===401||response.status===409){stats.error='Schwab authorization needs renewal.';break;}
         if(response.ok)cached=await response.json();else stats.error='Some server quote batches were unavailable.';
       }catch{stats.error='Some server quote batches were unavailable.';}
       if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab device changed.');
       const changed=[];
       for(const symbol of batch){
         if(classify(symbol,null,cached?.[symbol]))changed.push(symbol);
         if(validQuoteValue(cached?.[symbol]))serverQuoteChecks.set(symbol,Date.now());
       }
       if(changed.length)renderSchwabCards(changed);
       onProgress({...stats});
       if(i+50<symbols.length)await pause(100);
       continue;
     }
     try{
       const response=await fetch(schwabCardsOrigin+'/api/schwab/card-quotes',{
         method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
         body:JSON.stringify(batch),signal:AbortSignal.timeout(18000)});
       if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab device changed.');
       if(response.status===401||response.status===409){
         stats.error='Schwab authorization needs renewal.';
         break;
       }
       if(response.ok){
         incoming=await response.json();
         const renewal=response.headers.get('X-RankFolio-Quote-Session');
         if(renewal)rememberSchwabSession(renewal);
       }else stats.error='Some Schwab quote batches were unavailable.';
     }catch(e){
       if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab device changed.');
       stats.error='Some Schwab quote batches were unavailable.';
     }
     // Recover an existing server snapshot for missing values, without labeling
     // it as a fresh response or erasing a newer local observation.
     const missing=batch.filter(s=>!validQuoteValue(incoming?.[s]));
     let cached={};
     if(missing.length&&validSchwabSession(schwabCardSession)){
       try{
         const r=await fetch(schwabCardsOrigin+'/api/schwab/card-cache',{
           method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},
           body:JSON.stringify(missing),signal:AbortSignal.timeout(6000)});
         if(r.ok)cached=await r.json();
       }catch{}
     }
     if(schwabCardSession.split('.')[0]!==device)throw Error('Schwab device changed.');
     for(const symbol of batch)classify(symbol,incoming?.[symbol],cached?.[symbol]);
     saveSchwabQuoteCache();renderSchwabCards(batch);
     onProgress({...stats});
     if(i+50<symbols.length)await pause(250);
   }
   if(!cacheOnly){
     if(stats.checked===stats.total&&stats.received===stats.total)schwabCardProblem='';
     else if(stats.error)schwabCardProblem=stats.error;
   }
 }catch(e){stats.error=e.message||'Refresh interrupted.';}
 finally{
   if(cacheOnly&&cacheChanged)saveSchwabQuoteCache();
   allQuotesRefreshing=false;
   onProgress({...stats});scheduleQuotes();
 }
 return stats;
}

function stockPriceReference(symbol){
 const d=instrument(symbol),q=quotes.get(symbol)?.value,privateQuote=schwabCard(symbol);
 const price=privateQuote?privateQuote.price:q?.price??d.price;
 return {price:Number.isFinite(price)&&price>0?price:null,
   currency:privateQuote?'USD':q?.currency||d.settled?.currency||'USD',
   stamp:privateQuote?schwabCardStamp(privateQuote):q?changeTime.format(new Date(q.time*1000))+' · Regular session · May be delayed':snapshotLabel(d)};
}
function stockQuoteLine(symbol){
 const d=instrument(symbol),q=quotes.get(symbol)?.value;
 const privateQuote=schwabCard(symbol);
 const change=privateQuote?privateQuote.change:q?(q.prev>0?100*(q.price/q.prev-1):null):d.change;
 const {price,currency,stamp}=stockPriceReference(symbol);
 const earnings=nextEarnings(d);
 const date=earnings?rankingDate(earnings.date):'Unavailable';
 const status=earnings?.status;
 const earningsBadge=d.kind==='ETF'?'':'<span class="cardEarnings"><small>Next earnings</small><strong>'+esc(date)+'</strong>'+(status?'<small>'+esc(status)+'</small>':'')+'</span>';
 return '<span class="stockQuoteSummary"><span class="prices"><b class="price">'+money(price,currency)+'</b>'+pill(pct(change),change)+'</span><span class="cardCalendar">'+dividendCard(d)+earningsBadge+'</span></span><span class="small">'+esc(stamp)+'</span>'+cagrCard(d);
}
function detailVisible(){
 return !sectorsOpen&&(!settingsOpen||gradeHistoryStock)&&!fxOpen&&!changesOpen&&(!matchMedia('(max-width:760px)').matches||document.body.classList.contains('detail-open'));
}
function visibleSymbols(){
 if(sectorsOpen)return new Set(sectorQuoteSymbols());
 const symbols=new Set();
 if(detailVisible()&&(futuresDetailActive()||selected))symbols.add(futuresDetailActive()?'/'+futureRoot:selected);
 const pane=$('listPane').querySelector('.scroll').getBoundingClientRect();
 for(const button of document.querySelectorAll('#listPane [data-open],#listPane [data-future]')){
   const box=button.getBoundingClientRect();
   if(box.width&&box.height&&box.bottom>pane.top&&box.top<pane.bottom)symbols.add(button.dataset.open||'/'+button.dataset.future);
 }
 return symbols;
}
async function refreshQuote(symbol){
 const future=symbol.startsWith('/'),root=symbol.slice(1);
 attempts.set(symbol,Date.now());pending.add(symbol);
 const dynamic=data.funds[symbol]?.fromCatalog;
 const historyPending=dynamic&&(!chartCache.has(symbol)||chartCache.get(symbol)===null)
   &&Date.now()-(fundHistoryAttempts.get(symbol)||0)>refreshMs?loadFundHistory(symbol):null;
 const fundProfilePending=dynamic&&!holdingSnapshots.has(symbol)?loadFundHoldings(symbol):null;
 try{
   const response=await fetch(data.api+(future?'/futures/'+root:'/quote/'+encodeURIComponent(symbol)),{signal:AbortSignal.timeout(dynamic?45000:20000)});
   if(!response.ok)return;
   const q=await response.json();
   if(!Number.isFinite(q.price)||!Number.isFinite(q.time))return;
   if(future){
     if(q.time<data.futures[root].time)return;
     Object.assign(data.futures[root],q);
     refreshFutureDisplay(root);
   }else{
     if(q.time<(quotes.get(symbol)?.value.time||0)||(!dynamic&&q.trade<instrument(symbol).date))return;
     const kind=data.stocks[symbol]?strategySortKind():null;
     const previousScore=kind?optionEvaluation(symbol,kind)?.score:undefined;
     quotes.set(symbol,{value:q});
     if(sectorsOpen)updateSectorQuote(symbol,q);
     if(kind&&previousScore!==optionEvaluation(symbol,kind)?.score)refreshGradeOrder(symbol);
     else if(data.stocks[symbol])renderStrategyBoxes(symbol);
     for(const el of document.querySelectorAll('[data-quote="'+symbol+'"]'))el.innerHTML=stockQuoteLine(symbol);
     if(data.stocks[symbol])refreshTargetReference(symbol);
     refreshWeeklyRanges(symbol);
     if(detailVisible()&&!futuresDetailActive()&&selected===symbol&&companyView==='overview')detail();
   }
 }catch{}finally{
   if(historyPending){
     await historyPending;
     refreshFundCard(symbol);
     if(detailVisible()&&selected===symbol&&etfsOpen)detail();
   }
   if(fundProfilePending)await fundProfilePending;
   pending.delete(symbol);scheduleQuotes();
 }
}
function cardContents(markup){
 const template=document.createElement('template');template.innerHTML=markup;
 return template.content.querySelector('.open').innerHTML;
}
let quoteTimer;
function scheduleQuotes(){
 clearTimeout(quoteTimer);
 quoteTimer=setTimeout(()=>{
   if(!data?.api||document.hidden||allQuotesRefreshing)return;
   const symbols=visibleSymbols();
   if(futuresOpen)for(const root of Object.keys(futureNames))symbols.add('/'+root);
   hydrateSchwabCards(symbols);
   refreshSchwabCards(symbols);
   for(const symbol of symbols){
     if(pending.size>=4)break;
     if(!pending.has(symbol)&&Date.now()-(attempts.get(symbol)||0)>=refreshMs)refreshQuote(symbol);
   }
 },100);
}
$('listPane').querySelector('.scroll').addEventListener('scroll',scheduleQuotes,{passive:true});
document.addEventListener('visibilitychange',()=>{
 if(!document.hidden){serverQuoteChecks.clear();for(const entry of schwabCardPrices.values())entry.checked=0;}
 scheduleQuotes();
});
window.addEventListener('pageshow',()=>{serverQuoteChecks.clear();scheduleQuotes();});
window.addEventListener('resize',scheduleQuotes);
setInterval(scheduleQuotes,10000);
function fundRows(sector){
 return Object.entries(data.funds||{}).filter(([,fund])=>sector==='All sectors'||fund.sector===sector)
   .map(([symbol,fund])=>({symbol,sector:fund.sector})).sort((a,b)=>a.symbol.localeCompare(b.symbol,'en'));
}
function refreshListControls(){
 const sector=$('sector'), prior=sector.value;
 const entries=Object.values(etfsOpen?data.funds||{}:data.stocks);
 const values=[...new Set(entries.map(d=>d.displaySector||d.sector))].sort();
 const key=String(etfsOpen)+'|'+watch+'|'+values.join('|');
 if(sector.dataset.scope!==key){
   sector.replaceChildren(new Option(etfsOpen?'All categories':'All sectors','All sectors'),...values.map(s=>new Option(s,s)));
   if(!etfsOpen&&!watch)sector.add(new Option('All sectors · Heatmap','@heat'),1);
   if(values.includes(prior)||(!etfsOpen&&!watch&&prior==='@heat'))sector.value=prior;
   sector.dataset.scope=key;
 }
 sector.setAttribute('aria-label',etfsOpen?'ETF category':'Sector');
 $('search').setAttribute('aria-label',etfsOpen?'Search ETFs':watch?'Search watchlist':'Search stocks');
 $('search').placeholder=etfsOpen?'Search ETFs, e.g. SPY':watch?'Search your watchlist':'Search stocks, e.g. MSFT';
 const order=$('ordering');
 if(etfsOpen&&fieldFor(order.value).stockOnly)order.value='score';
 for(const option of order.options)option.hidden=Boolean(etfsOpen&&fieldFor(option.value).stockOnly);
 order.options[0].textContent=etfsOpen?'Ticker · A–Z':'Model score';
}
function fundFacts(fund){
 const assets=Number.isFinite(fund.assets)?'<span class="cap-chip">Fund assets <b>'+money(fund.assets,fund.fromCatalog?'':(fund.settled?.currency||'USD'),2,true)+'</b></span>':'';
 const family=fund.family?'<span class="cap-chip">Fund family <b>'+esc(fund.family)+'</b></span>':'';
 const exposure=fund.topSector?'<span class="cap-chip">Top sector <b>'+esc(fund.topSector[0])+' · '+yieldPercent(fund.topSector[1])+'</b></span>':'';
 return '<span class="card-facts">'+assets+exposure+family+'</span>';
}
function fundCard(symbol, fund, expanded){
 return '<div class="card '+(symbol===selected?'active':'')+'"><button class="open" data-open="'+esc(symbol)+'"><span class="row"><span class="rank">ETF</span><span><span class="company">'+esc(name(symbol))+'</span><br><span class="ticker">'+esc(symbol)+' · '+esc([fund.sector,fund.exchange].filter(Boolean).join(' · '))+'</span></span></span><span data-quote="'+esc(symbol)+'">'+stockQuoteLine(symbol)+'</span><span data-fund-facts="'+esc(symbol)+'">'+fundFacts(fund)+'</span></button><div data-weekly-ranges="'+esc(symbol)+'">'+rollingRanges(fund,quotes.get(symbol)?.value,expanded)+'</div>'+save(symbol)+'</div>';
}
function update(){
 if(!data)return;
 syncNavGroups();
 if((etfsOpen||watch)&&!catalogReady&&!catalogRequest&&!catalogError)loadEtfCatalog();
 renderWatchTotals();
 scheduleQuotes();scheduleSignalScan();fxPanel.hidden=!fxOpen;settingsPanel.hidden=!settingsOpen;
 sectorPanel.hidden=!sectorsOpen;
 document.body.classList.toggle('changes-view',sectorsOpen||changesOpen||fxOpen||(settingsOpen&&!gradeHistoryStock));
 futuresPanel.hidden=!futuresOpen;
 $('modes').style.display=(sectorsOpen||futuresOpen||fxOpen||settingsOpen)?'none':'';
 historyPanel.hidden=!changesOpen;
 controls.style.display=(sectorsOpen||changesOpen||futuresOpen||fxOpen||settingsOpen)?'none':'';
 $('search').closest('.filters').style.display=(sectorsOpen||changesOpen||futuresOpen||fxOpen||settingsOpen)?'none':'';
 $('cards').hidden=sectorsOpen||changesOpen||futuresOpen||fxOpen||settingsOpen;
 if(sectorsOpen){
   $('more').hidden=true;
   document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav==='sectors'?'page':'false'));
   showSectorPerformance();return;
 }
 if(settingsOpen){openMonitor();if(gradeHistoryStock)detail();return}
 if(fxOpen){document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav==='fx'?'page':'false'));enterFx();return}
 if(futuresOpen){showFutures();return}
 if(changesOpen){
   document.querySelector('[data-etfs]').setAttribute('aria-pressed','false');
   $('heading').textContent='Ranking changes';
   $('stamp').textContent='MarketScope · '+modelNames[mode];
   document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.mode)===mode));
   document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav==='changes'?'page':'false'));
   renderHistory();return;
 }
 refreshListControls();
 $('figFilterLabel').hidden=etfsOpen;
 $('technicalFilterLabel').hidden=etfsOpen;
 entryFilter.hidden=etfsOpen;
 $('more').textContent=etfsOpen?'Show more ETFs':'Show more stocks';
 const query=$('search').value.trim().toLowerCase(),sector=$('sector').value;
 const sort=$('ordering').value;
 const heat=sector==='@heat'&&!etfsOpen&&!watch;
 heatTools.hidden=!heat;
 $('ordering').parentElement.style.display=heat?'none':'';
 const rows=etfsOpen?fundRows(sector):modelRows(data.groups[mode],data.stocks,heat?'All sectors':sector);
 let pool=rows;
 if(watch){
   const included=new Set(rows.map(row=>row.symbol));
   const extra=[...saved].filter(s=>data.stocks[s]&&!included.has(s)&&(sector==='All sectors'||(data.stocks[s].displaySector||data.stocks[s].sector)===sector)).map(s=>({symbol:s,sector:data.stocks[s].sector,driver:'Outside this model selection.'}));
   pool=rows.filter(row=>saved.has(row.symbol));
   if(!etfsOpen)pool=pool.concat(extra);

 }
 if(sort!=='score')pool=sortRows(pool,{...data.stocks,...data.funds},sort);
 visible=pool.filter(r=>!query||(r.symbol+' '+name(r.symbol)+(etfsOpen?' '+(data.funds[r.symbol]?.exchange||''):'')).toLowerCase().includes(query));
 if(entryFilterEnabled())visible=visible.filter(row=>entryResult(row.symbol).state===$('entryStatus').value);
 if(!etfsOpen&&$('figFilter').value!=='all')visible=visible.filter(row=>figFilterMatches(row.symbol,$('figFilter').value));
 if(technicalFilterEnabled())visible=visible.filter(row=>technicalGradeMatches(technicalScore(scoreReadings(row.symbol)),$('technicalFilter').value));
 controls.querySelector('summary').textContent=etfsOpen?'About ETF data':'How stocks are ranked';
 $('rankGuide').textContent=etfsOpen?'ETF listings are quoted in U.S. dollars and grouped by fund category. The 10-year return sort uses the annualized return shown on the card. ETF prices, historical returns and available fund data are sourced from Yahoo Finance. Distribution yield uses the reported yield when available, with trailing distributions divided by snapshot price as a fallback. Missing values appear last.':criteria[mode]+' '+ 'All tracked sector stocks are included. '+'Each badge shows the selected model’s score rank within the selected sector scope. Sorting, searching and opening the watchlist preserve that rank. Technical grade filtering and sorting use the score displayed on each stock card for your selected timeframes. Daily return sorts the dated MarketScope snapshot’s one-day total return, highest or lowest first. Target-based sorting uses the dated snapshot price for consistent whole-universe ranking; card target comparisons use the displayed quote. The 10-year return sort uses the annualized return shown on the card. Dividend yield uses trailing 12-month cash distributions divided by the snapshot price. Dividend ex-date sorts use the next announced ex-date or the latest reported ex-date. Equal values are ordered by ticker. Missing values appear last.';
 if(!visible.some(r=>r.symbol===selected))selected=visible[0]?.symbol||'';
 $('heading').textContent=watch?(etfsOpen?'ETF Watchlist':'Watchlist'):(etfsOpen?'ETFs':'Top Stocks Today');
 $('stamp').textContent=etfsOpen?
   (catalogReady?new Intl.NumberFormat(rankfolioLocale).format(Object.keys(data.funds).length)+' USD ETFs · Yahoo Finance':
    catalogError?'ETF catalog unavailable. Refresh to retry.':'Loading the Yahoo Finance ETF catalog…'):
   'MarketScope · '+rankingDate(data.dates[mode]);
 document.querySelector('[data-etfs]').setAttribute('aria-pressed',etfsOpen);
 document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',!etfsOpen&&Number(b.dataset.mode)===mode));
 document.querySelectorAll('[data-nav]').forEach(b=>b.setAttribute('aria-current',b.dataset.nav===(watch?(etfsOpen?'etf-watch':'watch'):'top')?'page':'false'));
 const expandedRanges=new Set([...$('cards').querySelectorAll('[data-weekly-ranges] details[open]')].map(el=>el.parentElement.dataset.weeklyRanges));
 const showAll=!etfsOpen&&!watch&&sector!=='All sectors';
 $('cards').innerHTML=heat&&visible.length?rfHeat(visible):visible.slice(0,showAll?visible.length:limit).map(r=>{
 const s=r.symbol,d=instrument(s);
 const expanded=expandedRanges.has(s);
 if(d.kind==='ETF')return fundCard(s,d,expanded);
 return '<div class="card '+(s===selected?'active':'')+'"><div class="stockCardHeading"><button class="stockHeadingLink" data-open="'+esc(s)+'"><span class="rank" title="'+modelNames[mode]+' model rank">'+(r.rank?'#'+r.rank:'—')+'</span>'+logo(s)+'<span class="company">'+esc(name(s))+'</span></button><div class="stockTickerLine"><button class="ticker stockTickerLink" data-open="'+esc(s)+'">'+esc(s)+'</button>'+entryBadge(s)+'<span class="ticker">'+esc(r.sector)+'</span></div><span data-signal="'+esc(s)+'">'+cardSignal(signalCache.get(s)?.value,s)+'</span></div><button class="open stockQuoteButton" aria-label="Open '+esc(name(s))+' overview" data-open="'+esc(s)+'"><span data-quote="'+esc(s)+'">'+stockQuoteLine(s)+'</span></button><div data-weekly-ranges="'+esc(s)+'">'+rollingRanges(d,quotes.get(s)?.value,expanded)+'</div><div class="cardResearch"><span data-scorecard="'+esc(s)+'">'+scoreBox(s)+'</span><span data-fig-card="'+esc(s)+'">'+figBadge(s)+'</span><span class="card-facts">'+analystBadge(d)+'<span class="cap-chip">Market cap <b>'+esc(d.cap>0?compactDollars.format(d.cap):'—')+'</b></span></span>'+'<div data-target-reference="'+esc(s)+'">'+targetReferenceMarkup(s)+'</div><span class="driver"><b>Ranking driver</b> · '+esc(driver(r))+'</span></div>'+strategyBoxes(s)+save(s)+'</div>'
 }).join('')||'<p class="empty">'+(etfsOpen?(watch?'Save an ETF with its bookmark to see it here, or clear your filters.':'No ETFs match these filters.'):watch&&![...saved].some(s=>data.stocks[s]||s.startsWith('/'))?'Save a stock or futures contract with its bookmark to see it here.':entryFilterEnabled()&&!technicalFilterEnabled()&&$('figFilter').value==='all'?entryResultNote():!rows.length?'No completed MarketScope run is available for this ranking.':'No stocks match these filters.')+'</p>';
 if(watch&&!etfsOpen&&!entryFilterEnabled()&&!technicalFilterEnabled()&&$('figFilter').value==='all'){
   const roots=Object.keys(futureNames).filter(root=>saved.has('/'+root)&&sector==='All sectors'&&('/'+root+' '+futureNames[root]).toLowerCase().includes(query));
   if(roots.length){
     if(!visible.length){$('cards').innerHTML='';watchFuture=true}
     if(watchFuture&&!roots.includes(futureRoot))futureRoot=roots[0];
     $('cards').insertAdjacentHTML('beforeend',roots.map(futureCard).join(''));
   }else watchFuture=false;
 }
 $('more').hidden=showAll||visible.length<=limit;
 detail();
}
const chartRanges={'1D':'Day','5D':'5 days','1W':'Week','1M':'Month','YTD':'YTD','1Y':'Year','5Y':'5 years','10Y':'10 years'};
const chartCache=new Map(), chartRequests=new Set();
let activeRange='1D';
function performanceTone(value){
 return Number.isFinite(value)&&value!==0?(value>0?'gain':'loss'):'flat';
}
function displayedSource(source){
 return String(source||'').replace(/\b(?:yahoo(?:!|\s+finance)?|yfinance)\b!?/gi,'').replace(/^[\s·:—–-]+|[\s·:—–-]+$/g,'').trim();
}
function analystBadge(stock){
 const ratings={'strong buy':['Strong Buy','strong-buy'],'buy':['Buy','buy'],'hold':['Hold / Neutral','hold'],'neutral':['Neutral','hold'],'sell':['Sell','sell'],'strong sell':['Strong Sell','strong-sell']};
 const [label,tone]=ratings[String(stock.rating||'').trim().toLowerCase()]||['Not Rated','unrated'];
 return '<span class="analyst '+tone+'" title="'+esc([displayedSource(stock.ratingSource),stock.ratingDate].filter(Boolean).join(' · '))+'">Analyst · '+label+'</span>';
}
const compactDollars=rankfolioFormatter(Intl.NumberFormat,{style:'currency',currency:'USD',notation:'compact',maximumFractionDigits:2});
function targetTiles(stock,referencePrice){
 const {price,low,average,high,upside,difference}=targetMetrics(stock,referencePrice);
 const box=(label,value,tone='flat')=>'<span class="card-stat '+tone+'"><small>'+label+'</small><strong>'+esc(value)+'</strong></span>';
 const targetBox=(label,value)=>box(label,value>0?money(value):'—',performanceTone(value>0&&price>0?value-price:null));
 const spread=difference===null?'—':(difference>0?'+':'')+money(difference);
 return '<span class="target-grid" title="'+esc([displayedSource(stock.targetSource),stock.targetDate].filter(Boolean).join(' · '))+'">'+
   targetBox('Low target',low)+targetBox('Average target',average)+targetBox('High target',high)+
   box('Avg. target upside',pct(upside),performanceTone(upside))+box('Price − low target',spread,performanceTone(difference))+'</span>';
}
function targetReferenceMarkup(symbol){
 const {price,currency,stamp}=stockPriceReference(symbol);
 const label=price===null?'Target reference unavailable · '+stamp:'Targets use '+money(price,currency)+' · '+stamp;
 return targetTiles(instrument(symbol),price)+'<p class="small">'+esc(label)+'</p>';
}
function refreshTargetReference(symbol){
 if(!data.stocks[symbol])return;
 for(const node of document.querySelectorAll('[data-target-reference="'+symbol+'"]'))node.innerHTML=targetReferenceMarkup(symbol);
}
function financialTiles(stock,future=false){
 const metric=(label,value,tone)=>'<div class="metric '+tone+'"><small>'+label+'</small><strong>'+value+'</strong></div>';
 const cap=stock.cap?new Intl.NumberFormat(rankfolioLocale,{style:'currency',currency:'USD',notation:'compact'}).format(stock.cap):'—';
 return '<div class="financial-grid">'+(future||stock.kind==='ETF'?'':metric('Market cap',cap,'size'))+['1M','3M','6M','YTD'].map((period,i)=>{
   const value=stock.returns?.[i];
   return metric(period+(future?' price change':' return'),pct(value),performanceTone(value));
 }).join('')+'</div>';
}
function calendarPeriods(record,endYear,verified){
 const periods={};
 const closes=new Map();
 const fmt=new Intl.DateTimeFormat('en-CA',{timeZone:record?.tz||'UTC',year:'numeric',month:'2-digit'});
 const series=record?.series;
 for(const point of series?.['20Y']||series?.['10Y']||[])closes.set(fmt.format(point[0]*1000),point);
 for(let year=endYear;year>endYear-20;year--){
   const prior=closes.get((year-1)+'-12'), last=closes.get(year+'-12');
   const points=Array.from(closes.entries()).filter(([month])=>month.startsWith(year+'-')).map(([,point])=>point);
   if(prior&&points.length)points.unshift(prior);
   const change=verified ? verified[year] : prior?.[1]>0&&last?.[1]>0?(last[1]/prior[1]-1)*100:null;
   periods[year]={points,base:prior?.[1],basis:'prior year-end close',change};
 }
 return periods;
}
function calendarControls(periods,active,attribute,open,label){
 return '<details class="calendarReturns"'+(open?' open':'')+'><summary>'+label+'</summary><div class="ranges">'+
   Object.keys(periods).reverse().map(year=>{
     const {change,points}=periods[year];
     return '<button '+attribute+'="'+year+'" class="'+performanceTone(change)+'" aria-pressed="'+(active===year)+'"'+
       (!Number.isFinite(change)&&!points.length?' disabled':'')+'>'+year+'<b>'+pct(change)+'</b></button>';
   }).join('')+'</div></details>';
}
const isCalendarYear=range=>/^\d{4}$/.test(range);
function chartPeriod(range,record,liveQuote,settled){
 const daily=record?.series?.['1Y']||[];
 const zone=record?.tz||settled.tz;
 const day=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'});
 const dateOf=p=>day.format(p[0]*1000);
 let points=record?.series?.[range]||[], base=null, basis='first chart price';
 if(range==='YTD'&&daily.length){
   const year=dateOf(daily.at(-1)).slice(0,4);
   points=daily.filter(p=>dateOf(p).startsWith(year));
   const prior=(record.series['10Y']||[]).filter(p=>dateOf(p).slice(0,7)===String(Number(year)-1)+'-12').at(-1);
   if(prior){base=prior[1];basis='prior year-end close'}
 }
 if(range==='1D'){
   const live=liveQuote?.points||[];
   if(live.length&&live.at(-1)[0]>=(points.at(-1)?.[0]||0))points=live;
   if(points.length){
     const date=record?.sessionDate||dateOf(points.at(-1));
     if(liveQuote?.trade===date&&liveQuote.prev>0)base=liveQuote.prev;
     else if(settled.trade===date)base=settled.prev;
     else if(settled.trade<date)base=settled.close;
     if(base>0)basis='previous close';
   }
 }
 return {points,base:base||points[0]?.[1],basis};
}
const priceFrames=['5M','15M','30M','1H','4H','1D','1W','1M'];
const rangeFrames={'1D':'5M','5D':'15M','1W':'30M','1M':'1H','YTD':'1D','1Y':'1D','5Y':'1W','10Y':'1M','20Y':'1M'};
let selectedPriceFrame='', priceChartStyle='line';
try{if(localStorage.getItem('rf-price-chart')==='candles')priceChartStyle='candles'}catch{}
const candleCache=new Map();
function chartControls(host,frame,onFrame,redraw){
 const controls=document.createElement('div');
 controls.className='priceChartControls';
 const buttons=(values,selected,label)=>'<div class="priceChartOptions" role="group" aria-label="'+label+'">'+
   values.map(([value,text])=>'<button type="button" data-chart-option="'+value+'" aria-pressed="'+(selected===value)+'">'+text+'</button>').join('')+'</div>';
 controls.innerHTML=buttons([['line','Line'],['candles','Candlesticks']],priceChartStyle,'Chart style')+
   buttons(priceFrames.map(value=>[value,value]),frame,'Chart timeframe');
 controls.onclick=event=>{
   const option=event.target.closest('[data-chart-option]')?.dataset.chartOption;
   if(!option)return;
   if(priceFrames.includes(option))onFrame(option);
   else {
     priceChartStyle=option;
     try{localStorage.setItem('rf-price-chart',option)}catch{}
   }
   redraw();
   host.querySelector('[data-chart-option="'+option+'"]')?.focus({preventScroll:true});
 };
 host.append(controls);
}
function loadCandles(symbol,frame){
 const key=(historyEligible(symbol)?'schwab/'+schwabCardSession.split('.')[0]+'/':'legacy/')+frame+'/'+symbol;
 const cached=candleCache.get(key);
 if(cached&&Date.now()-cached.at<75000)return cached.request;
 if(candleCache.size>=80)candleCache.delete(candleCache.keys().next().value);
 const legacy=()=>fetch(data.api+'/candles/'+frame+'/'+encodeURIComponent(symbol),{signal:AbortSignal.timeout(16000)})
   .then(response=>{if(!response.ok)throw Error();return response.json()}).then(r=>({...r,source:'Legacy history · Schwab unavailable or unsupported'}));
 const request=(historyEligible(symbol)?researchRequest({action:'chart',symbol,frame}).catch(legacy):legacy())
   .catch(error=>{if(candleCache.get(key)?.request===request)candleCache.delete(key);throw error});
 candleCache.set(key,{at:Date.now(),request});
 return request;
}
function candleShapes(bars,x,y,width){
 return bars.map(([,open,high,low,close],i)=>{
   const middle=x(i),top=Math.min(y(open),y(close));
   return '<g class="priceCandle '+(close>=open?'bullish':'bearish')+'"><line x1="'+middle+'" x2="'+middle+
     '" y1="'+y(high)+'" y2="'+y(low)+'"/><rect x="'+(middle-width/2)+'" y="'+top+'" width="'+width+
     '" height="'+Math.max(1,Math.abs(y(open)-y(close)))+'"/></g>';
 }).join('');
}
function enablePriceChartZoom(svg,{left,right,width,height,points,graphics,onInspect,onWindow}){
 const namespace='http://www.w3.org/2000/svg';
 const clipped=document.createElementNS(namespace,'svg');
 const layer=document.createElementNS(namespace,'g');
 const plotWidth=right-left;
 clipped.setAttribute('x',left);
 clipped.setAttribute('width',plotWidth);
 clipped.setAttribute('height',height);
 clipped.setAttribute('viewBox',left+' 0 '+plotWidth+' '+height);
 clipped.setAttribute('class','priceZoomViewport');
 layer.setAttribute('class','priceZoomLayer');
 const elements=[...svg.querySelectorAll(graphics)];
 svg.insertBefore(clipped,elements[0]);
 clipped.append(layer);
 layer.append(...elements);
 svg.classList.add('pricePinch');
 const reset=document.createElement('button');
 reset.type='button';
 reset.className='priceZoomReset';
 reset.textContent=translateRankfolio('Reset zoom',rankfolioLocale);
 reset.hidden=true;
 svg.after(reset);
 const fingers=new Map();
 const maxZoom=Math.max(1,Math.min(16,points/3));
 let zoom=1, offset=0, gesture=null, pan=null, pinched=false;
 const position=event=>{
   const box=svg.getBoundingClientRect();
   return box.width?(event.clientX-box.left)*width/box.width:left;
 };
 const unproject=value=>(value-offset)/zoom;
 const pair=()=>{
   const [first,second]=fingers.values();
   return {distance:Math.hypot(first.clientX-second.clientX,first.clientY-second.clientY),center:(first.x+second.x)/2};
 };
 function apply(next,anchor,center){
   zoom=Math.min(maxZoom,Math.max(1,next));
   offset=Math.min(left-left*zoom,Math.max(right-right*zoom,center-anchor*zoom));
   layer.setAttribute('transform','translate('+offset+' 0) scale('+zoom+' 1)');
   reset.hidden=zoom<=1.001;
   onWindow(unproject(left),unproject(right));
   onInspect(unproject(Math.max(left,Math.min(right,center))));
 }
 function end(event){
   if(!fingers.delete(event.pointerId))return;
   if(fingers.size<2)gesture=null;
   if(!fingers.size){pinched=false;pan=null}
 }
 svg.onpointerdown=event=>{
   const x=position(event);
   svg.setPointerCapture(event.pointerId);
   if(event.pointerType!=='touch'){onInspect(unproject(x));return}
   fingers.set(event.pointerId,{x,clientX:event.clientX,clientY:event.clientY});
   if(fingers.size===2){
     const start=pair();
     gesture={distance:Math.max(1,start.distance),zoom,anchor:unproject(start.center)};
     pinched=true;
     pan=null;
   }
   if(!pinched){
     if(zoom>1.001)pan={anchor:unproject(x),startX:event.clientX,active:false};
     onInspect(unproject(x));
   }
 };
 svg.onpointermove=event=>{
   const x=position(event);
   if(fingers.has(event.pointerId)){
     fingers.set(event.pointerId,{x,clientX:event.clientX,clientY:event.clientY});
     if(gesture&&fingers.size===2){
       const next=pair();
       apply(gesture.zoom*next.distance/gesture.distance,gesture.anchor,next.center);
     }else if(pan){
       if(Math.abs(event.clientX-pan.startX)>=5)pan.active=true;
       if(pan.active)apply(zoom,pan.anchor,x);
     }else if(!pinched)onInspect(unproject(x));
   }else if(event.pointerType==='mouse'||svg.hasPointerCapture(event.pointerId))onInspect(unproject(x));
 };
 svg.onpointerup=end;
 svg.onpointercancel=end;
 svg.onlostpointercapture=end;
 reset.onclick=()=>apply(1,(left+right)/2,(left+right)/2);
 svg.addEventListener('keydown',event=>{
   if(!['+','=','-','0'].includes(event.key))return;
   event.preventDefault();
   const center=(left+right)/2;
   apply(event.key==='0'?1:zoom*(event.key==='-'?1/1.5:1.5),unproject(center),center);
 });
}

function renderIntervalChart(host,symbol,frame,{inverse=false,formatPrice,marks=[]}={}){
 const plot=document.createElement('div');
 plot.className='intervalPriceChart';
 plot.innerHTML='<p role="status">Loading chart…</p>';
 host.append(plot);
 const candles=priceChartStyle==='candles';
 loadCandles(symbol,frame).then(record=>{
   if(!plot.isConnected)return;
   const bars=(record.candles||[]).filter(bar=>bar.length===5&&bar.every(Number.isFinite)&&(!inverse||bar.slice(1).every(p=>p>0)))
     .map(([stamp,open,high,low,close])=>inverse?[stamp,1/open,1/low,1/high,1/close]:[stamp,open,high,low,close]);
   if(!bars.length)throw Error();
   const price=formatPrice||(n=>money(n,record.currency||'USD'));
   const intraday=priceFrames.indexOf(frame)<5;
   const format=new Intl.DateTimeFormat(rankfolioLocale,{timeZone:record.zone||'UTC',month:'short',
     ...(frame==='1M'?{year:'numeric'}:{day:'numeric'}),
     ...(intraday?{hour:'numeric',minute:'2-digit',timeZoneName:'short'}:{year:'numeric'})});
   const date=i=>format.format(bars[i][0]*1000);
   const values=bars.flatMap(bar=>candles?[bar[2],bar[3]]:[bar[4]]);
   const min=Math.min(...values),max=Math.max(...values);
   const spacing=238/bars.length,x=i=>52+spacing*(i+.5);
   const y=value=>max===min?60:108-94*(value-min)/(max-min);
   const grid=[0,.5,1].map(n=>'<path class="pricePlotGrid" d="M52 '+(14+94*n)+'h238"/><text x="0" y="'+(18+94*n)+
     '" font-size="8">'+esc(price(max-(max-min)*n))+'</text>').join('');
   const shape=candles?candleShapes(bars,x,y,Math.min(12,spacing*.69)):
     '<polyline class="pricePlotLine" points="'+bars.map((bar,i)=>x(i)+','+y(bar[4])).join(' ')+'"/>';
   const arrows=marks.map(mark=>{
     const i=bars.findIndex((bar,index)=>bar[0]<mark.time&&(bars[index+1]?.[0]===mark.time));
     if(i<0)return '';
     return '<path class="intervalSignal '+(mark.side==='BUY'?'buy':'sell')+'" transform="translate('+x(i)+' '+y(bars[i][4])+') scale(1 '+
       (mark.side==='BUY'?1:-1)+')" d="M0 0l-4 6h3v5h2V6h3z"><title>'+esc(mark.side+' · '+mark.indicators.join(' + '))+'</title></path>';
   }).join('');
   plot.innerHTML='<p class="chartnote">'+esc(record.source||'Historical data')+(record.stale?' · Archived, not refreshed':'')+'</p><output class="readout"></output><svg class="chart scrub" role="slider" tabindex="0" aria-label="Explore historical prices" aria-valuemin="1" aria-valuemax="'+bars.length+
     '" viewBox="0 0 300 118" preserveAspectRatio="none">'+grid+shape+arrows+
     '<line class="cross pricePlotCursor" y1="10" y2="110"/><circle class="pricePlotPointer" r="2.5"/></svg>'+
     '<div class="axis"><span>'+esc(date(0))+'</span><span>'+esc(date(bars.length-1))+'</span></div>';
   const svg=plot.querySelector('svg'),cursor=svg.querySelector('.cross'),dot=svg.querySelector('circle');
   let index=bars.length-1;
   function select(i){
     index=Math.min(bars.length-1,Math.max(0,i));
     const [,open,high,low,close]=bars[index];
     const desc=date(index)+' · '+price(close);
     const range='Open '+price(open)+' · High '+price(high)+' · Low '+price(low)+' · Close '+price(close);
     plot.querySelector('output').innerHTML='<span>'+esc(desc)+'</span>'+(candles?'<small>'+esc(range)+'</small>':'');
     cursor.setAttribute('x1',x(index));cursor.setAttribute('x2',x(index));
     dot.setAttribute('cx',x(index));dot.setAttribute('cy',y(close));
     svg.setAttribute('aria-valuenow',index+1);svg.setAttribute('aria-valuetext',candles?desc+' · '+range:desc);
   }
   const axis=plot.querySelector('.axis').children;
   const barIndex=x=>Math.min(bars.length-1,Math.max(0,Math.floor((x-52)/spacing)));
   enablePriceChartZoom(svg,{left:52,right:290,width:300,height:118,points:bars.length,
     graphics:'.priceCandle,.pricePlotLine,.intervalSignal,.cross,circle',
     onInspect:x=>select(barIndex(x)),
     onWindow:(start,end)=>{axis[0].textContent=date(barIndex(start));axis[1].textContent=date(barIndex(end))}
   });
   svg.onkeydown=event=>{
     const keys={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:bars.length-1};
     if(Object.hasOwn(keys,event.key)){event.preventDefault();select(keys[event.key])}
   };
   select(index);
 }).catch(()=>{if(plot.isConnected)plot.innerHTML='<p role="status">Chart history unavailable for this timeframe.</p>'});
}
function setRankfolioTheme(theme){
 document.documentElement.dataset.theme=theme==='dark'?'dark':'light';
 document.querySelector('meta[name="theme-color"]')?.setAttribute('content',theme==='dark'?'#121923':'#ffffff');
 try{localStorage.setItem('rf-theme',document.documentElement.dataset.theme)}catch{}
}
document.addEventListener('change',event=>{
 if(event.target.id==='rankfolioTheme')setRankfolioTheme(event.target.value);
});

function renderPriceChart(symbol, quoteData){
 const host=$('priceChart');
 if(!host)return;
 const privateRecord=historyEligible(symbol)?rfPrivateHistory.get(symbol)?.value:null;
 const record=privateRecord||chartCache.get(symbol);
 const root=symbol.endsWith('=F')?symbol.slice(0,-2):null;
 const settled=root?data.futures[root].history:instrument(symbol).settled;
 const ranges=root?chartRanges:{...chartRanges,'20Y':'20 years'};
 const asset=root?data.futures[root].history:instrument(symbol);
 const years=calendarPeriods(record,asset.cagrYear||data.cagrYear,asset.annualReturns);
 const calendarOpen=host.querySelector('.calendarReturns')?.open||isCalendarYear(activeRange);
 if(!(activeRange in ranges)&&!(activeRange in years))activeRange='1D';
 const periods=Object.fromEntries(Object.keys(ranges).map(id=>[id,chartPeriod(id,record,privateRecord?null:quoteData,settled)]));
 const {points,base,basis}=years[activeRange]||periods[activeRange];
 host.innerHTML='<div class="ranges" aria-label="Price chart period">'+Object.entries(ranges).map(([id,label])=>{
   const period=periods[id],last=period.points.at(-1)?.[1];
   const change=period.base>0?(last/period.base-1)*100:null;
   return '<button data-period="'+id+'" class="'+performanceTone(change)+'" aria-pressed="'+(id===activeRange)+'">'+label+'<b>'+pct(change)+'</b></button>';
 }).join('')+'</div>'+calendarControls(years,activeRange,'data-period',calendarOpen,root?'Calendar-year price changes':'Calendar-year total returns');
 const frame=selectedPriceFrame||(priceChartStyle==='candles'?(rangeFrames[activeRange]||'1D'):'');
 chartControls(host,frame,next=>{selectedPriceFrame=next},()=>renderPriceChart(symbol,quoteData));
 if(frame){
   renderIntervalChart(host,symbol,frame,root?{formatPrice:pointPrice}:{});
   return;
 }
 if(historyEligible(symbol))loadPrivateSeries(symbol);
 host.insertAdjacentHTML('beforeend','<p class="chartnote">'+esc(privateRecord?privateRecord.source+(privateRecord.stale?' · Archived, not refreshed':''):rfHistoryLoads.has(symbol)?'Legacy history · Loading Schwab archive':'Legacy history · Schwab unavailable or unsupported')+'</p>');
 if(!points.length){
   host.insertAdjacentHTML('beforeend',record===null?'<button data-chart-retry>Retry price history</button>':record?'<p class="chartnote">Price history unavailable for this period.</p>':'<p class="chartnote">Loading price history…</p>');
 }
 if(!chartCache.has(symbol)&&!chartRequests.has(symbol)){
   chartRequests.add(symbol);
   const dynamic=instrument(symbol)?.fromCatalog;
   const request=dynamic?loadFundHistory(symbol):fetch('charts/'+encodeURIComponent(symbol)+'.json').then(r=>{if(!r.ok)throw Error();return r.json()}).then(value=>chartCache.set(symbol,value)).catch(()=>chartCache.set(symbol,null));
   request.finally(()=>{
     chartRequests.delete(symbol);
     if(currentChartSymbol()===symbol){
       if(dynamic&&detailVisible()){refreshFundCard(symbol);detail()}
       else renderPriceChart(symbol,quotes.get(symbol)?.value);
     }
   });
 }
 if(!points.length)return;
 if(isCalendarYear(activeRange)&&!root)host.insertAdjacentHTML('beforeend','<p class="chartnote">Price chart for '+activeRange+' · annual total return includes distributions.</p>');
 const currency=record?.currency||settled.currency;
 const format=new Intl.DateTimeFormat('en-US',{timeZone:record?.tz||settled.tz,month:'short',year:'numeric',...((activeRange==='20Y'&&!record?.longRangeDaily)||isCalendarYear(activeRange)?{}:{day:'numeric'}),...(['1D','5D'].includes(activeRange)?{hour:'numeric',minute:'2-digit',timeZoneName:'short'}:{})});
 if(activeRange==='20Y')host.insertAdjacentHTML('beforeend','<p class="chartnote">'+
   (record?.longRangeDaily?'Daily closes · available listing history':'Monthly closes · up to 20 years of available history')+'</p>');
 const priceLabel=root?pointPrice:n=>money(n,currency);
 const label=i=>format.format(points[i][0]*1000);
 const values=points.map(p=>p[1]), low=Math.min(...values), high=Math.max(...values);
 const start=points[0][0], span=Math.max(1,points.at(-1)[0]-start);
 const positions=points.map((point,i)=>45+250*(activeRange==='20Y'?(point[0]-start)/span:i/Math.max(1,points.length-1)));
 const x=i=>positions[i];
 const y=v=>high===low?60:108-94*(v-low)/(high-low);
 const path=points.map((p,i)=>x(i).toFixed(2)+','+y(p[1]).toFixed(2)).join(' ');
 const grid=[0,.5,1].map(n=>'<path d="M45 '+(14+94*n)+'h250" stroke="#dce5e6"/><text x="0" y="'+(18+94*n)+'" font-size="8">'+(high-(high-low)*n).toFixed(2)+'</text>').join('');
 host.insertAdjacentHTML('beforeend','<output class="readout"></output><svg class="chart scrub" tabindex="0" role="slider" aria-label="Explore historical prices" aria-valuemin="1" aria-valuemax="'+points.length+'" viewBox="0 0 300 118" preserveAspectRatio="none">'+grid+'<polyline fill="none" stroke="#088674" stroke-width="2" points="'+path+'"/><line class="cross" y1="10" y2="110" stroke="#497d77" stroke-dasharray="3 2"/><circle r="3.5" fill="#007b68"/></svg><div class="axis"><span>'+label(0)+'</span><span>'+label(points.length-1)+'</span></div>');
 const svg=host.querySelector('svg'), marker=svg.querySelector('circle'), line=svg.querySelector('.cross');
 let index=points.length-1;
 function select(i){
   index=Math.min(points.length-1,Math.max(0,i));
   const px=x(index),description=label(index)+' · '+priceLabel(points[index][1]);
   marker.setAttribute('cx',px);marker.setAttribute('cy',y(points[index][1]));
   line.setAttribute('x1',px);line.setAttribute('x2',px);
   const delta=points[index][1]-base,percent=100*delta/base;
   const tone=performanceTone(delta);
   const movement=base>0?(delta>0?'+':'')+priceLabel(delta)+' ('+pct(percent)+')'+(root?' · '+money(delta*multipliers[root])+' per long contract':' per share'):'';

   const readout=host.querySelector('output');
   readout.innerHTML='<span>'+esc(description)+'</span>'+(movement?'<strong class="'+tone+'">'+esc(movement)+'</strong><small>From '+basis+' · '+esc(priceLabel(base))+'</small>':'');
   svg.dataset.tone=tone;
   marker.setAttribute('fill',tone==='gain'?'#08704c':tone==='loss'?'#aa343d':'#536472');
   svg.querySelector('polyline').setAttribute('stroke',marker.getAttribute('fill'));
   svg.setAttribute('aria-valuenow',index+1);svg.setAttribute('aria-valuetext',description+' · '+movement);
 }
 const axis=host.querySelector('.axis').children;
 const nearestAt=target=>positions.reduce((nearest,px,i)=>
   Math.abs(px-target)<Math.abs(x(nearest)-target)?i:nearest,0);
 enablePriceChartZoom(svg,{left:45,right:295,width:300,height:118,points:points.length,
   graphics:'polyline,.cross,circle',
   onInspect:target=>select(nearestAt(target)),
   onWindow:(start,end)=>{axis[0].textContent=label(nearestAt(start));axis[1].textContent=label(nearestAt(end))}
 });
 svg.onkeydown=e=>{if(['ArrowRight','ArrowLeft','Home','End'].includes(e.key)){e.preventDefault();select(e.key==='Home'?0:e.key==='End'?points.length-1:index+(e.key==='ArrowRight'?1:-1))}};
 select(index);
}
const fmtTime=t=>new Date(t*1000).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'America/New_York'});
let detailSymbol='', companyView='overview';
function earningsCard(earnings={}){
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const current=earnings.date && earnings.date>=today;
 const label=current?rankingDate(earnings.date):'Date unavailable';
 const source=current?'<a href="'+esc(earnings.source)+'" target="_blank" rel="noopener">'+esc(earnings.provider||'MarketBeat')+' ↗</a>':'';
 return '<section class="earningsCard"><div><small>Next earnings date</small><strong>'+esc(label)+'</strong></div><div>'+(current?'<b>'+esc(earnings.status)+'</b>':'')+source+'</div></section>';
}
function drawdownSummary(drawdown){
 const trough=drawdown?.trough;
 const date=trough?.length===7
   ? new Intl.DateTimeFormat('en-US',{month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(trough+'-01'))
   : trough?.length===4?trough:trough?rankingDate(trough):null;
 const note=drawdown?.value===0?'No decline recorded':'Date unavailable';
 const dateBox=date?'<small>Trough<strong>'+esc(date)+'</strong></small>':'<small>'+note+'</small>';
 return '<p class="drawdownSummary"><span><b>Historical drawdown</b> · '+pct(drawdown?.value)+'</span>'+dateBox+'</p>';
}
function renderHoldingsTable(target,rows,count,date){
 target.innerHTML='<p class="small" data-holdings-count aria-live="polite"></p><table><thead><tr><th scope="col">Ticker</th><th scope="col">Holding</th><th scope="col">Weight</th></tr></thead><tbody></tbody></table><button class="holdingsMore">Show more holdings</button>';
 const more=target.querySelector('.holdingsMore'), body=target.querySelector('tbody'), status=target.querySelector('[data-holdings-count]');
 let shown=0;
 function showHoldings(){
   const end=Math.min(shown+100,rows.length);
   body.insertAdjacentHTML('beforeend',rows.slice(shown,end).map(([ticker,name,weight])=>'<tr><td>'+esc(ticker||'—')+'</td><td>'+esc(name)+'</td><td>'+yieldPercent(weight)+'</td></tr>').join(''));
   shown=end;
   const total=Math.max(rows.length,count||0);
   status.textContent=(total>shown?'Showing '+shown+' of '+total+' holdings':shown+' published holdings')+(date?' · '+rankingDate(date):'');
   more.hidden=shown>=rows.length;
 }
 more.addEventListener('click',showHoldings);
 showHoldings();
}
const holdingSnapshots=new Map();
function loadFundHoldings(symbol){
 if(holdingSnapshots.has(symbol))return holdingSnapshots.get(symbol);
 const dynamic=data.funds[symbol]?.fromCatalog;
 const endpoint=dynamic?data.api+'/etf/'+encodeURIComponent(symbol)+'/holdings':'funds/'+encodeURIComponent(symbol)+'.json';
 const request=fetch(endpoint,{signal:AbortSignal.timeout(45000)}).then(r=>{
   if(!r.ok)throw Error();
   return r.json();
 }).then(info=>{
   const fund=data.funds[symbol], profile=info?.yahoo;
   if(fund?.fromCatalog&&profile){
     if(profile.family)fund.family=profile.family;
     if(profile.category)fund.sector=profile.category;
     if(Number.isFinite(profile.assets))fund.assets=profile.assets;
     if(Number.isFinite(profile.dividendYield)){
       fund.dividendYield=profile.dividendYield;fund.yieldSource='Yahoo Finance';
     }
     if(profile.sectors?.length)fund.topSector=profile.sectors.reduce((a,b)=>b[1]>a[1]?b:a);
     refreshFundCard(symbol);
     if(selected===symbol&&etfsOpen){
       const facts=$('detail').querySelector('[data-fund-header]');
       if(facts)facts.innerHTML=fundFacts(fund)+dividendCard(fund,true);
       const ticker=$('detail').querySelector('.identity .ticker');
       if(ticker)ticker.textContent=[symbol,fund.sector,fund.exchange].filter(Boolean).join(' · ');
     }
   }
   return info;
 }).catch(()=>{holdingSnapshots.delete(symbol);return null});
 holdingSnapshots.set(symbol,request);
 return request;
}
function renderFundHoldings(symbol){
 const target=$('fundHoldings');
 if(!target)return;
 target.innerHTML='<h3>Holdings</h3><p class="small">Loading holdings…</p>';
 loadFundHoldings(symbol).then(info=>{
   if(!target.isConnected||selected!==symbol)return;
   const profile=info?.yahoo;
   const primary=profile?.holdings||[], secondary=info?.holdings||[];
   const coverage=primary.length?'Yahoo Finance · Top holdings':'Stock Analysis · Holdings';
   const names=new Map(secondary.map(([ticker,name])=>[ticker,name]));
   const rows=primary.length?primary.map(([ticker,name,weight])=>[ticker,name===ticker?(names.get(ticker)||name):name,weight]):secondary;
   target.innerHTML='<h3>Holdings</h3>'+(rows.length?
     '<p class="small">'+coverage+'</p><div class="holdingsTable"></div>':
     '<p class="small">Holdings data is unavailable.</p>');
   if(!rows.length)return;
   renderHoldingsTable(target.querySelector('.holdingsTable'),rows,primary.length?null:info.count,primary.length?null:info.date);
   if(primary.length&&secondary.length>primary.length){
     target.insertAdjacentHTML('beforeend','<details class="additionalHoldings"><summary>More holdings from Stock Analysis</summary><div></div></details>');
     const additional=target.querySelector('.additionalHoldings');
     additional.addEventListener('toggle',()=>{
       if(additional.open&&!additional.querySelector('table')){
         renderHoldingsTable(additional.querySelector('div'),secondary,info.count,info.date);
       }
     });
   }
 });
}
function businessSummary(stock){
 const cnn=stock.cnn||{}, profile=cnn.profile||{};
 const firstTradeDate=stock.settled?.firstTradeDate;
 const fields=[['Business segments',profile.segments],['Headquarters',profile.headquarters],
   ['Founded',profile.founded],['First traded',firstTradeDate?rankingDate(firstTradeDate):'Date unavailable'],
   ['Founders',profile.founders],['Industry',profile.industry],
   ['Sector',profile.sector],['Employees',profile.employees]];
 const facts=fields.filter(([,value])=>value).map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+esc(value)+'</dd></div>').join('');
 const source=cnn.url&&(cnn.hasDescription||Object.values(profile).some(Boolean))?'<p class="small"><a href="'+esc(cnn.url)+'" target="_blank" rel="noopener noreferrer">CNN Business · About &amp; Facts ↗</a></p>':'';
 return '<section class="businessPanel"><h3>What the company does</h3><p'+(stock.business?' lang="en" data-source-copy':'')+'>'+esc(stock.business||'A business description is currently unavailable.')+'</p>'+
   (facts?'<dl class="companyFacts">'+facts+'</dl>':'')+source+'</section>';
}
function detail(){
 const s=selected,r=settingsOpen&&gradeHistoryStock
   ? modelRows(data.groups[mode],data.stocks,'All sectors').find(x=>x.symbol===s)||{symbol:s,sector:data.stocks[s].sector,driver:'Outside this model selection.'}
   : visible.find(x=>x.symbol===s);
 if(futuresDetailActive()){futureDetail();return}
 if(!r){$('detail').innerHTML='<p class="empty">Select a ranked stock to view its snapshot.</p>';return}
 const weeklyExpanded=detailSymbol===s&&$('detail').querySelector('.weeklyDisclosure')?.open;
 if(detailSymbol!==s){detailSymbol=s;companyView='overview'}
 const d=instrument(s), fund=d.kind==='ETF';
 const tabs='<div class="companyTabs" aria-label="Company views" role="group">'+[['overview','Overview'],['business','Business Summary']].map(([id,label])=>'<button data-company-view="'+id+'" aria-pressed="'+(companyView===id)+'">'+label+'</button>').join('')+'</div>';
 const identity='<div class="identity"><div class="detailCompanyLogo">'+logo(s)+'</div><div class="detailCompanyIdentity"><h2>'+esc(name(s))+'</h2><div class="stockTickerLine"><span class="ticker">'+esc(s)+'</span>'+
   (fund?'':entryBadge(s,true))+'<span class="ticker">'+esc(d.displaySector||d.sector)+'</span>'+'</div></div>'+save(s)+'</div>';
 const cnn=d.cnn||{},next=nextEarnings(d);
 const report=Object.entries(d.report||cnn.report||{}).map(([key,v])=>esc(({eps:'EPS','net income':'Net income','total revenue':'Revenue'})[key]||key)+' '+pct(v)).join(' · ');
 const extra=report?'<p class="small">Reported year-over-year change · '+report+' · <a href="'+esc(cnn.url)+'">CNN Markets</a></p>':'';
 const companyHeader=fund?identity+'<div data-fund-header>'+fundFacts(d)+dividendCard(d,true)+'</div>':identity+tabs+'<div class="detailCalendar">'+dividendCard(d,true)+
   earningsCard(next||undefined)+'</div>'+extra+strategyBoxes(s);
 if(!fund&&companyView==='business'){
   $('detail').innerHTML=companyHeader+cagrCard(d)+businessSummary(d);
   return;
 }
 const q=quotes.get(s)?.value, currency=q?.currency||d.settled?.currency||'USD',delta=q?.prev>0?q.price-q.prev:null,move=delta!==null?delta/q.prev*100:null;
 const settled=q?.close>0&&q.prev>0&&q.trade>=d.settled.trade?q:d.settled;
 const selectedField=fieldFor($('ordering').value);
 const detailSortValue=fund&&selectedField.stockOnly?'—':selectedField.format(selectedField.value(d,r));
 const cc=settled.prev>0?(settled.close/settled.prev-1)*100:null;
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:d.settled.tz,year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const tile=(label,value,date='',tone='')=>'<div class="tile '+tone+'"><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong><small>'+esc(date)+'</small></div>';
 const targets=fund?'':'<section aria-label="Analyst price targets" data-target-reference="'+esc(s)+'">'+targetReferenceMarkup(s)+'</section>';
 const privateQuote=schwabCard(s), reference=stockPriceReference(s);
 const schwabQuote=schwabCardEligible(s)?'<div data-schwab-connection>'+schwabConnectionLink()+'</div>':'';
 const quoteHero=privateQuote?'<div data-schwab-card-quote><p class="muted">'+esc(schwabCardStamp(privateQuote))+
   '</p><div class="headline"><div>Schwab price<div class="price">'+money(reference.price,reference.currency)+
   '</div></div><div>Day change<br>'+pill(pct(privateQuote.change),privateQuote.change)+'</div></div></div>':
   '<p class="muted">'+esc(q?q.status+' · '+q.trade+' '+fmtTime(q.time)+' ET · regular-session quote · May be delayed':snapshotLabel(d))+
   '</p><div class="headline"><div>'+(q?'Current price':'Snapshot price')+'<div class="price">'+money(reference.price,reference.currency)+
   '</div></div><div>'+(q?'Day change':'1D total return')+'<br>'+
   pill(q?(delta!==null?((delta>0?'+':'')+money(delta,currency)+' ('+pct(move)+')'):'—'):pct(d.change),q?delta:d.change)+'</div></div>';
 const marketDetails=privateQuote?'<details class="rf-market-details"><summary>Schwab market data &amp; fundamentals</summary><div data-schwab-metrics>'+schwabMetrics(privateQuote,reference.currency,s)+'</div></details>':'';
 const v3Details=fund?'':'<details class="rf-market-details"><summary>V3 strategy research</summary><div data-v3-research>'+v3ResearchMarkup(s,privateQuote)+'</div></details>';
 const optionButton=schwabCardEligible(s)?'<button class="rf-option-launch" data-option-open="'+esc(s)+'">Schwab options intelligence <span aria-hidden="true">›</span></button>':'';
 const historyButton=schwabCardEligible(s)?'<button class="rf-option-launch" data-history-research="'+esc(s)+'">Historical data &amp; V3 backtest <span aria-hidden="true">›</span></button>':'';
 const common=companyHeader+quoteHero+schwabQuote+(fund?'':'<div data-fig-card="'+esc(s)+'">'+figBadge(s)+'</div>')+optionButton+historyButton+marketDetails+v3Details+'<div class="tiles">'+tile('Previous close',money(settled.prev,currency),settled.prevDate)+
   tile(settled.trade===today?'Today’s close':'Latest close',money(settled.close,currency),settled.trade)+
   (schwabCardEligible(s)?schwabClosingChangeTile(s,privateQuote):tile('Closing change',pct(cc),'',performanceTone(cc)))+'</div>'+targets+cagrCard(d)+rollingRanges(d,q,weeklyExpanded);
 const stockResearch=fund?'':'<section data-scorecard="'+esc(s)+'" data-expanded>'+scoreBox(s,true)+'</section><section id="priceChart"></section><section id="signalDetail"></section>'+'<section class="reason">'+analystBadge(d)+'<small class="rating-source">'+esc([displayedSource(d.ratingSource),d.ratingDate].filter(v=>v&&v!=='—').join(' · '))+'</small><h3>'+(r.rank?modelNames[mode]+' rank #'+r.rank:'Outside '+modelNames[mode]+' rankings')+'</h3><small>'+esc((gradeHistoryStock||$('sector').value==='All sectors'?'All sectors':r.sector)+(' · '+selectedField.label+' '+detailSortValue))+'</small><p><b>Ranking driver</b> · '+esc(driver(r))+'</p>'+drawdownSummary(d.drawdown)+'</section>';
 const stockFinancials=fund?'':'<details><summary>More financials &amp; methodology</summary>'+financialTiles(d)+'<p>'+esc($('rankGuide').textContent||criteria[mode])+'</p><p>Snapshot updated '+esc(data.updated)+'</p></details>';
 $('detail').innerHTML=common+(fund?'<section id="priceChart"></section><section class="reason">'+drawdownSummary(d.drawdown)+'</section>':stockResearch)+(fund?financialTiles(d)+'<section class="holdingsPanel" id="fundHoldings"></section>':stockFinancials);
 if(!matchMedia('(max-width:760px)').matches||document.body.classList.contains('detail-open')){renderPriceChart(s,q);if(fund)renderFundHoldings(s);else drawSignalDetail()}
}
function closeDetail(){document.body.classList.remove('detail-open');if(location.hash)history.replaceState(null,'',location.pathname+location.search)}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||!data)return;
 if(b.dataset.historyResearch){openHistoryResearch(b.dataset.historyResearch);return}
 if(b.dataset.optionOpen){showOptionResearch(b.dataset.optionOpen);return}
 if(b.dataset.companyView){companyView=b.dataset.companyView;detail();$('detail').querySelector('[data-company-view="'+companyView+'"]').focus({preventScroll:true});return}
 if(b.dataset.period){activeRange=b.dataset.period;selectedPriceFrame='';renderPriceChart(currentChartSymbol(),futuresDetailActive()?null:quotes.get(selected)?.value);return}
 if(b.hasAttribute('data-chart-retry')){chartCache.delete(currentChartSymbol());renderPriceChart(currentChartSymbol(),futuresDetailActive()?null:quotes.get(selected)?.value);return}
 if(b.dataset.save){const s=b.dataset.save;saved.has(s)?saved.delete(s):saved.add(s);try{localStorage.setItem(storageKey,JSON.stringify([...saved]))}catch{}update();return}
 if(b.dataset.open||b.dataset.future){watchFuture=Boolean(b.dataset.future);if(b.dataset.future)futureRoot=b.dataset.future;else selected=b.dataset.open;if(matchMedia('(max-width:760px)').matches){history.pushState(null,'','#'+encodeURIComponent(b.dataset.future?'/'+futureRoot:selected));document.body.classList.add('detail-open')}$('detailPane').querySelector('.scroll').scrollTop=0;update();$('back').focus({preventScroll:true});return}
 if(b.id==='back'&&gradeHistoryStock){
   if(history.state?.fromSettingsResults){history.back();return}
   const stock=gradeHistoryStock;
   history.replaceState(null,'',settingsResultsHash());
   openSettingsLink();update();
   focusSettingsStock(stock);return;
 }
 if(b.id==='back'){closeDetail();if(entryFilterEnabled())refreshEntryView();$('listPane').querySelector('.active [data-open]')?.focus({preventScroll:true});return}
 if(b.hasAttribute('data-etfs')){etfsOpen=true;watch=false;changesOpen=false;watchFuture=false;closeDetail();limit=18;$('search').value='';$('sector').selectedIndex=0;update();return}
 if('mode' in b.dataset){if(etfsOpen)watch=false;etfsOpen=false;mode=Number(b.dataset.mode);limit=18;update()}
 if(b.id==='retryHistory'){failedHistory.delete(mode);renderHistory();return}
 if(b.dataset.navLink){
   if(b.dataset.navLink==='etfs'){
     sectorsOpen=changesOpen=fxOpen=futuresOpen=settingsOpen=watch=watchFuture=false;
     gradeHistoryStock=dailySignalSide=null;etfsOpen=true;closeDetail();
     limit=18;$('search').value='';$('sector').selectedIndex=0;
   }else{
     history.replaceState(null,'',b.dataset.navLink);openSettingsLink();
   }
   $('listPane').querySelector('.scroll').scrollTop=0;update();return;
 }
 if(b.dataset.nav==='scorecard'){
   history.replaceState(null,'','#signal-scorecard');openSettingsLink();
   $('listPane').querySelector('.scroll').scrollTop=0;update();return;
 }
 if(b.dataset.nav){sectorsOpen=b.dataset.nav==='sectors';etfsOpen=b.dataset.nav==='etf-watch';settingsOpen=b.dataset.nav==='settings';gradeHistoryStock=dailySignalSide=null;if(settingsOpen){settingsView='settings';gradeHistorySlot=null}fxOpen=b.dataset.nav==='fx';watchFuture=false;futuresOpen=b.dataset.nav==='futures';changesOpen=b.dataset.nav==='changes';watch=b.dataset.nav==='watch'||etfsOpen;closeDetail();$('listPane').querySelector('.scroll').scrollTop=0;limit=18;$('search').value='';$('sector').selectedIndex=0;update()}
 if(b.id==='more'){limit+=24;update()}
});
window.addEventListener('popstate',()=>{
 const previousStock=gradeHistoryStock;
 if(data&&openSettingsLink()){
   update();
   if(gradeHistoryStock)$('back').focus({preventScroll:true});
   else if(previousStock)focusSettingsStock(previousStock);
   return;
 }
 document.body.classList.toggle('detail-open',!!location.hash);detail();
});
for(const [id,event] of [['search','input'],['sector','change']])$(id).addEventListener(event,()=>{limit=18;update()});
fetch('market.json').then(r=>{if(!r.ok)throw Error();return r.json()}).then(payload=>{data=payload;openSettingsLink();update();syncAlertFrames();checkMarketRefreshSchedules()}).catch(()=>{$('stamp').textContent='Rankings could not load. Reload to try again.'});

document.addEventListener('rankfolio-language-change',()=>{if(data)update()});


// Read-only options research. No broker order submission.
function optionFresh(at,now){return Number.isFinite(at)&&at<=now+5000&&now-at<=120000}
function optionNormal(z){
 const x=Math.abs(z),t=1/(1+0.2316419*x);
 const p=1-Math.exp(-x*x/2)/Math.sqrt(2*Math.PI)*t*(0.319381530+t*(-0.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))));
 return z<0?1-p:p;
}
function optionMetrics(c,spot,chain,now=Date.now()){
 if(!Number.isFinite(spot)||spot<=0||!['CALL','PUT'].includes(c.kind)||c.multiplier!==100||!Number.isFinite(c.dte)||c.dte<=0||!Number.isFinite(c.strike)||c.strike<=0||!Number.isFinite(c.bid)||c.bid<=0||!Number.isFinite(c.ask)||c.ask<c.bid)return null;
 const put=c.kind==='PUT',k=c.strike,b=c.bid;
 if((put&&k>spot)||(!put&&k<spot)||b>=Math.min(spot,k))return null;
 const base=put?k:spot, premium=b*100, collateral=base*100, breakeven=base-b;
 const yieldPct=100*b/base, annual=yieldPct*365/c.dte, buffer=100*(spot-breakeven)/spot;
 const iv=c.iv/100,T=c.dte/365,r=chain.interestRate/100;
 const probability=Number.isFinite(c.iv)&&iv>0&&Number.isFinite(chain.interestRate)?100*optionNormal((Math.log(spot/breakeven)+(r-iv*iv/2)*T)/(iv*Math.sqrt(T))):null;
 const spread=100*(c.ask-b)/((c.ask+b)/2);
 const clamp=x=>Math.min(1,Math.max(0,x));
 const issues=[],missing=[];
 if(chain.realtime!==true)issues.push(chain.realtime===false?'Delayed option quotes':'Real-time entitlement unverified');
 if(!chain.referenceFresh)issues.push('Underlying stock quote is not verified fresh');
 if(!optionFresh(chain.retrievedAt,now))issues.push('Option chain older than 2 minutes');
 if(!optionFresh(c.at,now))issues.push('Contract quote older than 2 minutes or timestamp missing');
 if(!Number.isFinite(probability))missing.push('Implied volatility or interest rate unavailable');
 if(!Number.isFinite(c.volume)||c.volume<0||!Number.isFinite(c.openInterest)||c.openInterest<0)missing.push('Volume or open interest unavailable');
 if(chain.refreshFailed)issues.push('Latest refresh failed; using retained data');
 const rankable=missing.length===0;
 const rankState=!rankable?'unranked':issues.length?'indicative':'live';
 const parts=rankable?[30*clamp(annual/30),35*(.5*clamp(1-spread/30)+.25*clamp(c.volume/100)+.25*clamp(c.openInterest/500)),35*(.5*clamp(buffer/10)+.5*clamp(probability/100))]:null;
 return {premium,collateral,breakeven,yieldPct,annual,buffer,probability,spread,maxLoss:breakeven*100,maxGain:put?premium:(k-spot+b)*100,score:parts?Math.round(parts.reduce((a,b)=>a+b,0)):null,parts,rankState,issues:[...missing,...issues]};
}
// Research-only cache: contract score and source timestamp, never brokerage positions or tokens.
const OPTION_RANK_CACHE_KEY='rfOptionVerifiedRanksV1',OPTION_RANK_LIMIT=600,OPTION_RANK_TTL=14*86400000;
let optionRankMemory={};
function optionRankHistory(raw,now){
 const entries=raw&&typeof raw==='object'&&!Array.isArray(raw)?Object.entries(raw):[];
 return Object.fromEntries(entries.filter(([key,v])=>key.length>0&&key.length<=40&&v&&Number.isInteger(v.score)&&v.score>=0&&v.score<=100&&Number.isFinite(v.at)&&v.at<=now+5000&&now-v.at<=OPTION_RANK_TTL).sort((a,b)=>b[1].at-a[1].at).slice(0,OPTION_RANK_LIMIT));
}
function readOptionRankHistory(now){
 try{return optionRankHistory({...optionRankMemory,...JSON.parse(localStorage.getItem(OPTION_RANK_CACHE_KEY)||'{}')},now)}catch{return optionRankHistory(optionRankMemory,now)}
}
function rememberOptionRank(history,c,m,ref,chain,now){
 if(m.rankState!=='live'||!c.symbol||c.symbol.length>40)return false;
 // Oldest input timestamp represents the freshness of the whole calculation.
 const at=Math.min(c.at,ref.at,chain.retrievedAt);
 if(!optionFresh(at,now))return false;
 const old=Object.hasOwn(history,c.symbol)?history[c.symbol]:null;
 if(old&&old.at>=at)return false;
 Object.defineProperty(history,c.symbol,{value:{score:m.score,at},writable:true,enumerable:true,configurable:true});return true;
}
function saveOptionRankHistory(history,now){
 optionRankMemory=optionRankHistory(history,now);
 try{localStorage.setItem(OPTION_RANK_CACHE_KEY,JSON.stringify(optionRankMemory))}catch{}
}
function optionRankLabel(m){
 return m.rankState==='live'?'Live rank':m.rankState==='indicative'?'Indicative rank':'Unranked';
}
let rfOptionDialog,rfOptionSymbol='',rfOptionHorizon=30,rfOptionKind='PUT',rfOptionChain=null,rfOptionError='',rfOptionBusy=false,rfOptionGeneration=0,rfOptionTimer=null;
function optionReference(chain,symbol,now){
 const card=schwabCard(symbol), refs=[];
 if(Number.isFinite(card?.price)&&card.price>0)refs.push({spot:card.price,at:card.at,
   fresh:!card.retained&&card.realtime===true&&optionFresh(card.at,now),label:'Schwab stock card'});
 if(Number.isFinite(chain?.underlying)&&chain.underlying>0)refs.push({spot:chain.underlying,at:chain.underlyingAt,
   fresh:chain.realtime===true&&optionFresh(chain.underlyingAt,now),label:'Schwab option-chain underlying'});
 // A fresh chain reference must not be blocked by an older stock card.
 return refs.sort((a,b)=>Number(b.fresh)-Number(a.fresh)||(b.at||0)-(a.at||0))[0]||
   {spot:null,at:null,fresh:false,label:'Underlying stock quote unavailable'};
}
function showOptionResearch(symbol){
 if(!rfOptionDialog){
  rfOptionDialog=document.createElement('dialog');rfOptionDialog.className='rf-option-dialog';rfOptionDialog.setAttribute('aria-label','Schwab options research');document.body.append(rfOptionDialog);
  rfOptionDialog.addEventListener('click',e=>{
   const btn=e.target.closest('button');if(!btn)return;
   if(btn.dataset.optionClose!==undefined)rfOptionDialog.close();
   if(btn.dataset.optionKind){rfOptionKind=btn.dataset.optionKind;renderOptionResearch()}
   if(btn.dataset.optionRefresh!==undefined)loadOptionResearch(false,true);
  });
  rfOptionDialog.addEventListener('change',e=>{if(e.target.id==='rfOptionHorizon'){rfOptionHorizon=Number(e.target.value);rfOptionChain=null;loadOptionResearch(true)}});
  rfOptionDialog.addEventListener('close',()=>{clearInterval(rfOptionTimer);rfOptionGeneration++;rfOptionBusy=false;rfOptionChain=null;});
 }
 rfOptionSymbol=symbol;rfOptionChain=null;rfOptionError='';rfOptionKind='PUT';rfOptionDialog.showModal();loadOptionResearch(true);
 clearInterval(rfOptionTimer);rfOptionTimer=setInterval(()=>{if(rfOptionDialog.open)loadOptionResearch()},60000);
}
async function loadOptionResearch(force=false,manual=false){
 if(rfOptionBusy&&!force)return;
 const generation=++rfOptionGeneration;rfOptionBusy=true;renderOptionResearch();
 try{
  if(!validSchwabSession(schwabCardSession))throw Error('Connect Schwab to view private option quotes.');
  const device=schwabCardSession.split('.')[0];
  const response=await fetch(schwabCardsOrigin+'/api/schwab/option-research',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+schwabCardSession,'Content-Type':'application/json'},body:JSON.stringify({symbol:rfOptionSymbol,horizon:rfOptionHorizon,refresh:manual}),signal:AbortSignal.timeout(20000)});
  const payload=await response.json();
  if(generation!==rfOptionGeneration||schwabCardSession.split('.')[0]!==device)return;
  if(!response.ok)throw Error(payload.error||'Schwab option chain unavailable.');
  const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
  if(payload.symbol!==rfOptionSymbol||payload.horizon!==rfOptionHorizon||!Array.isArray(payload.contracts))throw Error('Option chain response invalid.');
  rfOptionChain=payload;rfOptionError='';
 }catch(e){if(generation===rfOptionGeneration){rfOptionError=e.message||'Option chain unavailable.';}}
 finally{if(generation===rfOptionGeneration){rfOptionBusy=false;renderOptionResearch()}}
}
function renderOptionResearch(){
 if(!rfOptionDialog?.open)return;
 const now=Date.now(),chain=rfOptionChain,ref=optionReference(chain,rfOptionSymbol,now),fmt=n=>Number.isFinite(n)?n.toFixed(2)+'%':'—',val=n=>Number.isFinite(n)?money(n,'USD'):'—';
 const tile=(label,value)=>'<div><small>'+esc(label)+'</small><strong>'+esc(value)+'</strong></div>';
 const candidates=(chain?.contracts||[]).filter(c=>c.kind===rfOptionKind).map(c=>({c,m:optionMetrics(c,ref.spot,{...chain,referenceFresh:ref.fresh,refreshFailed:!!rfOptionError},now)})).filter(x=>x.m);
 const liveCount=candidates.filter(x=>x.m.rankState==='live').length,indicativeCount=candidates.filter(x=>x.m.rankState==='indicative').length,unrankedCount=candidates.length-liveCount-indicativeCount;
 const history=readOptionRankHistory(now);
 let historyChanged=false;
 for(const {c,m} of candidates){if(rememberOptionRank(history,c,m,ref,chain,now))historyChanged=true}
 if(historyChanged)saveOptionRankHistory(history,now);
 const lastVerified=c=>Object.hasOwn(history,c.symbol)?history[c.symbol]:null;
 const rankPriority={live:2,indicative:1,unranked:0};
 candidates.sort((a,b)=>rankPriority[b.m.rankState]-rankPriority[a.m.rankState]||(b.m.score??-1)-(a.m.score??-1)||a.c.dte-b.c.dte||Math.abs(a.c.strike-ref.spot)-Math.abs(b.c.strike-ref.spot));
 const cards=candidates.slice(0,12).map(({c,m},i)=>'<article class="rf-option-card"><div class="rf-option-head"><strong>'+((i===0&&m.rankState==='live')?'Highest live rank · ':'')+esc(rfOptionKind==='PUT'?'Cash-secured put':'Covered call')+'</strong><div class="rf-option-rank rf-option-rank-'+m.rankState+'"><span>'+esc(optionRankLabel(m))+'</span>'+(m.score!==null?'<b>'+m.score+'/100</b>':'')+'</div></div><p class="small">'+esc(c.symbol)+' · '+esc(c.expiry)+' · '+c.dte+' days</p><div class="rf-option-grid">'+
  tile('Strike',val(c.strike))+tile('Gross premium / contract',val(m.premium))+tile(rfOptionKind==='PUT'?'Gross cash collateral':'100 shares · current value',val(m.collateral))+tile('Breakeven at expiration',val(m.breakeven))+tile('Premium yield',fmt(m.yieldPct))+tile('Simple annualized yield',fmt(m.annual))+tile('Downside buffer',fmt(m.buffer))+tile('Model chance above breakeven',fmt(m.probability))+tile('Max gain at expiration',val(m.maxGain))+tile('Max loss if stock goes to zero',val(m.maxLoss))+tile('Bid / ask',val(c.bid)+' / '+val(c.ask))+tile('Bid-ask spread',fmt(m.spread))+tile('Volume / open interest',(c.volume??'—')+' / '+(c.openInterest??'—'))+tile('Implied volatility',fmt(c.iv))+tile('Delta / theta',(c.delta??'—')+' / '+(c.theta??'—'))+tile('Gamma / vega',(c.gamma??'—')+' / '+(c.vega??'—'))+
  '</div><p class="small">Quote: '+esc(Number.isFinite(c.at)?changeTime.format(c.at):'timestamp unavailable')+'</p>'+(m.parts?'<p class="small">Score: premium '+m.parts[0].toFixed(0)+'/30 · liquidity '+m.parts[1].toFixed(0)+'/35 · risk '+m.parts[2].toFixed(0)+'/35</p>':'')+(m.rankState!=='live'?'<p class="small rf-option-reason"><b>'+(m.rankState==='indicative'?'Not live:':'Why unranked:')+'</b> '+esc(m.issues.join(' · '))+'</p>':'')+(m.rankState!=='live'&&lastVerified(c)?'<p class="small rf-option-last">Last verified live rank: <b>'+lastVerified(c).score+'/100</b> · '+esc(changeTime.format(lastVerified(c).at))+'</p>':'')+'</article>').join('');
 rfOptionDialog.innerHTML='<div class="rf-option-toolbar"><div class="rf-option-head"><h2>'+esc(rfOptionSymbol)+' · Options research</h2><div class="rf-option-actions"><button data-option-refresh '+(rfOptionBusy?'disabled':'')+' aria-label="Refresh options ranks">'+(rfOptionBusy?'Refreshing…':'↻ Refresh ranks')+'</button><button data-option-close aria-label="Close options research">×</button></div></div><p class="small" role="status">'+(rfOptionBusy?'Requesting Schwab quotes…':rfOptionError?'Refresh failed · last available data':chain?'Chain retrieved '+esc(changeTime.format(chain.retrievedAt))+' · '+liveCount+' live · '+indicativeCount+' indicative · '+unrankedCount+' unranked':'Awaiting options')+'</p></div><p class="small">Schwab · Read-only · No orders</p><div class="rf-option-head"><label>Expiration within <select id="rfOptionHorizon">'+[7,14,30,45,60].map(n=>'<option value="'+n+'"'+(n===rfOptionHorizon?' selected':'')+'>'+n+' days</option>').join('')+'</select></label></div><div class="companyTabs"><button data-option-kind="PUT" aria-pressed="'+(rfOptionKind==='PUT')+'">Cash-secured puts</button><button data-option-kind="CALL" aria-pressed="'+(rfOptionKind==='CALL')+'">Covered calls</button></div>'+
  (rfOptionBusy?'<p role="status">Refreshing Schwab option chain…</p>':'')+(rfOptionError?'<p role="status">'+esc(rfOptionError)+'</p>'+(!validSchwabSession(schwabCardSession)||rfOptionError.includes('Renew')?schwabConnectionLink():''):'')+
  (chain?'<p><b>'+esc(ref.label)+': '+val(ref.spot)+'</b><br><small>'+esc(Number.isFinite(ref.at)?changeTime.format(ref.at):'Timestamp unavailable')+' · '+esc(chain.realtime===true?'Real-time entitlement':chain.realtime===false?'Delayed options':'Entitlement unknown')+' · '+(ref.fresh?'Fresh underlying':'Underlying not verified fresh')+'</small></p><p class="small">'+'Live ranks use verified quotes within 2 minutes. Indicative ranks use latest available complete data, not live prices. Unranked means essential inputs are missing. Scores use premium (30), liquidity (35), and model risk (35).'+' Showing up to 12 standard out-of-the-money contracts.</p>'+(cards||'<p>No eligible bid/ask contracts for this window.</p>'):'')+
  '<details><summary>Calculation method &amp; risks</summary><p>Premium uses the quoted bid, before fees; fills are not guaranteed. Put collateral is strike × 100. Covered-call returns use the current stock price, not your cost basis; shares must already be owned for a covered position. Annualized yield is simple premium yield × 365 / days, not a forecast. Model probability uses a lognormal terminal price, Schwab implied volatility and interest rate, assuming no dividends; it is not assignment probability. Early assignment is possible. Covered calls cap stock upside; both strategies can incur substantial losses. Rankings are a heuristic, not backtested or personalized advice.</p></details>';
}

// Private streaming transport; REST remains an independent fallback for quotes and fundamentals.
let rfStreamBusy=false,rfStreamStatus='',rfStreamRetry=0;
function mergeStreamQuote(previous,row,now=Date.now()){
 if(!row||row.realtime!==true||!Number.isFinite(row.price)||row.price<=0||!Number.isFinite(row.at)||row.at>now+5000||now-row.at>120000||previous?.realtime===false)return null;
 if(Number.isFinite(previous?.at)&&row.at<=previous.at)return null;
 const close=previous?.previous??previous?.market?.previous;
 // A new session needs its own REST reference close before calculating a return.
 if(validQuoteValue(previous,now)&&(!positiveQuoteValue(close)||quoteDay(previous.at)!==quoteDay(row.at)))return null;
 const result={...previous,price:row.price,at:row.at,realtime:true,stream:true,retained:false,serverCached:false};
 result.change=Number.isFinite(close)&&close>0?100*(row.price/close-1):null;
 if(Number.isFinite(row.quoteAt)&&row.quoteAt<=now+5000&&now-row.quoteAt<=120000&&row.bid>0&&row.ask>=row.bid){
  result.market={...previous?.market,bid:row.bid,ask:row.ask};result.liquidityAt=row.quoteAt;
 }else{result.liquidityAt=null;}
 return result;
}
async function refreshSchwabStream(){
 if(rfStreamBusy||Date.now()<rfStreamRetry||document.hidden||!data?.api||!validSchwabSession(schwabCardSession)||sectorsOpen)return;
 const mappings=new Map();
 for(const symbol of visibleSymbols()){
  if(!schwabCardEligible(symbol))continue;
  const providerSymbol=symbol.startsWith('/')?schwabCard(symbol)?.contract:symbol;
  if(providerSymbol&&(!symbol.startsWith('/')||/^\/(ES|YM|NQ)[FGHJKMNQUVXZ]\d{2,4}$/.test(providerSymbol)))mappings.set(providerSymbol,symbol);
  if(mappings.size===50)break;
 }
 if(!mappings.size)return;
 const token=schwabCardSession;rfStreamBusy=true;
 try{
  const response=await fetch(schwabCardsOrigin+'/api/schwab/stream-live',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify([...mappings.keys()]),signal:AbortSignal.timeout(12000)});
  if(!response.ok){rfStreamStatus='REST fallback';rfStreamRetry=Date.now()+15000;return}
  const payload=await response.json();if(!schwabCardSession||schwabCardSession.split('.')[0]!==token.split('.')[0])return;
  const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
  rfStreamStatus=payload.status==='connected'?'Streaming connected':'REST fallback · '+String(payload.status||'connecting');
  const changed=[];
  for(const [providerSymbol,symbol] of mappings){
   const entry=schwabCardPrices.get(symbol),row=payload.quotes?.[providerSymbol];
   if(symbol.startsWith('/')&&entry?.value?.contract!==providerSymbol)continue;
   const value=mergeStreamQuote(entry?.value,row);
   if(value){schwabCardPrices.set(symbol,{value,checked:entry?.checked||0});changed.push(symbol);}
  }
  if(changed.length){saveSchwabQuoteCache();renderSchwabCards(changed);}
  else{const link=$('detail').querySelector('[data-schwab-connection]');if(link)link.innerHTML=schwabConnectionLink()}
 }catch{rfStreamStatus='REST fallback';rfStreamRetry=Date.now()+15000}
 finally{rfStreamBusy=false;}
}
setInterval(refreshSchwabStream,3000);
document.addEventListener('visibilitychange',refreshSchwabStream);

const rfPrivateHistory=new Map(),rfHistoryLoads=new Map();
function historyEligible(symbol){return validSchwabSession(schwabCardSession)&&schwabCardEligible(symbol)&&!symbol.startsWith('/')&&!symbol.includes('=')}
async function researchRequest(body){
 const token=schwabCardSession;
 if(!validSchwabSession(token))throw Error('Connect Schwab to access private research.');
 const response=await fetch(schwabCardsOrigin+'/api/schwab/history-research',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(45000)});
 const result=await response.json();
 if(!response.ok)throw Error(result.error||'Schwab history unavailable');
 if(!schwabCardSession||schwabCardSession.split('.')[0]!==token.split('.')[0])throw Error('Schwab device changed');
 const renewal=response.headers.get('X-RankFolio-Quote-Session');if(renewal)rememberSchwabSession(renewal);
 return result;
}
function loadPrivateSeries(symbol){
 if(!historyEligible(symbol)||rfHistoryLoads.has(symbol)||Date.now()-(rfPrivateHistory.get(symbol)?.checked||0)<300000)return;
 const key=schwabCardSession.split('.')[0];
 const request=researchRequest({action:'series',symbol}).then(record=>{
  if(schwabCardSession.split('.')[0]===key&&record.series)rfPrivateHistory.set(symbol,{value:record,checked:Date.now()});
 }).catch(()=>{rfPrivateHistory.set(symbol,{value:null,checked:Date.now()})}).finally(()=>{
  rfHistoryLoads.delete(symbol);if(currentChartSymbol()===symbol&&detailVisible())renderPriceChart(symbol,quotes.get(symbol)?.value);
 });
 rfHistoryLoads.set(symbol,request);
}
const rfSectorETFs={'Communication Services':'XLC','Telecommunications':'XLC','Consumer Cyclical':'XLY','Consumer Discretionary':'XLY','Consumer Defensive':'XLP','Consumer Staples':'XLP','Energy':'XLE','Financial Services':'XLF','Finance':'XLF','Financials':'XLF','Healthcare':'XLV','Health Care':'XLV','Industrials':'XLI','Technology':'XLK','Information Technology':'XLK','Basic Materials':'XLB','Materials':'XLB','Real Estate':'XLRE','Utilities':'XLU'};
let rfResearchDialog,rfResearchSymbol='',rfResearchDays=30,rfResearchTimer,rfResearchBusy=false,rfResearchGeneration=0,rfResearchResult=null,rfMigrationResult=null,rfResearchError='';
function openHistoryResearch(symbol){
 if(!rfResearchDialog){
  rfResearchDialog=document.createElement('dialog');rfResearchDialog.className='rf-option-dialog';rfResearchDialog.setAttribute('aria-label','Schwab historical research');document.body.append(rfResearchDialog);
  rfResearchDialog.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
   if(b.hasAttribute('data-rf-research-close'))rfResearchDialog.close();
   if(b.hasAttribute('data-rf-backtest'))refreshResearch('backtest-start');
   if(b.hasAttribute('data-rf-migration'))refreshResearch('migration-start');
  });
  rfResearchDialog.addEventListener('change',e=>{if(e.target.id==='rfResearchDays')rfResearchDays=Number(e.target.value)});
  rfResearchDialog.addEventListener('close',()=>{clearInterval(rfResearchTimer);rfResearchGeneration++;rfResearchBusy=false;});
 }
 rfResearchSymbol=symbol;rfResearchResult=null;rfMigrationResult=null;rfResearchError='';rfResearchDialog.showModal();renderResearch();refreshResearch();
 clearInterval(rfResearchTimer);rfResearchTimer=setInterval(()=>refreshResearch(),5000);
}
async function refreshResearch(action){
 if(!rfResearchDialog?.open||rfResearchBusy)return;
 if(!validSchwabSession(schwabCardSession)){rfResearchError='Connect Schwab to access historical research.';renderResearch();return}
 rfResearchBusy=true;rfResearchError='';const generation=rfResearchGeneration;
 try{
  const sector=rfSectorETFs[instrument(rfResearchSymbol)?.sector];
  if(action==='backtest-start'&&!sector)throw Error('Sector benchmark unavailable for this symbol.');
  const backtest=action==='backtest-start'?{action,symbol:rfResearchSymbol,sector,days:rfResearchDays}:{action:'backtest-status',symbol:rfResearchSymbol};
  const migration={action:action==='migration-start'?action:'migration-status'};
  const [b,m]=await Promise.all([researchRequest(backtest),researchRequest(migration)]);
  if(generation===rfResearchGeneration){rfResearchResult=b;rfMigrationResult=m;}
 }catch(e){if(generation===rfResearchGeneration)rfResearchError=e.message;}
 finally{if(generation===rfResearchGeneration){rfResearchBusy=false;renderResearch()}}
}
function renderResearch(){
 if(!rfResearchDialog?.open)return;
 const job=rfResearchResult,archive=rfMigrationResult,result=job?.result,rows=result?.scenarios;
 const tile=(label,value)=>'<div><small>'+esc(label)+'</small><strong>'+esc(String(value??'—'))+'</strong></div>';
 const pc=n=>Number.isFinite(n)?n.toFixed(2)+'%':'—';
 const labels={observed:'Observed real-time spreads',lowerBound:'Conservative liquidity bound',neutralProxy:'Neutral liquidity assumption',upperBound:'Optimistic liquidity bound'};
 const stats=rows?Object.entries(rows).map(([key,v])=>'<article class="rf-option-card"><h3>'+esc(labels[key])+'</h3><div class="rf-option-grid">'+tile('Signals',v.signals)+tile('Modeled entries',v.entries)+tile('Targets hit',v.closed)+tile('Open positions',v.open)+tile('Unresolved data gaps',v.unresolved)+tile('Target-hit rate',pc(v.targetHitRate))+tile('Average closed net return',pc(v.averageClosedNet))+tile('Open return',pc(v.openMarkReturn))+tile('Ignored while open',v.ignoredWhileOpen)+tile('Unfilled signals',v.unfilledSignals)+'</div>'+(v.trades?.length?'<details><summary>Recent modeled trades ('+v.trades.length+')</summary>'+v.trades.map(t=>'<p class="small">'+esc(changeTime.format(t.entryAt*1000))+' · '+money(t.entry)+' → '+money(t.exit??t.mark)+' · '+esc(t.status)+' · '+pc(t.netReturn??t.markReturn)+' · target '+money(t.target)+'</p>').join('')+'</details>':'<p class="small">No modeled trades in this scenario.</p>')+'</article>').join(''):'';
 rfResearchDialog.innerHTML='<div class="rf-option-head"><h2>'+esc(rfResearchSymbol)+' · Historical research</h2><button data-rf-research-close aria-label="Close research">×</button></div><p class="small">Schwab · Private research · No orders</p><article class="rf-option-card"><h3>Historical migration</h3><p>Archive available daily and 5-minute equity history for the built-in stock and ETF universe. Stored records survive restarts; start again to resume after hosting sleeps.</p><p role="status">'+esc(archive?.status||'Not started')+(archive?.total?' · '+archive.completed+'/'+archive.total+' datasets processed · '+archive.failed+' unavailable':'')+'</p><button data-rf-migration '+(['running','queued'].includes(archive?.status)?'disabled':'')+'>Start / resume migration</button></article><article class="rf-option-card"><h3>V3 backtest</h3><label>Replay period <select id="rfResearchDays">'+[10,20,30,60].map(n=>'<option value="'+n+'"'+(n===rfResearchDays?' selected':'')+'>'+n+' days</option>').join('')+'</select></label><button data-rf-backtest '+(['running','queued'].includes(job?.status)?'disabled':'')+'>Run V3 backtest</button><p role="status">'+esc(job?.status||'Not started')+'</p><p class="small">Historical bid/ask quotes are not supplied by Schwab. Observed-spread results require recorded point-in-time samples; other scenarios are explicitly modeled.</p></article>'+
 (rfResearchError?'<p role="status">'+esc(rfResearchError)+'</p>'+(!validSchwabSession(schwabCardSession)?schwabConnectionLink():''):'')+
 (result?'<article class="rf-option-card"><h3>Data completeness</h3><p>'+esc(result.firstBar?changeTime.format(result.firstBar*1000):'No historical bars')+' – '+esc(result.lastBar?changeTime.format(result.lastBar*1000):'—')+'</p><div class="rf-option-grid">'+tile('Candidate bars',result.coverage.candidateBars)+tile('Complete non-liquidity evidence',result.coverage.completeBase)+tile('Observed liquidity samples',result.coverage.observedLiquidity)+tile('Missing technical history',result.coverage.missingTechnical)+tile('Missing relative volume',result.coverage.missingVolume)+tile('Missing market direction',result.coverage.missingMarket)+tile('Missing resistance',result.coverage.missingResistance)+'</div><p class="small">'+esc(result.staleArchive?'Includes archived data; provider refresh unavailable.':'Schwab historical data.')+'</p><p class="small">'+esc(result.method)+'</p></article>'+stats:'');
}

let rfMigrationKick=false;
setInterval(()=>{
 if(rfMigrationKick||document.hidden||!validSchwabSession(schwabCardSession))return;
 rfMigrationKick=true;
 researchRequest({action:'migration-start'}).catch(()=>{rfMigrationKick=false});
},60000);


