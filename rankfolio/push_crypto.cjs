// Send RFC 8291 aes128gcm Web Push messages using Node's built-in crypto.
const c=require('node:crypto');
const fs=require('node:fs');
const master=Buffer.from(process.env.RF_PUSH_KEY,'base64');
const data=JSON.parse(fs.readFileSync(0,'utf8'));
const mode=process.argv[2];
const encode=b=>Buffer.from(b).toString('base64url');
const decode=s=>Buffer.from(s,'base64url');
const vapid=c.createECDH('prime256v1');
vapid.setPrivateKey(c.createHmac('sha256',master).update('rankfolio-vapid-v1').digest());
const publicKey=vapid.getPublicKey();
const sealKey=c.createHmac('sha256',master).update('rankfolio-checkpoint-v1').digest();
async function main(){
 if(mode==='worker'){
   const [head,payload,signature]=data.token.split('.');
   const header=JSON.parse(decode(head)),claims=JSON.parse(decode(payload));
   const ref='pbraza07/Stock_ETF-Tracker/.github/workflows/rankfolio_monitor.yml@refs/heads/main';
   if(header.alg!=='RS256'||claims.iss!=='https://token.actions.githubusercontent.com'||claims.aud!=='rankfolio-checkpoint'||claims.workflow_ref!==ref||claims.repository!=='pbraza07/Stock_ETF-Tracker'||claims.ref!=='refs/heads/main'||claims.exp<Date.now()/1000||claims.nbf>Date.now()/1000+10)throw Error();
   const jwks=await fetch('https://token.actions.githubusercontent.com/.well-known/jwks',{signal:AbortSignal.timeout(8000)}).then(r=>r.json());
   const jwk=jwks.keys.find(k=>k.kid===header.kid);
   if(!jwk||!c.verify('RSA-SHA256',Buffer.from(head+'.'+payload),c.createPublicKey({key:jwk,format:'jwk'}),decode(signature)))throw Error();
   return {ok:true};
 }
 if(mode==='config')return {key:encode(publicKey)};
 if(mode==='seal'){
   const iv=c.randomBytes(12), cipher=c.createCipheriv('aes-256-gcm',sealKey,iv);
   const bytes=Buffer.concat([cipher.update(JSON.stringify(data)),cipher.final()]);
   return {sealed:encode(Buffer.concat([iv,cipher.getAuthTag(),bytes]))};
 }
 if(mode==='open'){
   const b=decode(data.sealed), decipher=c.createDecipheriv('aes-256-gcm',sealKey,b.subarray(0,12));
   decipher.setAuthTag(b.subarray(12,28));
   return JSON.parse(Buffer.concat([decipher.update(b.subarray(28)),decipher.final()]).toString());
 }
 const {subscription,notification}=data,url=new URL(subscription.endpoint);
 const key=c.createPrivateKey({key:{kty:'EC',crv:'P-256',d:encode(vapid.getPrivateKey()),x:encode(publicKey.subarray(1,33)),y:encode(publicKey.subarray(33))},format:'jwk'});
 const token=[{typ:'JWT',alg:'ES256'},{sub:'https://rankfolio.onrender.com',aud:url.origin,exp:Math.floor(Date.now()/1000)+3600}].map(o=>encode(JSON.stringify(o))).join('.');
 const jwt=token+'.'+encode(c.sign('sha256',Buffer.from(token),{key,dsaEncoding:'ieee-p1363'}));
 const ephemeral=c.createECDH('prime256v1');const sender=ephemeral.generateKeys(),receiver=decode(subscription.keys.p256dh);
 const ikm=c.hkdfSync('sha256',ephemeral.computeSecret(receiver),decode(subscription.keys.auth),Buffer.concat([Buffer.from('WebPush: info\0'),receiver,sender]),32);
 const salt=c.randomBytes(16),derive=(label,n)=>c.hkdfSync('sha256',ikm,salt,Buffer.from('Content-Encoding: '+label+'\0'),n);
 const cipher=c.createCipheriv('aes-128-gcm',derive('aes128gcm',16),derive('nonce',12));
 const encrypted=Buffer.concat([cipher.update(Buffer.concat([Buffer.from(JSON.stringify(notification)),Buffer.from([2])])),cipher.final(),cipher.getAuthTag()]);
 const header=Buffer.alloc(5);header.writeUInt32BE(4096);header[4]=sender.length;
 const response=await fetch(url,{method:'POST',redirect:'error',signal:AbortSignal.timeout(9000),headers:{Authorization:'vapid t='+jwt+', k='+encode(publicKey),TTL:'600','Content-Encoding':'aes128gcm','Content-Type':'application/octet-stream',Topic:encode(c.createHash('sha256').update(notification.id).digest()).slice(0,32)},body:Buffer.concat([salt,header,sender,encrypted])});
 return {status:response.status};
}
main().then(v=>process.stdout.write(JSON.stringify(v))).catch(()=>{process.exitCode=1});
