const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync(__dirname+'/app.js','utf8');
const memory=new Map();
const ctx=vm.createContext({Date,Math,Number,localStorage:{getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v)}});
vm.runInContext(code.slice(code.indexOf('function optionFresh('),code.indexOf('let rfOptionDialog')),ctx);
const now=1700000000000, chain={realtime:true,referenceFresh:true,retrievedAt:now,interestRate:4};
const put={kind:'PUT',multiplier:100,dte:30,strike:95,bid:2.5,ask:2.6,iv:25,volume:100,openInterest:500,at:now};
let m=ctx.optionMetrics(put,100,chain,now);
assert.equal(m.premium,250);assert.equal(m.collateral,9500);assert.equal(m.breakeven,92.5);assert.equal(m.maxLoss,9250);assert.equal(m.maxGain,250);assert.ok(Math.abs(m.yieldPct-2.631578947)<1e-6);assert.ok(Math.abs(m.buffer-7.5)<1e-6);assert.ok(m.score>0&&m.score<=100);
m=ctx.optionMetrics({...put,kind:'CALL',strike:105},100,chain,now);
assert.equal(m.collateral,10000);assert.equal(m.maxLoss,9750);assert.equal(m.maxGain,750);assert.equal(m.breakeven,97.5);
assert.equal(ctx.optionMetrics(put,100,{...chain,realtime:false},now).rankState,'indicative');
assert.equal(ctx.optionMetrics({...put,at:now-180000},100,chain,now).rankState,'indicative');
assert.equal(ctx.optionMetrics({...put,iv:null},100,chain,now).probability,null);
assert.equal(ctx.optionMetrics({...put,ask:1},100,chain,now),null);
assert.equal(ctx.optionMetrics({...put,strike:105},100,chain,now),null);
console.log('Options calculation tests passed');

assert.ok(ctx.optionMetrics({...put,at:now-180000},100,chain,now).issues.some(x=>x.includes('Contract quote')));
assert.ok(ctx.optionMetrics(put,100,{...chain,referenceFresh:false},now).issues.some(x=>x.includes('Underlying')));
const referenceCtx=vm.createContext({Number,Date,schwabCard:()=>({price:99,at:now-180000,retained:true,realtime:true})});
vm.runInContext(code.slice(code.indexOf('function optionFresh('),code.indexOf('function optionNormal('))+code.slice(code.indexOf('function optionReference('),code.indexOf('function showOptionResearch(')),referenceCtx);
const ref=referenceCtx.optionReference({underlying:100,underlyingAt:now,realtime:true},'ABC',now);
assert.equal(ref.spot,100);assert.equal(ref.fresh,true);
assert.ok(code.includes('refresh:manual'));assert.ok(code.includes('Refresh ranks'));assert.ok(code.includes('loadOptionResearch(false,true)'));
console.log('Options rank refresh and stale-reference tests passed');

const verified={...put,symbol:'ABC  271231P00095000'};
const fresh=ctx.optionMetrics(verified,100,chain,now);
assert.equal(fresh.rankState,'live');
for(const [contract,source] of [
 [verified,{...chain,referenceFresh:false}],
 [verified,{...chain,realtime:null}],
 [verified,{...chain,retrievedAt:now-180000}],
 [verified,{...chain,refreshFailed:true}],
 [{...verified,at:null},chain],
 [{...verified,at:now+10000},chain],
 [{...verified,at:now-180000},chain],
]){
 const indicative=ctx.optionMetrics(contract,100,source,now);
 assert.equal(indicative.rankState,'indicative');assert.equal(indicative.score,fresh.score);
}
for(const contract of [{...verified,iv:null},{...verified,volume:null},{...verified,openInterest:null},{...verified,volume:-1}]){
 const unavailable=ctx.optionMetrics(contract,100,chain,now);
 assert.equal(unavailable.rankState,'unranked');assert.equal(unavailable.score,null);
}
assert.equal(ctx.optionMetrics(verified,100,{...chain,interestRate:null},now).rankState,'unranked');
assert.equal(ctx.optionMetrics({...verified,volume:0,openInterest:0},100,chain,now).rankState,'live');
const records=ctx.readOptionRankHistory(now);
assert.equal(ctx.rememberOptionRank(records,verified,fresh,{at:now-1000},chain,now),true);
assert.equal(records[verified.symbol].at,now-1000);
ctx.saveOptionRankHistory(records,now);
const loaded=ctx.readOptionRankHistory(now+300000);
assert.equal(loaded[verified.symbol].score,fresh.score);
const indicative=ctx.optionMetrics({...verified,at:now-180000},100,chain,now);
assert.equal(ctx.rememberOptionRank(loaded,verified,indicative,{at:now},chain,now),false);
assert.equal(loaded[verified.symbol].at,now-1000);
assert.equal(ctx.rememberOptionRank(loaded,verified,fresh,{at:now-2000},chain,now),false);
assert.equal(Object.keys(ctx.readOptionRankHistory(now+15*86400000)).length,0);
assert.equal(ctx.optionRankLabel(indicative),'Indicative rank');
assert.equal(ctx.optionRankLabel(fresh),'Live rank');
console.log('Live, indicative, unranked, recovery and historical freshness tests passed');
