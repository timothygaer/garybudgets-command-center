"""Verify deployed bytes, then register only this pair, never approve."""
import base64,copy,hashlib,json,subprocess,time,urllib.request
from pathlib import Path
from datetime import datetime,timezone
P=Path(__file__).resolve().parent;ROOT=P.parents[2];QA=P/'qa';BASE='https://garybudgets-command-center.vercel.app';API='repos/timothygaer/garybudgets-command-center/contents/manifest.json'
c=json.loads((P/'content.json').read_text()); ids=[c['carousel_id'],c['reel_id']]
def get():
 d=json.loads(subprocess.check_output(['gh','api',API]));return d,json.loads(base64.b64decode(d['content']))
assets=json.loads((QA/'asset-hashes.json').read_text());evidence=[]
for a in assets:
 url=BASE+'/'+a['path'].removeprefix('public/')
 with urllib.request.urlopen(url) as r:data=r.read();typ=r.headers.get('Content-Type');status=r.status
 sha=hashlib.sha256(data).hexdigest();assert sha==a['sha256'] and len(data)==a['bytes']
 assert typ.startswith('image/jpeg' if url.endswith('.jpg') else 'video/mp4' if url.endswith('.mp4') else 'image/png')
 evidence.append(dict(a,url=url,http=status,content_type=typ,live_sha256=sha,match=True))
(QA/'live-assets.json').write_text(json.dumps(evidence,indent=2))
for attempt in range(5):
 file,before=get();m=copy.deepcopy(before);targets=[p for p in m['posts'] if p['id'] in ids];assert len(targets)==2
 for p in targets:
  assert not p.get('approved_at') and p['status']=='ready' and not p.get('posted_at'), 'Changed approval state: abort'
  reel=p['id']==ids[1]
  p.update(status='ready',approved_at=None,approved_by=None,proposed_schedule=None,original_schedule=None,caption=c['reel_caption' if reel else 'carousel_caption'],hashtags='',media_type='reel' if reel else 'carousel',has_images=True,images_built_at=datetime.now(timezone.utc).isoformat(),image_urls=[] if reel else [BASE+f'/images/{ids[0]}/{i}.png' for i in range(1,7)],image_file_names=[] if reel else [f'{i}.png' for i in range(1,7)],image_file_ids=[],video_url=BASE+'/reels/reel-the-violinist-aaca.mp4' if reel else None,cover_url=BASE+'/reels/reel-the-violinist-aaca-cover.jpg' if reel else None,confidence_reason='User-authorized attributed single-source Variety reporting; independent artifact QA passed.',title='The Violinist wins two Asian Academy Creative Awards — according to Variety'+(' (Reel)' if reel else ''))
  if reel:
   scenes=json.loads((P/'scenes.json').read_text())['scenes'];p['slides']=[dict(slide=i,heading='\n'.join(s['headline']),text=s['kicker']+'\n'+s['lede'],prompt_summary=(P/'prompts'/f'{i:02}.txt').read_text()) for i,s in enumerate(scenes,1)]
  else:p['slides']=[dict(s,prompt_summary=(P/'carousel-prompts'/f'{s["slide"]:02}.txt').read_text()) for s in c['slides']]
 assert [p for p in before['posts'] if p['id'] not in ids]==[p for p in m['posts'] if p['id'] not in ids]
 payload=dict(message='build: register Violinist pair ready for user review (unapproved)',sha=file['sha'],content=base64.b64encode(json.dumps(m,indent=2,ensure_ascii=False).encode()).decode(),branch='main')
 r=subprocess.run(['gh','api','--method','PUT',API,'--input','-'],input=json.dumps(payload),text=True,capture_output=True)
 if r.returncode==0:
  result=json.loads(r.stdout);_,after=get();assert after==m
  (QA/'registration.json').write_text(json.dumps(dict(commit=result['commit']['sha'],attempts=attempt+1,unrelated_posts_unchanged=True,post_count=len(after['posts']),targets=targets),indent=2));print('Registered',result['commit']['sha']);break
 if not any(code in r.stderr for code in ('409','422')):raise RuntimeError(r.stderr)
 time.sleep(2*(attempt+1))
else:raise RuntimeError('Five SHA retries exhausted')
q=json.load(urllib.request.urlopen(BASE+'/api/queue'));live=[p for p in q['queue'] if p['id'] in ids];assert len(live)==2
for p in live:
 expected=next(t for t in targets if t['id']==p['id'])
 for k in ('status','caption','image_urls','video_url','cover_url','proposed_schedule','approved_at'):
  assert p.get(k)==expected.get(k),(p['id'],k)
(QA/'live-queue-after.json').write_text(json.dumps(live,indent=2));print('All eight asset hashes and both live queue entries verified')
