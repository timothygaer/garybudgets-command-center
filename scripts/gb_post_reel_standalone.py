#!/usr/bin/env python3
"""
Hardened standalone reel poster for Gary Budgets — runs on the Oracle VM.

REEL-ONLY. Refuses to run for carousel/image posts (media_type must be "reel"),
so it can never touch the carousel publishing path.

Design (reliable + does NOT interfere with carousels):
  * IG work (create container -> poll FINISHED -> publish -> permalink) runs
    with NO lock held, so it never blocks the 15-min carousel cron.
  * Resume pattern: state files under /tmp, so a network blip or restart picks
    up where it left off instead of re-creating a container.
  * The only manifest.json write ("mark posted") is a SHORT, lock-protected
    pull-apply-commit-push — identical discipline to gb-publish.py, so there is
    no lost update / no Oracle-clobbers-GitHub. If that write fails, the
    reconciler marks the reel posted by caption within 15 min.

Usage (on VM):  python3 gb_post_reel_standalone.py <post_id>
"""
import sys, os, json, time, datetime, urllib.parse, requests, fcntl, subprocess
from gb_schedule import reel, publish_gate, active, iso
from gb_manifest import fetch_manifest, update_manifest

IG_ID = "17841414649666554"
BASE = "https://graph.instagram.com/v21.0/" + IG_ID
# Container STATUS lookups are node-level: /v21.0/<container_id>, NOT /v21.0/<IG_ID>/<id>.
# Prepending IG_ID returns {"error": "Tried accessing nonexisting field (id)"} which the old
# code silently swallowed (status_code missing -> kept "IN_PROGRESS") and the poster polled for
# 2h and never published. Fixed 2026-11-24.
NODE = "https://graph.instagram.com/v21.0/"
TOKEN_PATH = os.path.expanduser("~") + "/garybudgets/scripts/ig_token.txt"
REPO_DIR = os.path.expanduser("~") + "/garybudgets/repo"
MANIFEST = REPO_DIR + "/manifest.json"
SLUG = None
AUTO_LOCK = "/tmp/gb-publish-auto.lock"   # same lock the carousel cron uses


def token():
    raw = open(TOKEN_PATH).read()
    return raw.split("=", 1)[1].strip()


def state_path(kind):
    if kind == 'publish_started':
        return os.path.expanduser(f'~/garybudgets/gb_{SLUG}_{kind}.txt')
    return f"/tmp/gb_{SLUG}_{kind}.txt"


def write_state(kind, val):
    temporary = state_path(kind) + '.new'
    with open(temporary, "w") as f:
        f.write(str(val))
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, state_path(kind))


def read_state(kind):
    try:
        return open(state_path(kind)).read().strip()
    except Exception:
        return None


def find_post():
    m, _ = fetch_manifest()
    for p in m.get("posts", []):
        if p.get("id") == sys.argv[1]:
            return p
    return None


def create_container(post, tok):
    caption = (post.get("caption", "") + "\n\n" + post.get("hashtags", "")).strip()
    body = {"media_type": "REELS", "video_url": post["video_url"],
            "caption": caption, "share_to_feed": "true", "access_token": tok}
    if post.get("cover_url"):
        body["cover_url"] = post["cover_url"]
    r = requests.post(BASE + "/media", json=body, timeout=60)
    data = r.json()
    if "id" not in data:
        raise RuntimeError("create failed: " + json.dumps(data)[:300])
    return data["id"]


def wait_finished(cid, tok, timeout=7200):
    deadline = time.time() + timeout
    last = "IN_PROGRESS"
    while time.time() < deadline:
        try:
            r = requests.get(NODE + cid + "?fields=status_code&access_token=" + tok, timeout=30)
            data = r.json()
            if "error" in data:
                raise RuntimeError("status query error: " + json.dumps(data)[:300])
            last = data.get("status_code", last)
            print(datetime.datetime.now().isoformat(), "container status:", last)
        except Exception as e:
            print("poll error (retrying):", e)
            time.sleep(10)
            continue
        if last == "FINISHED":
            return
        if last in ("ERROR", "EXPIRED"):
            raise RuntimeError("container " + last + ": " + json.dumps(data)[:300])
        time.sleep(10)
    raise RuntimeError("container still " + last + " after " + str(timeout) + "s")


def resumable_container(cid, tok):
    if not cid or read_state('mid') or read_state('publish_started'):
        return cid
    r = requests.get(NODE + cid, params={'fields': 'status_code', 'access_token': tok}, timeout=30)
    r.raise_for_status()
    data = r.json()
    if data.get('error') or not data.get('status_code'):
        raise RuntimeError('Cannot verify saved container status')
    if data['status_code'] in ('EXPIRED', 'ERROR'):
        print('saved container is terminal; replacing unpublished container', cid, data['status_code'])
        return None
    return cid


