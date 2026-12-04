import json,subprocess,sys,math,os
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageFilter,ImageOps
P=Path(__file__).resolve().parent; ROOT=P.parents[2]
W,H=1080,1920; FPS=30; DUR=5; SLUG=P.name
F=ROOT/'assets/fonts'; OUT=ROOT/'public/reels/frames'/SLUG; OUT.mkdir(parents=True,exist_ok=True)
QA=P/'qa'; QA.mkdir(exist_ok=True)
SC=json.loads((P/'scenes.json').read_text())['scenes']
BG=ROOT/'public/reels/bg'/SLUG
WHITE=(245,239,226); RED=(218,32,42)
def font(name,n): return ImageFont.truetype(str(F/name),n)
def wrap(text,f,width=860):
 d=ImageDraw.Draw(Image.new('RGB',(1,1))); lines=[]
 for para in text.split('\n'):
  cur=''
  for w in para.split():
   t=(cur+' '+w).strip()
   if cur and d.textlength(t,font=f)>width: lines.append(cur);cur=w
   else:cur=t
  lines.append(cur)
 return lines
layers=[]; bases=[]; reports=[]
for i,s in enumerate(SC,1):
 layer=Image.new('RGBA',(W,H)); d=ImageDraw.Draw(layer); y=0
 kf=font('Roboto-Bold.ttf',36)
 d.text((110,y),s['kicker'],font=kf,fill=WHITE); y+=72
 size=94
 while max(d.textlength(t,font=font('ArchivoBlack-Regular.ttf',size)) for t in s['headline'])>860:size-=2
 hf=font('ArchivoBlack-Regular.ttf',size)
 for text in s['headline']:d.text((110,y),text,font=hf,fill=WHITE);y+=int(size*1.12)
 y+=24;d.rectangle((110,y,250,y+7),fill=RED);y+=50
 bf=font('Roboto-Medium.ttf',44)
 for text in wrap(s['lede'],bf):d.text((110,y),text,font=bf,fill=WHITE);y+=60
 bb=layer.getbbox(); top=240+(1392-(bb[3]-bb[1]))//2
 crop=layer.crop(bb); layer=Image.new('RGBA',(W,H));layer.paste(crop,(bb[0],top));bb=layer.getbbox()
 assert bb[0]>=100 and bb[2]<=980 and bb[1]>=280 and bb[3]<=1592,bb
 layer.save(OUT/f'{i:02}-type.png');layer.getchannel('A').save(OUT/f'{i:02}-mask.png');layers.append(layer)
 base=ImageOps.fit(Image.open(BG/s['bg']).convert('RGB'),(W,H),method=Image.Resampling.LANCZOS);bases.append(base)
 reports.append({'scene':i,'text_bbox':bb,'safe_band':[60,240,1020,1632],'minimum_inset':min(bb[0]-60,1020-bb[2],bb[1]-240,1632-bb[3]),'font_headline':size,'font_body':44,'font_attribution':36})
def frame(i,t):
 base=bases[i]; ease=t*t*(3-2*t)
 # Diverse editing: push, lateral slide, static beat cut, rack focus, slide back, static CTA.
 if i in [0,1,4]:
  z=1+.045*ease if i==0 else 1.055
  cw,ch=W/z,H/z
  x=(W-cw)/2 if i==0 else (W-cw)*(ease if i==1 else 1-ease)
  base=base.crop((int(x),int((H-ch)/2),int(x+cw),int((H+ch)/2))).resize((W,H),Image.Resampling.BICUBIC)
 elif i==3:base=base.filter(ImageFilter.GaussianBlur(3*(1-ease)))
 # Dark gradient + feathered panel under glyphs, fixed text never drifts.
 grad=Image.new('L',(1,H));grad.putdata([int(25+110*abs(y-H/2)/(H/2)) for y in range(H)])
 base=Image.composite(Image.new('RGB',(W,H),(4,5,8)),base,grad.resize((W,H)))
 bb=layers[i].getbbox();mask=Image.new('L',(W,H));md=ImageDraw.Draw(mask)
 md.rounded_rectangle((bb[0]-55,bb[1]-55,bb[2]+55,bb[3]+55),radius=35,fill=225)
 mask=mask.filter(ImageFilter.GaussianBlur(45));base=Image.composite(Image.new('RGB',(W,H),(4,5,8)),base,mask)
 base=base.convert('RGBA');base.alpha_composite(layers[i]);return base.convert('RGB')
for i in range(6):
 im=frame(i,.5);im.save(OUT/f'{i+1:02}.png')
 # Contrast at opaque text interiors against nearby rendered background.
 m=layers[i].getchannel('A'); vals=[]
 def lum(rgb):
  a=[v/255 for v in rgb];a=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in a];return .2126*a[0]+.7152*a[1]+.0722*a[2]
 for y in range(280,1592,5):
  for x in range(100,980,5):
   if m.getpixel((x,y))>245 and min(im.getpixel((x,y)))>180:
    near=[im.getpixel((xx,yy)) for xx,yy in [(x-12,y),(x+12,y),(x,y-12),(x,y+12)] if m.getpixel((xx,yy))<5]
    if near:vals.append((lum(im.getpixel((x,y)))+.05)/(max(lum(v) for v in near)+.05))
 reports[i]['contrast_samples']=len(vals);reports[i]['contrast_min']=min(vals) if vals else None
 assert vals and min(vals)>=8,reports[i]
(QA/'layout.json').write_text(json.dumps(reports,indent=2))
# Normalized exact dimensions for Instagram carousels. No text overlay or editing.
for p in (ROOT/'public/images/scout-1796318746902-1').glob('*.png'):
 im=Image.open(p).convert('RGB');im.resize((1080,1350),Image.Resampling.LANCZOS).save(p)
def montage(paths,out,size):
 tw,th=size;m=Image.new('RGB',(tw*2,th*3),(15,15,18))
 for i,p in enumerate(paths):m.paste(ImageOps.fit(Image.open(p).convert('RGB'),size),(i%2*tw,i//2*th))
 m.save(out,quality=94)
montage([ROOT/'public/images/scout-1796318746902-1'/f'{i}.png' for i in range(1,7)],QA/'carousel-montage.jpg',(540,675))
montage([OUT/f'{i:02}.png' for i in range(1,7)],QA/'reel-montage.jpg',(540,960))
frame(5,.5).save(ROOT/'public/reels'/f'{SLUG}-cover.jpg',quality=95)
if '--render' not in sys.argv:print('Composed frames, masks, montage and layout QA');sys.exit()
music=json.loads((P/'music-selection.json').read_text())['file']
output=ROOT/'public/reels'/f'{SLUG}.mp4'
cmd=['ffmpeg','-y','-v','warning','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1920','-r','30','-i','pipe:0','-ss','12','-i',music,'-filter_complex','[1:a]atrim=duration=30,asetpts=PTS-STARTPTS,loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:d=0.5,afade=t=out:st=28.5:d=1.5[a]','-map','0:v','-map','[a]','-vf','scale=in_range=full:out_range=full','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuvj420p','-color_range','pc','-colorspace','bt470bg','-color_primaries','bt470bg','-color_trc','bt709','-c:a','aac','-b:a','160k','-ar','44100','-ac','2','-t','30','-movflags','+faststart',str(output)]
with (QA/'render.log').open('w') as log:
 proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=log)
 for i in range(6):
  for n in range(FPS*DUR):proc.stdin.write(frame(i,n/(FPS*DUR-1)).tobytes())
  print('Rendered scene',i+1,flush=True)
 proc.stdin.close();assert proc.wait()==0
print(output)
