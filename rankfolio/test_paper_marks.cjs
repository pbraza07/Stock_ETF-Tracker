'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync(process.argv[2]||__dirname+'/market_tools.js','utf8');
const slice=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b,src.indexOf(a)));
const money=n=>n.toFixed(2),changeTime={format:String},performancePercent=String;
const {markPaperRows,paperPL,summarizePerformance,periodPL,paperMarks}=eval(
 slice('function markPaperRows','async function loadV3Performance')+
 slice('const completedPerformance','function performancePercent')+
 '({markPaperRows,paperPL,summarizePerformance,periodPL,paperMarks})');
const row=i=>({status:'open',id:String(i),symbol:'A'+i,entryPrice:100,entryAt:100});
const d={rows:Array.from({length:30},(_,i)=>row(i)),v4:{rows:[row(55)]}};
const closed={status:'target',netReturn:1,symbol:'A0'};
d.rows.push(...Array(9).fill(closed));
const q={price:105,at:120000,realtime:true};
markPaperRows(d,null,{A0:q,A1:{...q,at:50000},A2:{...q,price:0},A55:q},125);
const stats=()=>summarizePerformance(d.rows);
assert.equal(stats().marked,1);
assert.equal(stats().closed,9);
assert.equal(closed.netReturn,1);
assert.ok(d.v4.rows[0].netReturn>0);
assert.match(paperPL(stats()).note,/1\/30/);
assert.equal(paperPL(stats()).pct,'');
assert.equal(paperPL(stats()).combined,(900+10000*(105*.9995/100.05-1)).toFixed(2));
const retry={rows:[row(0)]};
markPaperRows(retry,d,{},130);
assert.equal(retry.rows[0].netReturn,d.rows[0].netReturn);
assert.equal(paperPL(summarizePerformance([row(3)])).open,'Awaiting prices');
assert.equal(paperPL(summarizePerformance([closed])).combined,'100.00');
assert.equal(periodPL({opened:2,missingMarks:1,openPL:-50}),'-50.00 (partial · 1 unpriced)');
const settingsOpen=true,settingsView='entryPerformance',document={hidden:false},schwabCardSession='dev.token',validSchwabSession=()=>true,schwabCardsOrigin='',currentV3Performance=()=>null;
let batches=[];
const fetch=async(url,r)=>{const keys=JSON.parse(r.body);batches.push(keys.length);return {ok:true,json:async()=>Object.fromEntries(keys.map(k=>[k,q]))}};
(async()=>{const data={rows:Array.from({length:61},(_,i)=>row(i))};await paperMarks(data,'dev');assert.deepEqual(batches,[50,11]);assert.equal(summarizePerformance(data.rows).marked,61);console.log('Paper mark tests passed')})().catch(e=>{console.error(e);process.exitCode=1});
