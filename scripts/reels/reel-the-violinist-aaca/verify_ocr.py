import json,subprocess,re,hashlib
from pathlib import Path
P=Path(__file__).resolve().parent;ROOT=P.parents[2];QA=P/'qa';QA.mkdir(exist_ok=True)
content=json.loads((P/'content.json').read_text());scenes=json.loads((P/'scenes.json').read_text())['scenes']
def norm(t):return re.sub(r'[^a-z0-9]','',t.lower())
results=[]
for kind in ['carousel','reel']:
 paths=[ROOT/'public/images/scout-1796318746902-1'/f'{i}.png' if kind=='carousel' else ROOT/'public/reels/frames/reel-the-violinist-aaca'/f'{i:02}.png' for i in range(1,7)]
 if not all(p.exists() for p in paths):continue
 for i,p in enumerate(paths):
  raw=subprocess.check_output(['/Users/dit/.hermes/cache/scratch/gb-ocr',str(p)],text=True)
  d=json.loads(raw);n=norm(' '.join(d['lines']))
  if kind=='carousel':s=content['slides'][i];expected=(s['heading']+'\n'+s['text']).split('\n')
  else:s=scenes[i];expected=[s['kicker'],*s['headline'],*s['lede'].split('\n')]
  missing=[line for line in expected if norm(line) not in n]
  results.append({'kind':kind,'scene':i+1,'file':str(p.relative_to(ROOT)),'recognized':d['lines'],'missing':missing,'passed':not missing,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(QA/'ocr.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
assert len(results)==12 and all(r['passed'] for r in results),'OCR gate failed or incomplete'
