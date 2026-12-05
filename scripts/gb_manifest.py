"""Fresh-SHA, field-scoped manifest writes; never replay stale whole files."""
import os, json, base64, subprocess, re
from pathlib import Path
import requests
URL='https://api.github.com/repos/timothygaer/garybudgets-command-center/contents/manifest.json'
def headers():
    token=os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if not token:
        env=Path.home()/'garybudgets/scripts/github_env'
        for line in env.read_text().splitlines():
            key,sep,value=line.removeprefix('export ').partition('=')
            if key.strip() in ('GITHUB_TOKEN','GH_TOKEN'): token=value.strip().strip('\"\'')
    if not token: raise RuntimeError('GitHub credential missing')
    return {'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json'}
def fetch_manifest():
    r=requests.get(URL,headers=headers(),params={'ref':'main'},timeout=30);r.raise_for_status();d=r.json()
    return json.loads(base64.b64decode(d['content'])),d['sha']
def update_manifest(apply,message):
    for attempt in range(5):
        m,sha=fetch_manifest();apply(m)
        content=base64.b64encode((json.dumps(m,indent=2,ensure_ascii=False)+'\n').encode()).decode()
        r=requests.put(URL,headers=headers(),json={'message':message,'content':content,'sha':sha,'branch':'main'},timeout=30)
        if r.status_code in (409,422): continue
        r.raise_for_status()
        actual,_=fetch_manifest()
        return actual
    raise RuntimeError('Concurrent manifest writes exhausted retries')
def persist_local_delta(repo,message):
    repo=Path(repo)
    base=json.loads(subprocess.check_output(['git','show','HEAD:manifest.json'],cwd=repo))
    local=json.loads((repo/'manifest.json').read_text())
    previous={p['id']:p for p in base['posts']}
    changes={p['id']:{k:v for k,v in p.items() if previous.get(p['id'],{}).get(k)!=v} for p in local['posts']}
    allowed={'status','posted_at','instagram_url','instagram_media_id','stuck','stuck_at','attempt_count','last_error','last_attempt_at'}
    if any(set(delta)-allowed for delta in changes.values()): raise RuntimeError('Refusing non-publisher field changes')
    def apply(m):
        for p in m['posts']:
            delta=changes.get(p['id'],{})
            if delta:
                # Failure bookkeeping must not undo a concurrent user approval/skip.
                if delta.get('status')!='posted' and (p.get('approved_at')!=previous[p['id']].get('approved_at') or p.get('skipped')!=previous[p['id']].get('skipped')): continue
                p.update(delta)
    actual=update_manifest(apply,message)
    # Restore ONLY our manifest delta, then fast-forward. Unrelated files untouched.
    subprocess.run(['git','restore','--source=HEAD','--','manifest.json'],cwd=repo,check=True)
    git_sync(repo)
    return True

def git_sync(repo):
    # Concurrent cron fetches overwrite FETCH_HEAD, making `git pull` report
    # "Cannot fast-forward to multiple branches". Never merge FETCH_HEAD.
    commands = [
        ['git','fetch','--no-write-fetch-head','origin','refs/heads/main:refs/remotes/origin/main'],
        ['git','merge','--ff-only','refs/remotes/origin/main'],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=repo, timeout=60, capture_output=True, text=True)
        if result.returncode:
            detail = re.sub(r'https://[^/@\s]+@', 'https://[redacted]@', result.stderr)
            detail = re.sub(r'(gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)', '[redacted]', detail)
            raise RuntimeError('GIT_SYNC ' + command[1] + ' exit ' + str(result.returncode) + ': ' + detail[-2000:])
