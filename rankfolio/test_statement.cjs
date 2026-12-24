'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync(__dirname+'/schwab_live_view.js','utf8');
class El{
 constructor(){this.children=[];this.dataset={};this.style={};this.value='';this.selectedOptions=[{text:'All'}]}
 append(...kids){this.children.push(...kids)}
 replaceChildren(...kids){this.children=kids;this.firstChild=kids[0]}
 closest(){return this}
 querySelectorAll(){return cols}
 click(){this.clicked=true} setAttribute(){} removeAttribute(){} addEventListener(){} add(){}
}
const cols=Array.from({length:12},()=>new El()),dom={},element=k=>dom[k]??=new El(),document={createElement:()=>new El()},refresh=new El(),window={print(){window.printed=true}};
const Option=class{},dollars=String,tradeTime=String,profit=r=>r.net;
const percent=new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2,signDisplay:'exceptZero'});
let list,classes,count;
function fill(k,rows,message,columns,cellClass){list=rows;classes=cellClass;count=columns}
eval(src.slice(src.indexOf('const yearPick='),src.indexOf('async function load()'))+`
firstMonth='2025-12';lastMonth='2026-01';
const items=[-5,10,3].map((net,i)=>({net,netPct:net*2,grossPct:net+.05,gross:net+.05,buyIds:[String(i)],sellIds:['x'],entryPrice:1,exitPrice:1,symbol:'ABC',strategy:'V1',shares:1,exitFill:'2026-01-0'+(i+1)+'T02:00:00Z'}));
recent=items;
cache.set('2026-01',items.slice(1));cache.set('2025-12',[items[0]]);
assert.equal(exitDay(items[0]),'2025-12-31');
assert.equal(bucketKey('2026-01-01','week'),'2025-12-29');
for(const [mode,n] of Object.entries({day:3,week:1,month:2,year:2})){
 groupPick.value=mode;statement();assert.equal(element('bars').children.length,n);
}
assert.equal(list.length,3);
assert.equal(element('metrics').children[3].children[1].textContent,'$8.00');
headers[1].firstChild.onclick();assert.equal(list[0][1],-5);
headers[1].firstChild.onclick();assert.equal(list[0][1],10);
assert.equal(count,12);
assert.equal(list[0][2],'+20% net');assert.equal(classes(0,1),'pnl-gain');assert.equal(classes(0,2),'pnl-gain');
headers[2].firstChild.onclick();assert.equal(list[0][2],'-10% net');assert.equal(classes(0,1),'pnl-loss');assert.equal(classes(0,2),'pnl-loss');
headers[2].firstChild.onclick();assert.equal(list[0][2],'+20% net');
assert.equal(returnLabel({net:null,grossPct:-1.25}),'-1.25% gross');
assert.equal(returnLabel({net:0,netPct:0}),'0% net');assert.equal(pnlClass(0),'');
assert.equal(returnLabel({net:1}), '—');
yearPick.value='2026';monthPick.value='01';statement();assert.equal(list.length,2);
const pdf=makeStatementPDF(items,'net','All years / all months','week','Complete history');
assert.equal(Buffer.from(pdf).subarray(0,8).toString(),'%PDF-1.4');
fs.writeFileSync('/tmp/rankfolio-statement-test.pdf',pdf);
element('export').onclick();assert(element('pdf-link').href.startsWith('blob:'));assert.equal(element('pdf-link').hidden,false);
console.log('Statement controls passed');`);


