const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync(process.argv[2]||'schwab_live_view.js','utf8');
eval(src.slice(src.indexOf('function retainQuotes'),src.indexOf('const refresh ='))+
`const old={ABC:{price:100,change:1,at:1000},XYZ:{price:50,change:-2,at:1000}};
const result=retainQuotes(old,{ABC:{price:101,change:2,at:2000},XYZ:{price:null,at:2000}},3000);
assert.equal(result.ABC.price,101);assert.equal(result.XYZ.price,50);assert(result.XYZ.retained);
assert.equal(retainQuotes(result,{},4000).ABC.price,101);
assert.equal(retainQuotes(result,{ABC:{price:1,change:-99,at:500}},4000).ABC.price,101);
assert.equal(retainQuotes(result,{ABC:{price:102,change:null,at:3000}},4000).ABC.price,101);
console.log('Private live quote retention passed');`);
