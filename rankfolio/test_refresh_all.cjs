'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(__dirname+'/app.js','utf8');
const settings=fs.readFileSync(__dirname+'/market_tools.js','utf8');
const now=Date.now(),calls=[],rendered=[];
const stocks=Object.fromEntries(Array.from({length:103},(_,i)=>['S'+i,{}]));
const snapshot={stocks,funds:{SPY:{},CAT:{fromCatalog:true},OTHER:{fromCatalog:true}},futures:{ES:{},NQ:{},YM:{}}};
const ctx=vm.createContext({assert,now,snapshot,calls,rendered,console,AbortSignal,setTimeout:(f)=>{f();return 0;},fetch:async(url,options)=>{
 assert.match(url,/^https:\/\/quotes.test\/api\/schwab\/card-(quotes|cache)$/);
 if(url.endsWith('/card-cache'))return {ok:true,json:async()=>({})};
 assert.equal(options.method,'POST');const batch=JSON.parse(options.body);calls.push(batch);
 return {ok:true,status:200,headers:{get:()=>null},json:async()=>Object.fromEntries(batch.filter(s=>s!=='S0'&&s!=='S1').map(s=>[s,{price:101,at:now,change:1,market:{previous:100}}]))};
}});
const code=src.slice(src.indexOf('const schwabCardPrices='),src.indexOf('let schwabCardSession='))+
src.slice(src.indexOf('const schwabCardToken='),src.indexOf('function rememberSchwabSession'))+
'let schwabCardSession="a".repeat(64)+"."+(Math.floor(Date.now()/1000)+1000)+"."+"b".repeat(64), allQuotesRefreshing=false,schwabCardRequest=false,schwabCardProblem="";'+
'const schwabCardsOrigin="https://quotes.test",schwabCardEligible=()=>true,renderSchwabCards=b=>rendered.push(b),scheduleQuotes=()=>{},localStorage={setItem(){},getItem(){return null}},rememberSchwabSession=()=>{};'+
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
