"""Shared Pacific scheduling policy and final cross-format publish gate."""
import re, json, os, fcntl
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import contextmanager
PT = ZoneInfo('America/Los_Angeles')
DAY_SLOTS = {0: (12,18), 1: (12,18), 2: (12,19), 3: (9,18), 4: (12,17), 5: (12,17), 6: ()}

def parse_schedule(s, now=None):
    if not s: return None
    now = now or datetime.now(PT)
    for fmt in ('%a, %b %d, %Y · %I:%M %p PT', '%a, %b %d · %I:%M %p PT'):
        try:
            dt = datetime.strptime(s, fmt)
            if '%Y' not in fmt: dt = dt.replace(year=now.astimezone(PT).year)
            return dt.replace(tzinfo=PT)
        except ValueError: pass
    return None

def fmt_schedule(dt):
    dt=dt.astimezone(PT)
    return f'{dt:%a}, {dt:%b} {dt.day}, {dt.year} · {dt.hour%12 or 12}:{dt.minute:02d} {dt:%p} PT'

def posted(p): return bool(p.get('posted_at') or p.get('instagram_media_id') or p.get('instagram_url') or p.get('status')=='posted')
def active(p): return not posted(p) and not p.get('stuck') and not p.get('skipped') and bool(p.get('approved_at') or p.get('status')=='approved')
def reel(p): return p.get('media_type')=='reel' or bool(p.get('video_url')) or p.get('build_type')=='reel'
def iso(s):
    # Graph returns +0000; Python 3.10 requires +00:00.
    value = re.sub(r'([+-]\d{2})(\d{2})$', r'\1:\2', s.replace('Z', '+00:00'))
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError('Timezone required: ' + s)
    return dt.astimezone(PT)

def occupied(posts, exclude=None):
    result=[]
    for p in posts:
        if p.get('id')==exclude: continue
        if posted(p):
            if p.get('posted_at'): result.append(iso(p['posted_at']))
        elif active(p):
            d=parse_schedule(p.get('proposed_schedule') or p.get('original_schedule'))
            if d: result.append(d)
    return result

def available(dt, times):
    return dt.weekday()!=6 and sum(t.astimezone(PT).date()==dt.astimezone(PT).date() for t in times)<2 and all(abs((dt-t).total_seconds())>=14400 for t in times)

def next_slot(posts, now, target):
    times=occupied(posts,target.get('id'))
    for offset in range(370):
        day=now.astimezone(PT).date()+timedelta(days=offset)
        slots=DAY_SLOTS[day.weekday()]
        if reel(target): slots=tuple(reversed(slots))
        for hour in slots:
            dt=datetime(day.year,day.month,day.day,hour,tzinfo=PT)
            if dt>now and available(dt,times): return dt
    raise RuntimeError('No safe slot available')

def publish_allowed(post, media, now):
    if not active(post): return False
    scheduled=parse_schedule(post.get('proposed_schedule') or post.get('original_schedule'),now)
    if not scheduled or scheduled>now or scheduled.astimezone(PT).date()!=now.astimezone(PT).date(): return False
    times=[iso(m['timestamp']) for m in media if m.get('timestamp')]
    return available(now,times)

@contextmanager
def publish_gate(post_id, token, repo):
    """Both publishers serialize final publish and check LIVE IG, not stale flags.
    A durable local reservation also fails closed on ambiguous network failures.
    """
    import requests
    from gb_manifest import fetch_manifest
    root=Path.home()/'garybudgets'
    with open(root/'cadence.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        manifest,_=fetch_manifest()
        post=next(p for p in manifest['posts'] if p['id']==post_id)
        r=requests.get('https://graph.instagram.com/v21.0/me/media',params={'fields':'id,timestamp','limit':100,'access_token':token},timeout=30)
        r.raise_for_status(); data=r.json()
        if 'data' not in data: raise RuntimeError('Cannot verify live posting cadence')
        now=datetime.now(timezone.utc)
        ledger=root/'cadence-reservations.json'
        entries=json.loads(ledger.read_text()) if ledger.exists() else []
        # Entries protect against IG list propagation delay and ambiguous publishes.
        recent=[e for e in entries if now-iso(e['timestamp'])<timedelta(hours=24)]
        media=data['data']
        for e in recent:
            if not any(abs((iso(m['timestamp'])-iso(e['timestamp'])).total_seconds())<300 for m in media): media.append(e)
        if not publish_allowed(post,media,now): raise RuntimeError('CADENCE_HOLD: max 2/day, min 4 hours, Mon-Sat and due today required')
        recent.append({'id':post_id,'timestamp':now.isoformat()})
        temporary=ledger.with_suffix('.new');temporary.write_text(json.dumps(recent));temporary.replace(ledger)
        yield
