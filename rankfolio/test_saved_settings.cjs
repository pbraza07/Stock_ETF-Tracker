const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(__dirname+'/market_tools.js','utf8');
const panel={dataset:{},isConnected:true},payload={connection:{reconnectRequired:false,estimatedExpiresAt:Date.now()/1000+3600,lastVerifiedAt:Date.now()/1000,alertsBound:true},sectors:['Finance','Utilities'],saved:{mode:'dollars',dollars:1234.56,shares:5,live:true,versions:['V1'],v3_live:false,v4_live:true,v3_sim:true,v4_sim:false,sectors:['Finance'],symbols:['GE'],portfolio_risk_enabled:true,v2_dollars:5000,v2_max_exposure:20000,v2_max_positions:4}};
const ctx={window:{addEventListener(){}},document:{addEventListener(){}},setInterval(){},settingsOpen:true,settingsView:'trading',settingsPanel:{querySelector:()=>panel},esc:String,data:{stocks:{}},validSchwabSession:Boolean,schwabCardSession:'first.key',schwabCardsOrigin:'https://example.invalid',AbortSignal,fetch:async()=>({ok:true,json:async()=>payload,headers:{get:()=>null}})};
vm.createContext(ctx);
vm.runInContext(src.slice(src.indexOf('let savedSettingsSequence='),src.indexOf('let entryTrackerSector=')),ctx);
(async()=>{
 await ctx.refreshSavedSettings();
 assert.match(panel.innerHTML,/1,234.56/);assert.match(panel.innerHTML,/Schwab Connection Manager/);assert.match(panel.innerHTML,/Renewal alerts registered/);assert.match(panel.innerHTML,/5,000.00/);assert.match(panel.innerHTML,/20,000.00/);assert.match(panel.innerHTML,/settings#v2-risk/);assert.match(panel.innerHTML,/Portfolio sizing active/);assert.match(panel.innerHTML,/V1, V4/);assert.match(panel.innerHTML,/checked> Finance/);assert.match(panel.innerHTML,/disabled> Utilities/);
 Object.assign(payload.saved,{mode:'shares',portfolio_risk_enabled:false,versions:['V2'],live:false,v4_live:false,sectors:payload.sectors});
 await ctx.refreshSavedSettings();
 assert.match(panel.innerHTML,/5 whole shares/);assert.match(panel.innerHTML,/Standard order sizing active/);assert.match(panel.innerHTML,/switch · Off/);assert.match(panel.innerHTML,/checked> Select all sectors/);
 ctx.fetch=async()=>{ctx.schwabCardSession='second.key';return {ok:true,json:async()=>payload}};
 await ctx.refreshSavedSettings();assert.doesNotMatch(panel.innerHTML,/5 whole shares/);
 ctx.fetch=async()=>({status:401,ok:false});await ctx.refreshSavedSettings();assert.match(panel.innerHTML,/Connect Schwab/);
 assert.doesNotMatch(src,/rankfolio-trade-preferences-v1|Order router inactive/);
 console.log('Saved settings tests passed')
})().catch(e=>{console.error(e);process.exitCode=1});
