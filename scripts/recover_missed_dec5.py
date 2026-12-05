"""Explicitly authorized Dec 5 recovery. Dry-run default; schedule-only CAS."""
import copy,json,sys
from datetime import datetime,timedelta
from pathlib import Path
import requests
from gb_manifest import fetch_manifest,update_manifest
from gb_schedule import PT,iso,active,posted,parse_schedule,fmt_schedule,available,DAY_SLOTS,occupied
SELECTED='scout-1796318746902-1-reel'
REMAINING='scout-1791597991718-2-reel'

def plan(m,media,now):
    assert now.astimezone(PT).date().isoformat()=='2026-12-05', 'Recovery authorized for Dec 5 only'
    posts=m['posts']; byid={p['id']:p for p in posts}
    assert active(byid[SELECTED]) and active(byid[REMAINING])
    assert not any('violinist' in p.get('caption','').lower() for p in media), 'Potential duplicate: reconcile first'
    actual=[iso(p['timestamp']) for p in media]
    slot=now.astimezone(PT).replace(second=0,microsecond=0)
    assert available(slot,actual), 'Not safe now; do not publish'
    pending=[p for p in posts if active(p) and p['id'] not in (SELECTED,REMAINING)]
    today=sorted([p for p in pending if parse_schedule(p.get('proposed_schedule') or p.get('original_schedule')).date()==slot.date()],key=lambda p:parse_schedule(p.get('proposed_schedule') or p.get('original_schedule')))
    displaced=[]; times=actual+[slot]
    for p in today:
        t=parse_schedule(p.get('proposed_schedule') or p.get('original_schedule'))
        if t<=now or not available(t,times): displaced.append(p)
        else: times.append(t)
    changes={SELECTED:fmt_schedule(slot)}
    moving={p['id'] for p in displaced}|{SELECTED,REMAINING}
    times=actual+[slot]+[parse_schedule(p.get('proposed_schedule') or p.get('original_schedule')) for p in pending if p['id'] not in moving]
    for p in [byid[REMAINING]]+displaced:
        found=None
        for offset in range(370):
            day=now.astimezone(PT).date()+timedelta(days=offset)
            for hour in DAY_SLOTS[day.weekday()]:
                dt=datetime(day.year,day.month,day.day,hour,tzinfo=PT)
                if dt>now and available(dt,times): found=dt;break
            if found: break
        assert found
        changes[p['id']]=fmt_schedule(found);times.append(found)
    return changes

def main():
    token=(Path.home()/'garybudgets/scripts/ig_token.txt').read_text().split('=',1)[1].strip()
    r=requests.get('https://graph.instagram.com/v21.0/me/media',params={'fields':'id,caption,timestamp,permalink','limit':100,'access_token':token},timeout=30)
    r.raise_for_status(); response=r.json();assert not response.get('paging',{}).get('next'), 'Pagination needs explicit reconciliation'
    media=response['data'];before,sha=fetch_manifest(); now=datetime.now(PT)
    changes=plan(before,media,now)
    print(json.dumps({'sha':sha,'now':now.isoformat(),'changes':changes},indent=2))
    if '--apply' not in sys.argv:return
    expected={p['id']:p for p in before['posts']}
    def apply(m):
        # Recompute on every fresh SHA; reject concurrent changes to our targets.
        fresh=plan(m,media,now)
        assert fresh==changes, 'Concurrent scheduling change: rerun dry-run'
        for p in m['posts']:
            if p['id'] in changes:
                assert p==expected[p['id']], 'Concurrent target edit: stop'
                p['proposed_schedule']=changes[p['id']]
    actual=update_manifest(apply,'repair: authorized Dec 5 one-reel test and missed-slot recovery')
    actual_byid={p['id']:p for p in actual['posts']}
    for pid,value in changes.items():
        wanted=copy.deepcopy(expected[pid]);wanted['proposed_schedule']=value
        assert actual_byid[pid]==wanted, 'Schedule-only readback mismatch'
    print('VERIFIED schedule-only CAS changes',json.dumps(changes))
if __name__=='__main__':main()
