import subprocess,time
from pathlib import Path
P=Path(__file__).resolve().parent
ROOT=P.parents[2]
for i in range(1,7):
 out=ROOT/'public/reels/bg/reel-the-violinist-aaca'/f'{i:02}.jpg'
 if out.exists() and out.stat().st_size>500000: continue
 for attempt in range(3):
  result=subprocess.run(['python3',str(P/'generate.py'),'--prompt-file',str(P/'prompts'/f'{i:02}.txt'),'--out',str(out),'--session','chatgpt-web','--timeout','300'])
  if result.returncode==0: break
  if attempt==2: raise SystemExit(f'failed scene {i}')
  time.sleep(120*(attempt+1))
 print(f'BACKGROUND {i}/6 saved',flush=True)
 if i<6: time.sleep(45)
