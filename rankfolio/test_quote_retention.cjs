'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(process.argv[2]||__dirname+'/app.js','utf8');
const mem=new Map(),localStorage={getItem:k=>mem.get(k),setItem:(k,v)=>mem.set(k,v)};
const t=Date.parse('2026-12-23T19:00:00Z'),device='a'.repeat(64);
const context=vm.createContext({assert,localStorage,t,device,console});
vm.runInContext(src.slice(src.indexOf('const schwabCardPrices='),src.indexOf('let schwabCardSession='))+
src.slice(src.indexOf('const schwabCardToken='),src.indexOf('function rememberSchwabSession'))+
'let schwabCardSession=device+"."+(Math.floor(Date.now()/1000)+1000)+"."+"b".repeat(64);'+
src.slice(src.indexOf('function mergeStreamQuote'),src.indexOf('async function refreshSchwabStream'))+
`
const old={price:100,at:t,change:0,realtime:true,market:{previous:100,bid:99,ask:101},fundamentals:{peRatio:10}};
const next={price:101,at:t+1000,change:1,realtime:true,market:{previous:100}};
for(const missing of [undefined,{}, {price:null,at:t+2000,change:null},{price:102,at:null,change:2}]){
 const held=mergeRestQuote(old,missing,t+5000);assert.equal(held.price,100);assert.equal(held.change,0);assert.equal(held.at,t);assert(held.retained);
}
const fresh=mergeRestQuote(old,next,t+5000);assert.equal(fresh.price,101);assert.equal(fresh.change,1);assert.equal(fresh.fundamentals.peRatio,10);assert.equal(fresh.liquidityAt,null);assert(!fresh.retained);
assert.equal(mergeRestQuote(fresh,old,t+5000).price,101);
assert.equal(mergeRestQuote(old,{price:102,at:t+2000},t+5000).price,100);
assert.equal(mergeRestQuote(old,{price:102,at:t+2000,market:{previous:100}},t+5000).change,2.0000000000000018);
const tick=mergeStreamQuote(fresh,{realtime:true,price:102,at:t+2000},t+5000);assert.equal(tick.price,102);assert.equal(tick.liquidityAt,null);assert.equal(tick.market.bid,99);
assert.equal(mergeRestQuote(tick,next,t+5000).price,102);
assert.equal(mergeStreamQuote(tick,{realtime:true,price:103,at:t+86400000},t+86400001),null);
schwabCardPrices.set('ABC',{value:old,checked:1});saveSchwabQuoteCache();schwabCardPrices.clear();loadSchwabQuoteCache('different');assert.equal(schwabCardPrices.size,0);loadSchwabQuoteCache(device);assert.equal(schwabCardPrices.get('ABC').value.price,100);assert(schwabCardPrices.get('ABC').value.retained);assert.equal(schwabCardPrices.get('ABC').checked,0);
`,context);
console.log('Quote retention and device cache passed');
