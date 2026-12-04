#!/usr/bin/env python3
"""Gary Budgets schedule/posted-state reconciler.

Zero-token watchdog used by Hermes cron:
- Pulls latest repo manifest.
- Cross-checks recent Instagram media captions; if a manifest post is live but not marked posted,
  marks it posted so it leaves the Queue.
- If an approved post is past its scheduled time and is not live on Instagram, moves it to the
  first available slot later this week instead of leaving it as a stale scheduled Queue item.
- If a draft/ready Queue post is past its scheduled time, moves it to the first available
  future slot automatically so stale drafts do not pile up in the Command Center.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

HOME = Path.home()
REPO = Path(os.environ.get("GB_REPO_DIR", str(HOME / "workspace/garybudgets-command-center")))
MANIFEST = REPO / "manifest.json"
TOKEN_PATH = Path(os.environ.get("GB_TOKEN_PATH", str(HOME / "Documents/Obsidian Vault/04 - Private/API Keys/Instagram Graph API Token.md.md")))
IG_ID = os.environ.get("GB_IG_ID", "17841414649666554")
LA = ZoneInfo("America/Los_Angeles") if ZoneInfo else None
MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
TZ_MAP = {"PT": "America/Los_Angeles", "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles", "ET": "America/New_York", "EST": "America/New_York", "EDT": "America/New_York", "UTC": "UTC"}
# First-available search order is chronological, with a 2-hour safety lead.
DAILY_SLOTS = [(9, 0), (12, 0), (16, 0), (19, 0)]
MIN_LEAD = timedelta(hours=float(os.environ.get("GB_RESCHEDULE_MIN_LEAD_HOURS", "2")))
# Do not move an approved post immediately after its schedule passes. The
# publisher may be running at that exact minute; rescheduling during this grace
# window can race the publisher and create confusing state changes.
PUBLISH_GRACE = timedelta(minutes=float(os.environ.get("GB_PUBLISH_GRACE_MINUTES", "45")))


def run(cmd, check=False):
    return subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True, timeout=60, check=check)


def sync_repo():
    if not (REPO / ".git").exists():
        return True
    status = run(["git", "status", "--porcelain"])
    if status.stdout.strip():
        # Local uncommitted files are a normal work-in-progress state. Keep the
        # safety check, but exit cleanly and silently so no-agent cron does not
        # spam Telegram every 15 minutes for expected local changes.
        return False
    run(["git", "fetch", "origin", "main"])
    pull = run(["git", "pull", "--ff-only", "origin", "main"])
    if pull.returncode != 0:
        raise RuntimeError("git pull --ff-only failed: " + (pull.stderr.strip()[-500:] or str(pull.returncode)))
    return True


def read_token():
    raw = TOKEN_PATH.read_text()
    return raw.split("=", 1)[1].strip() if "=" in raw else raw.strip()


def norm_text(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def caption_key(s):
    return norm_text(s)[:220]


def captions_match(a, b, min_common=30):
    """Loose caption match for detecting manually-posted reels.

    The old code required an EXACT first-220-char caption_key match, which fails
    when a reel is posted manually with a slightly different caption (e.g. a
    doubled 'REEL:' prefix, extra whitespace, or small edits). Instead, normalize
    both captions and require a long common prefix (>= min_common chars) — enough
    to be distinctive (titles differ) while tolerating prefix/formatting noise.
    """
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return False
    common = 0
    for x, y in zip(na, nb):
        if x == y:
            common += 1
        else:
            break
    return common >= min_common


def fetch_recent_instagram(limit=50):
    token = read_token()
    fields = "id,caption,media_type,permalink,timestamp"
    url = f"https://graph.instagram.com/v21.0/{IG_ID}/media?" + urlencode({"fields": fields, "limit": str(limit), "access_token": token})
    data = json.loads(urlopen(url, timeout=30).read().decode())
    return data.get("data", [])


def parse_schedule(schedule):
    sys.path.insert(0, str(REPO / 'scripts'))
    from gb_schedule import parse_schedule as parse
    return parse(schedule)


def fmt_schedule(dt):
    sys.path.insert(0, str(REPO / 'scripts'))
    from gb_schedule import fmt_schedule as fmt
    return fmt(dt)


def normalized_status(post):
    if post.get("status") == "posted" or post.get("posted_at") or post.get("instagram_url") or post.get("instagram_media_id"):
        return "posted"
    if post.get("approved_at"):
        return "approved"
    return post.get("status", "draft")


def has_usable_images(post):
    return bool(post.get("image_urls") or post.get("image_file_ids") or post.get("image_file_names"))


def this_week_end(now):
    # Sunday 23:59:59 PT
    return (now + timedelta(days=(6 - now.weekday()))).replace(hour=23, minute=59, second=59, microsecond=0)


def occupied_slots(posts):
    slots = set()
    for p in posts:
        if normalized_status(p) == "posted":
            continue
        dt = parse_schedule(p.get("proposed_schedule") or p.get("original_schedule"))
        if dt:
            slots.add(dt.astimezone(LA).strftime("%Y-%m-%dT%H:%M"))
    return slots


def first_available_this_week(posts, now, exclude_id):
    # Shared versioned policy; fail closed if the checkout hasn't received it yet.
    sys.path.insert(0, str(REPO / 'scripts'))
    from gb_schedule import next_slot
    target = next(p for p in posts if p.get('id') == exclude_id)
    return next_slot(posts, now + MIN_LEAD, target)


def main():
    if not sync_repo():
        return 0
    manifest = json.loads(MANIFEST.read_text())
    posts = manifest.get("posts", [])
    now = datetime.now(LA) if LA else datetime.now()
    recent = fetch_recent_instagram()
    changed = []

    for post in posts:
        status = normalized_status(post)
        if status != "posted":
            pc = post.get("caption", "")
            if pc:
                match = next((m for m in recent if captions_match(pc, m.get("caption", ""))), None)
                if match:
                    post["status"] = "posted"
                    post["posted_at"] = match.get("timestamp")
                    post["instagram_url"] = match.get("permalink")
                    post["instagram_media_id"] = match.get("id")
                    # A posted post is dated by posted_at; drop any stale/future
                    # schedule the reconciler may have set while it was still draft.
                    post["proposed_schedule"] = None
                    post.pop("reschedule_reason", None)
                    post.pop("rescheduled_at", None)
                    changed.append(f"marked_posted:{post.get('id')}")
                    continue
        status = normalized_status(post)
        if status != "approved" or post.get("stuck") or post.get("skipped"):
            continue
        sched = parse_schedule(post.get("proposed_schedule") or post.get("original_schedule"))
        if not sched:
            continue
        if sched.astimezone(LA) < now:
            age = now - sched.astimezone(LA)
            if status == "approved" and age <= PUBLISH_GRACE:
                # No output for this no-op state; otherwise no-agent cron deliveries
                # become noisy while the publisher is still inside its grace window.
                continue
            if status != "approved" and not has_usable_images(post):
                # Leave image-less drafts alone; they are not ready queue items yet.
                continue
            nxt = first_available_this_week(posts, now, post.get("id"))
            if not nxt:
                changed.append(f"no_slot_this_week:{post.get('id')}")
                continue
            post["proposed_schedule"] = fmt_schedule(nxt)
            post["rescheduled_at"] = now.isoformat()
            if status == "approved":
                post["reschedule_reason"] = "Approved post was past scheduled time but not found on Instagram; moved to first available slot this week."
            else:
                post["reschedule_reason"] = "Draft queue item was past scheduled time; moved automatically to the first available future slot."
            changed.append(f"rescheduled:{post.get('id')}->{post['proposed_schedule']}")

    if not changed:
        # Stay silent on no-op runs. This cron uses no_agent delivery, so any
        # stdout is sent to Telegram; idle messages become spam.
        return 0

    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    run(["git", "add", "manifest.json"])
    msg = "auto: reconcile Gary Budgets schedule state"
    commit = run(["git", "commit", "-m", msg])
    if commit.returncode != 0 and "nothing to commit" not in (commit.stdout + commit.stderr).lower():
        raise RuntimeError("git commit failed: " + (commit.stderr.strip()[-500:] or str(commit.returncode)))
    push = run(["git", "push"])
    if push.returncode != 0:
        raise RuntimeError("git push failed: " + (push.stderr.strip()[-500:] or str(push.returncode)))
    print("STATUS:changed " + ", ".join(changed))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        print("ERROR:" + str(e))
        raise
