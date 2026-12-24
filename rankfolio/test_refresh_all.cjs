'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(__dirname+'/app.js','utf8');
const settings=fs.readFileSync(__dirname+'/market_tools.js','utf8');
const now=Date.now(),calls=[],rendered=[],cacheCalls=[];
const stocks=Object.fromEntries(Array.from({length:103},(_,i)=>['S'+i,{}]));
const snapshot={stocks,funds:{SPY:{},CAT:{fromCatalog:true},OTHER:{fromCatalog:true}},futures:{ES:{},NQ:{},YM:{}}};
const ctx=vm.createContext({assert,now,snapshot,calls,rendered,cacheCalls,console,AbortSignal,setTimeout:(f)=>{f();return 0;},fetch:async(url,options)=>{
 assert.match(url,/^https:\/\/quotes.test\/api\/schwab\/card-(quotes|cache)$/);
 if(url.endsWith('/card-cache')){
 const batch=JSON.parse(options.body);cacheCalls.push(batch);
 return {ok:true,json:async()=>Object.fromEntries(batch.filter(s=>batch.length>2&&(s==='S1'||s==='S2'||s==='S3')).map(s=>[s,{price:102,at:s==='S2'?now-1000:now,change:2,market:{previous:100}}]))};
 }
 assert.equal(options.method,'POST');const batch=JSON.parse(options.body);calls.push(batch);
 return {ok:true,status:200,headers:{get:()=>null},json:async()=>Object.fromEntries(batch.filter(s=>s!=='S0'&&s!=='S1').map(s=>[s,{price:101,at:now,change:1,market:{previous:100}}]))};
}});
const code=src.slice(src.indexOf('const schwabCardPrices='),src.indexOf('let schwabCardSession='))+
src.slice(src.indexOf('const schwabCardToken='),src.indexOf('function rememberSchwabSession'))+
'let schwabCardSession="a".repeat(64)+"."+(Math.floor(Date.now()/1000)+1000)+"."+"b".repeat(64), allQuotesRefreshing=false,schwabCardRequest=false,serverQuoteBusy=false,schwabCardProblem="";'+
'const serverQuoteChecks=new Map(),schwabCardsOrigin="https://quotes.test",schwabCardEligible=()=>true,renderSchwabCards=b=>rendered.push(b),scheduleQuotes=()=>{},localStorage={setItem(){},getItem(){return null}},rememberSchwabSession=()=>{};'+
src.slice(src.indexOf('function allQuoteSymbols('),src.indexOf('function stockPriceReference('))+
`
(async()=>{
 const symbols=allQuoteSymbols(snapshot,new Set(['CAT']));
 assert.equal(symbols.length,108);assert(!symbols.includes('OTHER'));
 schwabCardPrices.set('S0',{value:{price:95,at:now-1000,change:0,market:{previous:95}},checked:0});
 const report=await refreshAllSchwabQuotes(symbols,()=>{});
 assert.equal(report.total,108);assert.equal(report.checked,108);
 assert.equal(report.received,106);assert.equal(report.retained,1);assert.equal(report.unavailable,1);
 assert.equal(schwabCardPrices.get('S0').value.price,95);
 assert(schwabCardPrices.get('S0').value.retained);
 assert.equal(calls.map(x=>x.length).join(','),'50,50,8');
 assert.equal(new Set(calls.flat()).size,108);assert.equal(rendered.length,3);
 assert(!allQuotesRefreshing);
 const before=schwabCardPrices.get('S2').value;
 const scheduled=await refreshAllSchwabQuotes(symbols,()=>{},true);
 assert.equal(scheduled.checked,108);assert.equal(scheduled.received,0);
 assert.equal(scheduled.cached,2);assert.equal(scheduled.retained,106);
 assert.equal(scheduled.unavailable,0);
 assert.equal(calls.length,3); // automatic mode never directly calls Schwab
 assert.equal(cacheCalls.length,4); // one manual fallback and three auto batches
 assert.equal(schwabCardPrices.get('S1').value.serverCached,true);
 assert.equal(schwabCardPrices.get('S2').value,before);
 assert.equal(schwabCardPrices.get('S3').value.retained,false);
 schwabCardSession='';const disconnected=await refreshAllSchwabQuotes(symbols,()=>{});
 assert.equal(disconnected.checked,0);assert.match(disconnected.error,/Connect/);assert.equal(calls.length,3);
})();
`;
(async()=>{
 await vm.runInContext(code,ctx);
 assert(settings.includes('id="refreshAllButton"'));
 assert(settings.includes("if(b.id==='refreshAllButton')await refreshAllMarketData()"));
 console.log('Refresh All: all ranked stocks, selected ETFs and futures; 50-symbol batches, retained quotes, authorization and UI tests passed');
})().catch(e=>{console.error(e);process.exitCode=1;});