def publish(cid, tok):
    time.sleep(10)
    r = requests.post(BASE + "/media_publish", json={"creation_id": cid, "access_token": tok}, timeout=30)
    data = r.json()
    if "id" not in data:
        raise RuntimeError("publish failed: " + json.dumps(data)[:300])
    return data["id"]


def permalink(mid, tok):
    r = requests.get("https://graph.instagram.com/v21.0/" + mid + "?fields=id,permalink,timestamp,media_type&access_token=" + tok, timeout=15)
    data = r.json()
    if data.get("error") or not data.get("permalink"):
        raise RuntimeError("permalink fetch failed: " + json.dumps(data)[:200])
    return data["permalink"], data.get("timestamp", "")


def safe_mark_posted(post, mid, perm, ts):
    def apply(m):
        p = next(p for p in m['posts'] if p['id']==post['id'])
        p.update(status='posted', posted_at=ts or datetime.datetime.now(datetime.timezone.utc).isoformat(), instagram_url=perm, instagram_media_id=mid, stuck=False)
        p.pop('stuck_at', None)
    update_manifest(apply, f"auto: reel {post['id']} published [Oracle]")
    return True


def main():
    global SLUG
    if len(sys.argv) < 2:
        print("usage: gb_post_reel_standalone.py <post_id>"); sys.exit(1)
    post = find_post()
    if not post:
        print("ERROR: post not found"); sys.exit(1)
    if not reel(post):
        print(f"ERROR: {post['id']} is media_type={post.get('media_type')} — this poster is REEL-ONLY. Aborting (carousel path untouched).")
        sys.exit(1)
    SLUG = post["id"]
    if not active(post):
        print('SKIP: no active approval'); return
    if post.get('next_attempt_at') and iso(post['next_attempt_at']) > datetime.datetime.now(datetime.timezone.utc):
        print('SKIP: retry backoff'); return
    tok = token()
    print("post:", post["id"], "| video:", post.get("video_url"))

    cid = resumable_container(read_state("cid"), tok)
    if cid:
        print("resuming with existing container", cid)
    else:
        print("creating container...")
        cid = create_container(post, tok)
        write_state("cid", cid)
        print("container:", cid)

    wait_finished(cid, tok)
    write_state("cid_done", "1")

    mid = read_state("mid")
    if not mid:
        if read_state('publish_started'):
            raise RuntimeError('AMBIGUOUS_PUBLISH: reconcile account before any retry')
        print("publishing...")
        with publish_gate(post["id"], tok, REPO_DIR):
            write_state('publish_started', datetime.datetime.now(datetime.timezone.utc).isoformat())
            mid = publish(cid, tok)
            write_state("mid", mid)
        print("media_id:", mid)
    else:
        print("already published, media_id", mid)

    perm, ts = read_state("permalink"), read_state("ts")
    if not perm:
        perm, ts = permalink(mid, tok)
        write_state("permalink", perm); write_state("ts", ts)
    print("permalink:", perm)

    safe_mark_posted(post, mid, perm, ts)
    print("DONE — reel posted:", perm)


def record_failure(post_id, error):
    now = datetime.datetime.now(datetime.timezone.utc)
    # Never log request URLs (they can contain access tokens).
    detail = type(error).__name__ + ': ' + str(error).split('access_token=')[0][:500]
    def apply(m):
        p = next(p for p in m['posts'] if p['id'] == post_id)
        if not active(p): return
        count = int(p.get('attempt_count') or 0) + 1
        ambiguous = bool(read_state('publish_started'))
        p.update(attempt_count=count, last_error=detail, last_attempt_at=now.isoformat(),
                 next_attempt_at=(now + datetime.timedelta(minutes=min(60, 15 * 2**min(count-1, 2)))).isoformat())
        if count >= 4 or ambiguous:
            p.update(stuck=True, stuck_at=now.isoformat())
    update_manifest(apply, 'auto: bounded reel failure ' + post_id)


def run_locked():
    if len(sys.argv) != 2 or not all(c.isalnum() or c in '-_' for c in sys.argv[1]):
        raise SystemExit('usage: gb_post_reel_standalone.py <post_id>')
    global SLUG
    SLUG = sys.argv[1]
    # Kernel-held for the whole attempt: cron/manual launches cannot duplicate it.
    with open(os.path.expanduser('~/garybudgets/reel-' + SLUG + '.lock'), 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('SKIP_LOCKED: ' + SLUG); return
        try:
            main()
        except Exception as error:
            record_failure(SLUG, error)
            raise


if __name__ == "__main__":
    run_locked()
