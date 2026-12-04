import json,subprocess,re,hashlib
from pathlib import Path
from PIL import Image,ImageOps
P=Path(__file__).resolve().parent;ROOT=P.parents[2];QA=P/'qa';V=ROOT/'public/reels/reel-the-violinist-aaca.mp4';C=V.with_name('reel-the-violinist-aaca-cover.jpg')
def run(cmd):return subprocess.check_output(cmd,text=True)
tech=json.loads(run(['python3',str(ROOT/'scripts/gb_agents/reel_qa.py'),'--check',str(V),'--cover',str(C),'--json']));(QA/'technical.json').write_text(json.dumps(tech,indent=2));assert tech['passed']
probe=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(V)]));(QA/'ffprobe.json').write_text(json.dumps(probe,indent=2))
v=next(x for x in probe['streams'] if x['codec_type']=='video');a=next(x for x in probe['streams'] if x['codec_type']=='audio')
assert (v['width'],v['height'],v['r_frame_rate'],v['color_range'],v['color_space'])==(1080,1920,'30/1','pc','bt470bg')
assert a['sample_rate']=='44100' and a['channels']==2 and float(probe['format']['duration'])==30
r=subprocess.run(['ffmpeg','-hide_banner','-i',str(V),'-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],capture_output=True,text=True,check=True)
m=re.search(r'\{\s*"input_i".*?\}',r.stderr,re.S);assert m
loud=json.loads(m.group());(QA/'audio.json').write_text(json.dumps(loud,indent=2));assert -18<float(loud['input_i'])<-14 and float(loud['input_tp'])<=-1
paths=[]
for i in range(6):
 p=QA/f'rendered-{i+1:02}.jpg';subprocess.run(['ffmpeg','-y','-v','error','-ss',str(5*i+2.5),'-i',str(V),'-frames:v','1','-q:v','2',str(p)],check=True);paths.append(p)
m=Image.new('RGB',(1080,2880))
for i,p in enumerate(paths):m.paste(Image.open(p).resize((540,960)),(i%2*540,i//2*960))
m.save(QA/'rendered-montage.jpg',quality=95)
# OCR actual encoded midframes as well as pristine source frames.
scenes=json.loads((P/'scenes.json').read_text())['scenes'];res=[]
def norm(t):return re.sub('[^a-z0-9]','',t.lower())
for i,p in enumerate(paths):
 d=json.loads(run(['/Users/dit/.hermes/cache/scratch/gb-ocr',str(p)]));text=norm(' '.join(d['lines']));s=scenes[i]
 missing=[t for t in [s['kicker'],*s['headline'],*s['lede'].split('\n')] if norm(t) not in text]
 res.append({'scene':i+1,'recognized':d['lines'],'missing':missing})
(QA/'rendered-ocr.json').write_text(json.dumps(res,indent=2));assert all(not x['missing'] for x in res)
files=[*sorted((ROOT/'public/images/scout-1796318746902-1').glob('*.png')),V,C]
assert len(files)==8
(QA/'asset-hashes.json').write_text(json.dumps([{'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in files],indent=2))
print(json.dumps({'technical':tech['passed'],'encoded_frames_ocr':len(res),'audio_integrated_lufs':loud['input_i'],'true_peak':loud['input_tp'],'assets':len(files),'video_bytes':V.stat().st_size},indent=2))