// Test real early-close sessions (epoch seconds for Dec 24, 2026).
const open=1798122600,close=1798135200,nextOpen=1798468200;
let clock=(open-60)*1000,refreshRuns=0,calendarLoads=0;
const schedCtx=vm.createContext({Date:{now:()=>clock},Number,Math,Array,document:{hidden:false,addEventListener(){}},window:{addEventListener(){}},setInterval(){},data:{},monitorStatus:null,settingsPanel:{querySelector:()=>null},changeTime:{format:n=>String(n)},signalFeed:'test/',loadUpdateJSON:async()=>{calendarLoads++;return {sessions:[[open,close],[nextOpen,nextOpen+23400]]}}});
vm.runInContext(settings.slice(settings.indexOf('let refreshAllState='),settings.indexOf('function renderRefreshAll()')),schedCtx);
vm.runInContext('async function refreshAllMarketData(auto){if(!auto)throw Error("expected automatic");onRun()}',schedCtx);
schedCtx.onRun=()=>{refreshRuns++};
const check=()=>vm.runInContext('checkRefreshAllSchedule()',schedCtx);
(async()=>{
 await check();assert.equal(refreshRuns,0);assert.equal(calendarLoads,1);
 clock=open*1000;await check();assert.equal(refreshRuns,1);
 clock=(open+1799)*1000;await check();assert.equal(refreshRuns,1);
 clock=(open+1800)*1000;await check();assert.equal(refreshRuns,2);
 schedCtx.document.hidden=true;clock=(open+5400)*1000;await check();assert.equal(refreshRuns,2);
 schedCtx.document.hidden=false;await check();assert.equal(refreshRuns,3);await check();assert.equal(refreshRuns,3);
 clock=close*1000;await check();assert.equal(refreshRuns,3);
 clock=(close+86400)*1000;await check();assert.equal(refreshRuns,3);
 clock=nextOpen*1000;await check();assert.equal(refreshRuns,4);
 assert.equal(vm.runInContext('nextRefreshAllSlot([[1,3601]],1801)',schedCtx),null);
 console.log('30-minute exchange-calendar schedule, catch-up, early close, holiday and duplicate prevention passed');
})().catch(e=>{console.error(e);process.exitCode=1});


// Independent quote-only schedule: no provider or research calls, visible app only,
// extended hours, full refresh satisfies quote cycle, and no overlapping batches.
let quoteClock=1800000000000,quoteRuns=0,fullRuns=0,stampUpdates=0;
const mockReport={total:3,checked:3,cached:3,received:0,cacheOnly:true,retained:0,unavailable:0,error:''};
const qCtx=vm.createContext({
 Date:{now:()=>quoteClock},Number,Math,Array,Set,document:{hidden:false,addEventListener(){}},
 window:{addEventListener(){}},setInterval(){},data:{},saved:new Set(),monitorStatus:null,
 settingsPanel:{querySelector:()=>null},changeTime:{format:n=>String(n)},signalFeed:'test/',
 loadUpdateJSON:async()=>({sessions:[]}),validSchwabSession:t=>!!t,schwabCardSession:'device.token',
 allQuotesRefreshing:false,allQuoteSymbols:()=>['ABC','SPY','/ES'],
 refreshAllSchwabQuotes:async(symbols,progress,cacheOnly)=>{
   assert.equal(cacheOnly,true);assert.equal(symbols.length,3);quoteRuns++;return mockReport;
 },
 loadFundamentalIntelligence:async()=>{},updateFullQuoteStamps:()=>{stampUpdates++}
});
vm.runInContext(settings.slice(settings.indexOf('let refreshAllState='),settings.indexOf('function renderRefreshAll()')),qCtx);
vm.runInContext('async function refreshAllMarketData(auto){if(!auto)throw Error("expected automatic");onFull()}',qCtx);
qCtx.onFull=()=>{fullRuns++};
const qCheck=()=>vm.runInContext('checkMarketRefreshSchedules()',qCtx);
(async()=>{
 await qCheck();assert.equal(quoteRuns,1);assert.equal(fullRuns,0);
 quoteClock+=119999;await qCheck();assert.equal(quoteRuns,1);
 quoteClock+=1;await qCheck();assert.equal(quoteRuns,2);
 qCtx.document.hidden=true;quoteClock+=360000;await qCheck();assert.equal(quoteRuns,2);
 qCtx.document.hidden=false;await qCheck();assert.equal(quoteRuns,3);
 vm.runInContext('refreshAllState.running=true',qCtx);
 quoteClock+=120000;await qCheck();assert.equal(quoteRuns,3);
 vm.runInContext('refreshAllState.running=false',qCtx);
 qCtx.allQuotesRefreshing=true;await qCheck();assert.equal(quoteRuns,3);
 qCtx.allQuotesRefreshing=false;await qCheck();assert.equal(quoteRuns,4);
 // A full refresh records its quote phase to suppress duplicate sync.
 quoteClock+=120000;
 qCtx.mockReport=mockReport;
 vm.runInContext('recordQuoteSyncReport("device",Date.now(),mockReport)',qCtx);
 await qCheck();assert.equal(quoteRuns,4);
 quoteClock+=120000;
 let unblock;
 qCtx.refreshAllSchwabQuotes=async(s,p,c)=>{assert(c);quoteRuns++;await new Promise(r=>{unblock=r});return mockReport;};
 const pending=qCheck();await new Promise(r=>setImmediate(r));
 assert.equal(quoteRuns,5);await qCheck();assert.equal(quoteRuns,5);
 unblock();await pending;
 assert.equal(stampUpdates,5);
 // New authorization must not inherit the previous device's cycle.
 qCtx.schwabCardSession='different.token';
 qCtx.refreshAllSchwabQuotes=async()=>{quoteRuns++;return mockReport};
 await qCheck();assert.equal(quoteRuns,6);
 console.log('2-minute cache-only synchronization: timing, hidden/resume, full refresh deduplication, authorization and overlap tests passed');
})().catch(e=>{console.error(e);process.exitCode=1});
