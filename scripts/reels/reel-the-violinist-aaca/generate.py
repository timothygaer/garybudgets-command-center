#!/usr/bin/env python3
"""Drive ChatGPT image generation through the chrome-use relay.

Use when the chatgpt-imagegen / image-use CLI cannot see ChatGPT's current UI
(its composer selectors are older than the page): every CLI attempt fails in
~18s with a false "login wall", while the page is in fact signed in. This talks
to the SAME logged-in Chrome the CLI uses and was verified producing 1.9MB
1122x1402 slide PNGs at ~70s each.

Usage:
    python3 chatgpt_web_drive.py --prompt-file /tmp/prompt.txt --out slide.png
    python3 chatgpt_web_drive.py --prompt "a dark cinematic slide" --out s.png --session chatgpt-web

Prompt text is sent with newlines preserved (a plain `fill` would submit on the
first newline). Exit codes: 0 ok, 2 no composer, 3 no image in timeout, 4 save failed.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time

CHROME = os.environ.get("CHROME_USE", "chrome-use")


def cu(session, *args, timeout=240):
    r = subprocess.run([CHROME, "--session", session, *args],
                       capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


INSERT_JS = """(() => {
  const ta = document.querySelector('#prompt-textarea') || document.querySelector('div[contenteditable="true"]');
  if (!ta) return 'NO_COMPOSER';
  ta.focus();
  document.execCommand('selectAll', false, null);
  document.execCommand('insertText', false, %s);
  return 'INSERTED:' + (ta.innerText || '').length;
})()"""

SEND_JS = """(() => {
  const b = document.querySelector('button[data-testid="send-button"]')
        || [...document.querySelectorAll('button')].find(x => (x.getAttribute('aria-label')||'').toLowerCase().includes('send'));
  if (b) { b.click(); return 'CLICKED'; }
  return 'NO_SEND';
})()"""

POLL_JS = """(() => {
  const imgs = [...document.querySelectorAll('img')]
    .filter(i => i.naturalWidth >= 700 && (i.src||'').startsWith('blob:'));
  const stop = !!document.querySelector('button[data-testid="stop-button"]')
    || [...document.querySelectorAll('button')].some(b => /stop/i.test(b.getAttribute('aria-label')||''));
  return JSON.stringify({streaming: stop, n: imgs.length,
    last: imgs.length ? {w:imgs[imgs.length-1].naturalWidth, h:imgs[imgs.length-1].naturalHeight} : null});
})()"""

BLOB_SRC_JS = ("([...document.querySelectorAll('img')]"
               ".filter(i=>(i.src||'').startsWith('blob:')&&i.naturalWidth>700).pop()||{}).src")


def eval_js(session, js, timeout=180):
    return cu(session, "eval", js, timeout=timeout)


def count_images(session):
    raw = eval_js(session, POLL_JS)
    try:
        start = raw.index("{")
        return json.loads(raw[start:raw.rindex("}") + 1]).get("n", 0)
    except Exception:
        return 0


def send(session, prompt):
    out = eval_js(session, INSERT_JS % json.dumps(prompt))
    if "NO_COMPOSER" in out:
        return False
    time.sleep(2)
    if "NO_SEND" in eval_js(session, SEND_JS):
        eval_js(session, """(() => { const ta=document.querySelector('#prompt-textarea');
          if(!ta) return 'NO_TA';
          ta.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true,cancelable:true}));
          return 'ENTER_SENT'; })()""")
    return True


def wait_image(session, prev, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        raw = eval_js(session, POLL_JS)
        try:
            start = raw.index("{")
            d = json.loads(raw[start:raw.rindex("}") + 1])
        except Exception:
            time.sleep(6)
            continue
        if d.get("last") and d["n"] > prev:
            time.sleep(8)  # Generated blob is present; broad stop selector misfires.
            return d["last"]
        time.sleep(6)
    return None


def get_blob_url(session):
    for line in reversed(eval_js(session, BLOB_SRC_JS).strip().splitlines()):
        if line.strip().startswith("blob:"):
            return line.strip()
    return None


CAPTURE_JS = """(async () => {
  const im=[...document.querySelectorAll('img')].filter(i=>(i.src||'').startsWith('blob:')&&i.naturalWidth>700).pop();
  if(!im) return 'NO_IMG';
  const rb=await fetch(im.src); const bytes=new Uint8Array(await rb.arrayBuffer()); let bin='';
  const CH=8192; for(let i=0;i<bytes.length;i+=CH){ bin+=String.fromCharCode.apply(null,bytes.subarray(i,i+CH)); }
  window.__imgB64=btoa(bin);
  return JSON.stringify({raw:bytes.length,b64:window.__imgB64.length});
})()"""


def save_via_b64(session, dest):
    """Fallback when `download-url` is unavailable: pull bytes out of the page."""
    out = eval_js(session, CAPTURE_JS, timeout=240)
    total = 0
    for line in out.splitlines():
        if '"raw"' in line:
            try:
                start = line.index("{")
                total = json.loads(line[start:line.rindex("}") + 1])["b64"]
            except Exception:
                pass
    if not total:
        return False
    parts, off = [], 0
    while off < total:
        raw = eval_js(session, "window.__imgB64.substr(%d, 100000)" % off)
        piece = ""
        for line in raw.splitlines():
            s = line.strip()
            if len(s) > len(piece) and re.fullmatch(r"[A-Za-z0-9+/=]+", s):
                piece = s
        if not piece:
            return False
        parts.append(piece)
        off += len(piece)
    data = base64.b64decode("".join(parts))
    with open(dest, "wb") as f:
        f.write(data)
    return os.path.getsize(dest) > 500_000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt")
    ap.add_argument("--prompt-file")
    ap.add_argument("--out", required=True)
    ap.add_argument("--session", default="chatgpt-web")
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args()
    prompt = a.prompt if a.prompt else open(a.prompt_file).read()

    cu(a.session, "open", "https://chatgpt.com/", timeout=120)
    time.sleep(6)
    before = count_images(a.session)
    if not send(a.session, prompt):
        print("NO_COMPOSER — is ChatGPT open and signed in in that Chrome profile?")
        sys.exit(2)
    img = wait_image(a.session, before, timeout=a.timeout)
    if not img:
        print("no image produced in %ds" % a.timeout)
        sys.exit(3)
    print("generated %sx%s" % (img["w"], img["h"]), flush=True)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if os.path.exists(a.out):
        os.remove(a.out)
    url = get_blob_url(a.session)
    if url:
        cu(a.session, "download-url", url, a.out, timeout=300)
    if os.path.exists(a.out) and os.path.getsize(a.out) > 500_000:
        print("saved %s (%dKB)" % (a.out, os.path.getsize(a.out) // 1024))
        return
    if save_via_b64(a.session, a.out):
        print("saved %s (%dKB, base64 fallback)" % (a.out, os.path.getsize(a.out) // 1024))
        return
    print("save failed")
    sys.exit(4)


if __name__ == "__main__":
    main()
