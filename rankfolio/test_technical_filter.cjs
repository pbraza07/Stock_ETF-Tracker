const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const app=fs.readFileSync(__dirname+'/app.js','utf8'),market=fs.readFileSync(__dirname+'/market_tools.js','utf8');
const scores={AAA:85,BBB:86,CCC:84,DDD:null,EEE:15,FFF:16,GGG:31,HHH:70,III:69,JJJ:30};
const ctx=vm.createContext({pct:String,money:String,yieldPercent:String,dividendAmount:String,dividendFrequency:String,scoreReadings:symbol=>[['1H',{score:scores[symbol]}]],formatScore:String,
 techFilter:'all',etfsOpen:false,$:id=>({value:id==='technicalFilter'?ctx.techFilter:'technicalHigh'})});
vm.runInContext(market.slice(market.indexOf('function scoreGrade('),market.indexOf('function scoreReadings(')),ctx);
vm.runInContext(market.slice(market.indexOf('function technicalScore('),market.indexOf('function scoreBox(')),ctx);
vm.runInContext(app.slice(app.indexOf('const cagrPeriods='),app.indexOf('function modelRows(')),ctx);
for(const [score,category] of [[0,'strongSell'],[15,'strongSell'],[16,'sell'],[30,'sell'],[31,'neutral'],[69,'neutral'],[70,'buy'],[84,'buy'],[85,'strongBuy'],[100,'strongBuy']]){
 ctx.score=score;ctx.category=category;
 assert.equal(vm.runInContext('technicalGradeMatches(score,category)',ctx),true);
}
assert.equal(vm.runInContext("technicalGradeMatches(85,'above85')",ctx),false);
assert.equal(vm.runInContext("technicalGradeMatches(86,'above85')",ctx),true);
assert.equal(vm.runInContext("technicalGradeMatches(null,'unrated')",ctx),true);
assert.equal(vm.runInContext("technicalGradeMatches(null,'strongSell')",ctx),false);
assert.equal(vm.runInContext("technicalGradeMatches(null,'all')",ctx),true);
ctx.rows=Object.keys(scores).map(symbol=>({symbol}));ctx.stocks=Object.fromEntries(Object.keys(scores).map(symbol=>[symbol,{}]));
assert.equal(vm.runInContext("sortRows(rows,stocks,'technicalHigh').map(r=>r.symbol).join(',')",ctx),'BBB,AAA,CCC,HHH,III,GGG,JJJ,FFF,EEE,DDD');
assert.equal(vm.runInContext("sortRows(rows,stocks,'technicalLow').map(r=>r.symbol).join(',')",ctx),'EEE,FFF,JJJ,GGG,III,HHH,CCC,AAA,BBB,DDD');
ctx.techFilter='strongBuy';assert.equal(vm.runInContext('technicalFilterEnabled()',ctx),true);
ctx.etfsOpen=true;assert.equal(vm.runInContext('technicalFilterEnabled()',ctx),false);
assert.match(app,/technicalFilterEnabled\(\)\)visible=visible\.filter/);
assert.match(app,/!technicalFilterEnabled\(\)&&/);
assert.match(market,/sorting=\$\('ordering'\)\.value\.startsWith\('technical'\)\|\|technicalFilterEnabled\(\)/);
console.log('Technical grade filter: boundaries, strict above 85, missing data, ascending/descending, ETF isolation and refresh wiring passed.');
