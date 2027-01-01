const fs=require('fs');const path=require('path');const { chromium }=require('playwright');
const base=__dirname;
const layout=fs.readFileSync(path.join(process.cwd(),'original/rankfolio-dist/index.html'),'utf8');
const market=JSON.parse(fs.readFileSync(path.join(process.cwd(),'original/rankfolio-dist/market.json'),'utf8'));
const assert=require('assert');
(async()=>{
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
for(const [role,width] of [['reader',1280],['admin',1280],['reader',390]]){
const page=await browser.newPage({viewport:{width,height:900}});const errors=[],actual=[],paths=[];
page.on('pageerror',e=>errors.push(e.message));page.on('console',msg=>{if(msg.type()==='error'&&errors.length<20)errors.push(msg.text())});
await page.route('**/*',async route=>{
 const u=new URL(route.request().url());
 if(u.hostname==='rankfolio.onrender.com'&&['/','/auth.css','/auth.js'].includes(u.pathname)){
  const file=u.pathname==='/'?'index.html':u.pathname.slice(1);
  return route.fulfill({status:200,contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html',body:fs.readFileSync(path.join(base,file))});
 }
 if(u.hostname==='rankfolio-auth-api.onrender.com'){
  paths.push(u.pathname);
  if(route.request().method()==='OPTIONS')return route.fulfill({status:204,headers:{'Access-Control-Allow-Origin':'https://rankfolio.onrender.com','Access-Control-Allow-Methods':'GET, POST, OPTIONS','Access-Control-Allow-Headers':'Authorization, Content-Type'}});
  const headers={'Access-Control-Allow-Origin':'https://rankfolio.onrender.com'};
  const data=u.pathname==='/v1/login'?{token:'a'.repeat(43),username:role,role}:u.pathname==='/v1/me'?{username:role,role}:u.pathname==='/v1/layout'?{html:layout}:u.pathname==='/v1/market/market.json'?market:u.pathname==='/v1/scorecard/open'?{orders:[{symbol:'ISRG',strategy:'V2',entry_price:430,mark_price:438,pnl_pct:1.86,mark_status:'latest'}]}:u.pathname==='/v1/admin/users'?{users:[]}:u.pathname==='/v1/admin/logins'?{logins:[]}:u.pathname==='/v1/quotes'?{quotes:[]}:{};
  return route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(data)});
 }
 actual.push(route.request().url());return route.fulfill({status:403,body:'blocked mock request'});
});
await page.addInitScript(()=>{try{localStorage.setItem('rankfolio-schwab-auto-probe',String(Date.now()))}catch{}});await page.goto('https://rankfolio.onrender.com/');assert(await page.locator('#login').isVisible());assert(!(await page.locator('#workspace').isVisible()));
await page.locator('[name=username]').fill(role);await page.locator('[name=password]').fill('secure-demo');await page.getByRole('button',{name:'Sign in'}).click();
if(role==='reader')await page.locator('#workspace').waitFor({state:'visible',timeout:20000});
const frame=role==='reader'?page.frameLocator('#dashboard'):page;
try {await frame.locator('#heading').waitFor({state:'visible',timeout:15000});}
catch(e){console.log("diagnostic",JSON.stringify({role,width,frameBox:await page.locator('#dashboard').boundingBox(),srcdocLength:await page.locator('#dashboard').getAttribute('srcdoc').then(x=>x?.length),frames:page.frames().map(f=>f.url()),paths,errors,frameBody:await frame.locator('body').innerText({timeout:1000}).then(x=>x.slice(0,500)).catch(()=>null)}));throw e}
await frame.locator('[data-open]').first().waitFor({state:'visible',timeout:20000});
const count=await frame.locator('[data-open]').count();assert(count>0);if(role==='reader')assert.equal(await page.locator('#manage').isVisible(),false);
if(role==='reader'){
 assert.equal(await frame.locator('[data-nav-group=account]').first().isVisible(),false);
 assert.equal(await frame.locator('[data-save]').first().isVisible(),false);
 assert.equal(actual.filter(u=>u.includes('/api/schwab/')).length,0);
 await page.getByRole('button',{name:'Current orders'}).click();await page.getByText('ISRG',{exact:true}).last().waitFor({state:'visible'});await page.getByRole('button',{name:'Close',exact:true}).click();
}else{
 await page.locator('[data-nav-group=account]:visible').first().click();await page.locator('[data-rf-manage]:visible').first().click();await page.getByRole('heading',{name:'Login history'}).waitFor({state:'visible'});await page.getByRole('button',{name:'Close',exact:true}).click();
}
console.log(role,'cards',count,'requests',paths.slice(0,10),'browser errors',errors.slice(0,8),'external mocked',actual.slice(0,5));
if(role==='admin'){await page.locator('[data-nav-group=account]:visible').first().click().catch(()=>{});if(!(await page.locator('[data-rf-logout]:visible').count()))await page.locator('[data-nav-group=account]:visible').first().click();await page.locator('[data-rf-logout]:visible').first().click()}else await page.getByRole('button',{name:'Sign out'}).click();await page.locator('#login').waitFor({state:'visible'});assert(!(await page.locator('#workspace').isVisible()));await page.close();
}await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
