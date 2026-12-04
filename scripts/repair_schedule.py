"""Repair only unsafe approved schedules using a fresh-SHA transaction.
No approvals, publishing, captions or assets are changed. Default is dry-run.
"""
import argparse,json,copy,os,subprocess
from pathlib import Path
from datetime import datetime,timezone
from gb_schedule import *
from gb_manifest import fetch_manifest,update_manifest

def repair(m, now):
    before=copy.deepcopy(m)
    pending=sorted([p for p in m['posts'] if active(p)],key=lambda p:(parse_schedule(p.get('proposed_schedule') or p.get('original_schedule'),now) or now,p.get('approved_at',''),p['id']))
    kept=[p for p in m['posts'] if posted(p)]
    deferred=[]
    for p in pending:
        dt=parse_schedule(p.get('proposed_schedule') or p.get('original_schedule'),now)
        if dt and dt>now and dt.hour in DAY_SLOTS[dt.weekday()] and dt.minute==0 and available(dt,occupied(kept)):
            kept.append(p)
        else: deferred.append(p)
    for p in deferred:
        p['proposed_schedule']=fmt_schedule(next_slot(kept,now,p));kept.append(p)
    changes=[]
    for a,b in zip(before['posts'],m['posts']):
        delta={k for k in set(a)|set(b) if a.get(k)!=b.get(k)}
        assert delta<= {'proposed_schedule'},(a['id'],delta)
        if delta: changes.append({'id':a['id'],'before':a.get('proposed_schedule'),'after':b['proposed_schedule']})
    return changes

def table(m,now):
    rows=[]
    for p in m['posts']:
        dt=iso(p['posted_at']) if posted(p) and p.get('posted_at') else parse_schedule(p.get('proposed_schedule') or p.get('original_schedule'),now) if active(p) else None
        if dt and dt.date()>=now.astimezone(PT).date(): rows.append({'id':p['id'],'title':p['title'],'status':p['status'],'format':'reel' if reel(p) else p.get('media_type','carousel'),'local':dt.isoformat(),'day':str(dt.date()),'time':dt.strftime('%H:%M'),'timezone':str(PT)})
    rows.sort(key=lambda r:r['local']);days={}
    for r in rows: days.setdefault(r['day'],[]).append(r)
    assertions=[]
    for day,items in days.items():
        times=[iso(r['local']) for r in items];gaps=[(b-a).total_seconds()/3600 for a,b in zip(times,times[1:])]
        assert len(items)<=2 and all(g>=4 for g in gaps),day
        assert times[0].weekday()!=6
        assertions.append({'day':day,'count':len(items),'spacing_hours':gaps,'max2_pass':True,'min4h_pass':True})
    return {'as_of':now.isoformat(),'scheduled_count':sum(active(p) for p in m['posts']),'rows':rows,'daily_assertions':assertions}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');ap.add_argument('--evidence',required=True);args=ap.parse_args()
    out=Path(args.evidence);out.mkdir(parents=True,exist_ok=True)
    if not os.environ.get('GITHUB_TOKEN'):os.environ['GITHUB_TOKEN']=subprocess.check_output(['gh','auth','token'],text=True).strip()
    now=datetime.now(timezone.utc);before,sha=fetch_manifest();(out/'manifest-before.json').write_text(json.dumps(before,indent=2));(out/'sha-before.txt').write_text(sha)
    def apply(m):
        # Called anew on each SHA retry; concurrent approvals/content remain intact.
        (out/'transaction-before.json').write_text(json.dumps(m,indent=2))
        changes=repair(m,datetime.now(timezone.utc));table(m,now)
        (out/'changes.json').write_text(json.dumps(changes,indent=2))
    if args.apply: after=update_manifest(apply,'fix: enforce combined two-post Pacific schedule')
    else: after=copy.deepcopy(before);apply(after)
    (out/'manifest-after.json').write_text(json.dumps(after,indent=2));report=table(after,now)
    (out/'schedule.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()
