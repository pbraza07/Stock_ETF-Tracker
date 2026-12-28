'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(__dirname+'/market_tools.js','utf8');
const section=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
const ctx={Intl,Date,rankfolioLocale:'en-US',entryFrames:['1H','1D','30M','15M','1W','1Mo'],changeTime:new Intl.DateTimeFormat('en-US'),esc:String,money:n=>Number.isFinite(n)?'$'+n.toFixed(2):'—',settingsTabs:()=>'',settingsPanel:{},schwabCardSession:'device.token',validSchwabSession:s=>!!s,schwabCardsOrigin:'https://example.invalid'};
vm.createContext(ctx);
vm.runInContext(section("let entryPerformanceView=","const entryPerformanceDialog=")+section("function performanceScores(","function performanceExitStrategy(")+section("function performanceExitStrategy(","function performanceOrderDetails(")+section("function scorecardFill(","function loadEntryPerformance("),ctx);
vm.runInContext(`
entryPerformanceData={rows:[
 {symbol:'AAA',cohort:'v1-live',status:'target',netReturn:1,entryAt:100,exitAt:200,publishedAt:90,entryPrice:100,exitPrice:101},
 {symbol:'BBB',cohort:'live',entryRules:'six-frame-v2',status:'open',netReturn:-2,entryPrice:100,entryAt:100,publishedAt:90,markPrice:99.5,markAt:120}
],costBps:10};
v3PerformanceData={enabled:true,rows:[
 {symbol:'CCC',cohort:'v3-paper',entryRules:'v3-composite-1',status:'target',netReturn:1.5,entryPrice:100,entryAt:100,exitAt:200,publishedAt:90,compositeScore:88,exitPrice:101.6},
 {symbol:'DDD',cohort:'v3-paper',status:'open',netReturn:-.5,entryPrice:100,entryAt:100,publishedAt:90,markPrice:99.5,markAt:120}
]};
v3PerformanceData.v4={enabled:true,rows:[{symbol:'EEE',cohort:'v4-paper',entryRules:'v4-precision-1',status:'target',netReturn:1.7,entryPrice:100,entryAt:100,exitAt:200,publishedAt:90,compositeScore:81,exitPrice:101.8}]};
v3PerformanceDevice='device';
`,ctx);
const result=vm.runInContext("summarizePerformance(scorecardStrategies(scorecardRows(),'paper').v3.rows)",ctx);
assert.equal(result.realized,150);assert.equal(result.unrealized,-50);assert.equal(result.open,1);assert.equal(result.closed,1);
assert.equal(vm.runInContext("Object.keys(scorecardStrategies(scorecardRows(),'historical')).length",ctx),0);
vm.runInContext("entryPerformanceView='paper';renderEntryPerformance()",ctx);
assert.match(ctx.settingsPanel.innerHTML,/V3 · Advanced composite/);assert.match(ctx.settingsPanel.innerHTML,/Combined \$100\.00/);
assert.match(ctx.settingsPanel.innerHTML,/data-metric-strategy="v3"/);
assert.match(ctx.settingsPanel.innerHTML,/V3 88\/100/);
assert.match(ctx.settingsPanel.innerHTML,/data-metric-strategy="v4"/);
assert.match(ctx.settingsPanel.innerHTML,/V4 · AI Precision/);
assert.match(ctx.settingsPanel.innerHTML,/Combined \$170\.00/);
vm.runInContext("schwabCardSession='different.token';renderEntryPerformance()",ctx);
assert.doesNotMatch(ctx.settingsPanel.innerHTML,/CCC|DDD|EEE/);assert.doesNotMatch(ctx.settingsPanel.innerHTML,/Private paper trading|V3 · Advanced composite/);
// Empty/legacy report sections, invalid fills and duplicate skipped signals are not rendered.
vm.runInContext(`
entryPerformanceData.rows.push(
 {symbol:'OLD',cohort:'historical',status:'target',entryPrice:100,entryAt:100,exitPrice:101,exitAt:200,publishedAt:90,netReturn:1},
 {symbol:'BAD',cohort:'comparison',entryRules:'six-frame-v2',status:'target',entryPrice:100,entryAt:100,publishedAt:90,netReturn:1},
 {symbol:'SKIP',cohort:'live',entryRules:'six-frame-v2',status:'skippedOpen',publishedAt:120},
 {symbol:'UNKNOWN',cohort:'live',status:'target',entryPrice:100,entryAt:100,exitPrice:101,exitAt:200,publishedAt:90,netReturn:1}
);
renderEntryPerformance();
`,ctx);
assert.doesNotMatch(ctx.settingsPanel.innerHTML,/Historical backtest|70\+ comparison|OLD|BAD|SKIP|UNKNOWN|NaN/);
assert.equal(vm.runInContext("entryPerformanceView",ctx),'live');
vm.runInContext(`entryPerformanceData.rows.push({symbol:'VALID',cohort:'comparison',entryRules:'six-frame-v2',status:'open',entryPrice:100,entryAt:100,publishedAt:90,netReturn:3});entryPerformanceView='comparison';renderEntryPerformance()`,ctx);
assert.match(ctx.settingsPanel.innerHTML,/70\+ comparison/);
assert.match(ctx.settingsPanel.innerHTML,/VALID/);
assert.match(ctx.settingsPanel.innerHTML,/Awaiting prices/);
assert.doesNotMatch(ctx.settingsPanel.innerHTML,/V1 · Previous three timeframes|BAD|NaN/);
console.log('V3/V4 and scorecard visibility integration tests passed');

