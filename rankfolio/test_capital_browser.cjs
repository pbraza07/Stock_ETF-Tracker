const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{}),args:['--no-sandbox']});
 const base={symbol:'ABC',strategy:'V2',shares:1,entryPrice:100,exitPrice:101,entryFill:'2026-12-18T16:00:00Z',targetFill:null,buyIds:['1'],sellIds:['2'],gross:1,net:.89,grossCost:100,netCost:100.10,grossPct:1,netPct:.89};
 const rows=[{...base,exitFill:'2026-12-22T16:00:00Z'},{...base,buyIds:['3'],sellIds:['4'],exitFill:'2026-12-23T02:00:00Z',gross:-2,net:-2.1,grossCost:200,netCost:200.02},{...base,buyIds:['5'],sellIds:['6'],exitFill:'2026-12-28T16:00:00Z',grossCost:300,netCost:300.03}];
 for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   let useGross=false;const reportRows=()=>useGross?rows.map(r=>({...r,net:null,netCost:null,netPct:null})):rows;
   const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.route('https://rankfolio-quotes.onrender.com/**',async route=>{
     const u=new URL(route.request().url());
     if(u.pathname.endsWith('/script.js'))return route.fulfill({contentType:'text/javascript',body:fs.readFileSync(path.join(__dirname,'schwab_live_view.js'))});
     if(u.pathname.endsWith('/snapshot'))return route.fulfill({json:{retrievedAt:1798560000000,ledgerAt:1798560000,quotes:{},trades:[],activity:{positions:[],orders:[],balances:{},completed:reportRows(),pending:[]}}});
     if(u.pathname.endsWith('/statement'))return route.fulfill({json:{first:'2026-12',current:'2026-12',month:'2026-12',completed:reportRows(),pending:[],limited:false}});
     if(u.pathname==='/api/schwab/live-data')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(__dirname,'schwab_live_view.html'))});
     return route.fulfill({status:404});
   });
   await page.goto('https://rankfolio-quotes.onrender.com/api/schwab/live-data');
   await page.locator('#metrics').getByText('$600.15',{exact:true}).waitFor();
   const table=page.locator('#period-capital-rows');
   const summaries=table.locator('tr.period-summary');
   assert.equal(await summaries.count(),2);assert((await table.innerText()).includes('$300.12'));
   assert((await page.locator('#bars').innerText()).includes('Capital: $300.12'));
   assert((await summaries.first().innerText()).includes('-0.40%'));
   const stocks=summaries.first().getByRole('button',{name:'View stocks for 2026-12-22'});
   await stocks.click();
   const detail=table.locator('.period-stock-detail').first();
   assert(await detail.isVisible());assert((await detail.innerText()).includes('ABC'));
   assert((await detail.innerText()).includes('$300.12'));
   assert((await detail.innerText()).includes('-0.40%'));
   await summaries.first().getByRole('button',{name:'Hide stocks for 2026-12-22'}).click();
   assert(!(await detail.isVisible()));
   assert.equal(await page.locator('#completed tr').first().locator('td').count(),13);
   assert((await page.locator('#completed').innerText()).includes('$100.10 net'));
   for(const [p,n] of [['week',2],['month',1],['year',1]]){
     await page.locator('#sg').selectOption(p);
     assert.equal(await summaries.count(),n);
     assert((await table.innerText()).includes(p==='week'?'$300.12':'$600.15'));
   }
   await page.locator('#completed-orders th').filter({hasText:'Capital invested'}).last().locator('button').click();
   assert((await page.locator('#completed tr').first().innerText()).includes('$100.10 net'));
   await summaries.first().getByRole('button',{name:'View stocks for 2026'}).click();
   assert(await table.locator('.period-stock-detail').first().isVisible());
   await page.locator('#sg').selectOption('month');
   assert(!(await table.locator('.period-stock-detail').first().isVisible()));
   useGross=true;
   await page.reload();
   await page.getByRole('columnheader',{name:'Gross %',exact:true}).waitFor();
   assert((await summaries.first().innerText()).includes('-0.33%'));
   assert.equal(errors.length,0,errors.join(';'));
   await page.close();
 }
 await browser.close();console.log('Desktop and iPhone mocked capital report passed: tiles, chart, table, four periods, sorting.');
})().catch(e=>{console.error(e);process.exit(1)});
