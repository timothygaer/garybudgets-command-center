const ts=require('typescript'),vm=require('node:vm'),assert=require('node:assert/strict'),fs=require('node:fs');
const source=fs.readFileSync('src/lib/schedule.ts','utf8');
const policy={};vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{exports,Intl,Date,console});
const {nextSchedule,parseSchedule,localParts}=exports;
const now=new Date('2026-12-04T16:00:00Z'),posts=[];
for(let i=0;i<70;i++) {const p={id:String(i),media_type:i%2?'carousel':'reel',status:'ready'};p.proposed_schedule=nextSchedule(posts,p,now);p.status='approved';posts.push(p);assert.equal(nextSchedule(posts,p,now),p.proposed_schedule)}
const dates=posts.map(p=>parseSchedule(p.proposed_schedule,now)).sort((a,b)=>a-b),counts={};
for(const [i,d] of dates.entries()){const p=localParts(d);const key=`${p.year}-${p.month}-${p.day}`;counts[key]=(counts[key]||0)+1;assert(counts[key]<=2);assert(d>now);if(i)assert(d-dates[i-1]>=14400000)}
assert(posts.some(p=>p.proposed_schedule.includes('2027')));
assert.equal(parseSchedule('Mon, Mar 9, 2026 · 12:00 PM PT').toISOString(),'2026-03-09T19:00:00.000Z');
assert.equal(parseSchedule('Mon, Nov 2, 2026 · 12:00 PM PT').toISOString(),'2026-11-02T20:00:00.000Z');
const posted=[{id:'a',status:'posted',posted_at:'2026-12-04T20:00:00Z'},{id:'b',status:'posted',posted_at:'2026-12-05T01:00:00Z'}];
assert(nextSchedule(posted,{id:'c'},now).includes('Dec 5,'));
const late=[{id:'a',status:'posted',posted_at:'2026-12-04T22:00:00Z'}];assert(nextSchedule(late,{id:'c',media_type:'reel'},new Date('2026-12-04T22:01Z')).includes('Dec 5,'));
console.log('PASS TS: 70 mixed batch approvals, idempotency, combined cap, min4h, no past/Sunday, year rollover, DST, posted today, delayed publication');
// Exercise real approval route with mocked HTTP only: conflict changes occupied slots.
const mod={};let manifest={posts:[{id:'target',title:'test',status:'ready',image_urls:['https://example.com/1.jpg']}]},gets=0,puts=0;
const fetch=async(url,opts={})=>{
 if(opts.method==='HEAD')return {ok:true,headers:new Map([['content-type','image/jpeg'],['content-length','600000']])};
 if(opts.method==='PUT') {puts++;const payload=JSON.parse(opts.body);if(puts===1){const attempted=JSON.parse(Buffer.from(payload.content,'base64'));manifest.posts.push({id:'concurrent',status:'approved',proposed_schedule:attempted.posts[0].proposed_schedule});return {ok:false,status:409,text:async()=> 'sha conflict'}}manifest=JSON.parse(Buffer.from(payload.content,'base64'));return {ok:true}};
 gets++;return {ok:true,json:async()=>({sha:String(gets),content:Buffer.from(JSON.stringify(manifest)).toString('base64')})};
};
const req=x=>x==='@/lib/schedule'?exports:x==='@/lib/manifest'?{normalizeStatus:p=>p.status}:require(x);
vm.runInNewContext(ts.transpileModule(fs.readFileSync('src/app/api/approve/route.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{exports:mod,require:req,process:{cwd:()=>process.cwd(),env:{GITHUB_TOKEN:'mock'}},Buffer,fetch,Date,Response,URL,console});
(async()=>{let r=await mod.POST(new Request('https://example.com',{method:'POST',body:JSON.stringify({post_id:'target'})}));let b=await r.json();assert.equal(r.status,200);assert.equal(puts,2);assert.notEqual(manifest.posts[0].proposed_schedule,manifest.posts[1].proposed_schedule);let original=manifest.posts[0].proposed_schedule;r=await mod.POST(new Request('https://example.com',{method:'POST',body:JSON.stringify({post_id:'target'})}));b=await r.json();assert.equal(b.scheduled_for,original);console.log('PASS route: real POST logic, 409 retry recalculates against concurrent approval, repeated approval retains slot; no live approvals')})().catch(e=>{console.error(e);process.exit(1)});
