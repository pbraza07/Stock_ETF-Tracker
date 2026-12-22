'use strict';
// Private quote transport only; no account activity or trading commands.
const readline=require('node:readline');
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
let stream,token,socket,ready=false,wanted=[],active='',counter=0,last=Date.now();
const emit=value=>process.stdout.write(JSON.stringify(value)+'\n');
function send(service,command,parameters){socket.send(JSON.stringify({requests:[{service,command,requestid:String(++counter),parameters,SchwabClientCustomerId:stream.schwabClientCustomerId,SchwabClientCorrelId:stream.schwabClientCorrelId}]}));}
function subscribe(){
 if(!ready)return;
 const signature=wanted.join(','); if(active===signature)return; active=signature;
 for(const [service,fields,keys] of [
  ['LEVELONE_EQUITIES','0,1,2,3,4,5,8,10,11,12,17,18,34,35,42',wanted.filter(s=>!s.startsWith('/'))],
  ['LEVELONE_FUTURES','0,1,2,3,4,5,8,10,11,12,13,14,18,19,20,23',wanted.filter(s=>s.startsWith('/'))]
 ])if(keys.length)send(service,'SUBS',{keys:keys.join(','),fields});
}
function start(input){
 stream=input.stream;token=input.accessToken;wanted=input.symbols;
 const url=new URL(stream.streamerSocketUrl);
 if(url.protocol!=='wss:'||url.username||url.password||url.port||!['streamer-api.schwab.com','streamer-api.schwabapi.com'].includes(url.hostname))return process.exit(1);
 socket=new WebSocket(url);
 socket.addEventListener('open',()=>send('ADMIN','LOGIN',{Authorization:token,SchwabClientChannel:stream.schwabClientChannel,SchwabClientFunctionId:stream.schwabClientFunctionId}));
 socket.addEventListener('message',event=>{
  last=Date.now();let message;try{message=JSON.parse(event.data)}catch{return}
  for(const r of message.response||[]){
   if(r.service==='ADMIN'&&r.command==='LOGIN'){if(r.content?.code!==0)return process.exit(2);ready=true;emit({status:'connected'});subscribe();}
   else if(r.content?.code!==0)emit({status:'subscription rejected'});
  }
  for(const item of message.data||[]){
   if(!['LEVELONE_EQUITIES','LEVELONE_FUTURES'].includes(item.service))continue;
   for(const row of item.content||[])if(wanted.includes(row.key))emit({service:item.service,row});
  }
 });
 socket.addEventListener('close',()=>process.exit(0));socket.addEventListener('error',()=>process.exit(1));
 setInterval(()=>{if(Date.now()-last>70000)process.exit(1)},10000).unref();
 // Rotate using the shared token refresh path; no unbounded process lifetime.
 setTimeout(()=>process.exit(0),24*60*1000).unref();
}
rl.on('line',line=>{try{const input=JSON.parse(line);if(!socket)start(input);else if(Array.isArray(input.symbols)){wanted=input.symbols;subscribe()}}catch{process.exit(1)}});
rl.on('close',()=>process.exit(0));
