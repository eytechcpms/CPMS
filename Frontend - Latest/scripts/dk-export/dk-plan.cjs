const fs=require('fs'),path=require('path');const [out,base]=process.argv.slice(2);
(async()=>{const r=await fetch(base+'/api/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({username:'md',password:process.env.DK_PW})});const cookie=r.headers.getSetCookie().map(c=>c.split(';')[0]).join('; ');
const get=async p=>{const x=await fetch(base+p,{headers:{cookie}});return [x.ok,await x.text()]};
for(const pr of ['aarohan','prakash','urja'])for(const m of ['2026-11','2026-12']){const [ok,b]=await get(`/api/cc/plan?project=${pr}&month=${m}`);console.log(ok?'ok':'FAIL',pr,m,ok?b.length:b.slice(0,90));if(ok){fs.mkdirSync(path.join(out,'plan'),{recursive:true});fs.writeFileSync(path.join(out,'plan',`${pr}-${m}.json`),b)}}
const [ok,b]=await get('/api/cc/scoreboard?period=year');if(ok)fs.writeFileSync(path.join(out,'scoreboard','year.json'),b);console.log('year',ok);
})();
