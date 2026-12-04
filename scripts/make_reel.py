#!/usr/bin/env python3
"""Gary Budgets Reels pipeline — fully automated.

Takes a single topic (title + body text) and produces a complete 30s
Instagram Reel:

  1. Writes scene specs (6 designed slides at 1080×1920)
  2. Generates AI backgrounds via chatgpt-imagegen (one call per slide)
  3. Renders MP4 with crossfades, Ken Burns, progress segments, music
  4. Generates cover image
  5. Writes QA montage (2 frames per scene, 3×2 grid)
  6. Optionally updates manifest and deploys

Style: designed-slide v2 (full AI frames, text baked in) + subtle motion.
No raw text overlays. No fake UI mockups. Cinematic dark / off-white /
deep red palette consistent with carousels.

USAGE:
  python3 scripts/make_reel.py "topic title" "body text..." [--music PATH] [--out DIR]
  python3 scripts/make_reel.py --queue SLUG  (pull content from live queue API)

Environment:
  PATH must include ~/.local/bin for chatgpt-imagegen.
  Uses /Users/dit/hermes-hudui/venv/bin/python3 (PIL).
  ffmpeg at /opt/homebrew/bin/ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

# ─── paths ────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
REELS_DIR = ROOT / "public" / "reels"
BG_DIR = ROOT / "public" / "reels" / "bg"
AUDIO_DIR = ROOT / "public" / "reels" / "audio"
RENDERER = ROOT / "scripts" / "make_designed_reel.py"
PYTHON = "/Users/dit/hermes-hudui/venv/bin/python3"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
PATH = "/Users/dit/.local/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"

FPS = 30
W, H = 1080, 1920  # 9:16

# ─── scene defaults ───────────────────────────────────────────────────
SCENE_DURATIONS = [5.0, 5.0, 5.0, 5.0, 5.0, 5.0]  # 30s total
MUSIC_DEFAULT = "music-licensing-traps-bed.m4a"
MUSIC_VOLUME = 0.34

# ─── visual prompts (designed-slide style) ────────────────────────────
# These are the prompt templates — the engine fills in topic-specific
# visual subjects for each scene.
# Rule: "no text / no readable text / no logos / no fake UI" is mandatory.


def hook_visual_prompt(topic: str) -> str:
    """Scene 1: bold, high-contrast stop-the-scroll shot.

    Strong light-dark separation. A person actively DOING the thing,
    NOT a static desk. Shallow depth of field, one light source.
    Dark background dominates. Eye goes straight to the future text area.
    """
    return (
        f"Cinematic dark film-production scene, HIGH CONTRAST strong light-dark "
        f"separation. A FILMMAKER actively doing the thing related to {topic}. "
        f"Shallow depth of field, one warm practical light source (desk lamp, "
        f"monitor glow). Dark charcoal background dominates. NO text, NO readable "
        f"text, NO logos, NO fake UI. Moody, amber and deep red accents. "
        f"Film still aesthetic, 9:16 vertical."
    )


def value_visual_prompt(i: int, topic: str) -> str:
    """Scenes 2-5: contextual production-world shots that illustrate each
    value point. No people doing the main action — supporting visuals."""
    subjects = {
        2: f"film production environment illustrating {topic}, empty set with "
           f"production equipment, dramatic lighting",
        3: f"close-up of film production tools or documents related to {topic}, "
           f"moody, shallow focus, cinematic",
        4: f"film production workspace showing common mistakes or pitfalls related "
           f"to {topic}, dim lighting, realistic textures",
        5: f"film production scene showing forward-thinking approach to {topic}, "
           f"a filmmaker looking at materials with determination, warm practical "
           f"light",
    }
    subj = subjects.get(i, f"film production scene related to {topic}")
    return (
        f"Cinematic dark film-production scene illustrating {subj}. "
        f"NO text, NO readable text, NO logos, NO fake UI. "
        f"Moody, amber and deep red accents, film still aesthetic, 9:16."
    )


def cta_visual_prompt() -> str:
    """Scene 6: CTA frame — filmmaker at work, app implied, URL zone clear."""
    return (
        f"Cinematic dark film-production scene, a filmmaker at a desk with a "
        f"laptop showing a budget spreadsheet, warm practical lamp, amber and "
        f"deep red tones, dark charcoal background. NO text, NO readable text, "
        f"NO logos, NO fake UI. Space at top for CTA text. 9:16 vertical."
    )


# ─── scene text (designed-slide v2 — text baked INTO the AI image) ─────
# These prompts tell the AI to place EXACT text onto the generated frame.
# For the kinetic-text engine, we use the old spec.json format.
# For designed-slide v2, the AI renders the text directly into the image.


def hook_text_prompt(topic: str = "") -> str:
    """The hook that appears ON the slide (rendered by AI)."""
    if topic:
        return topic
    return "HOLLYWOOD IS USING AI RIGHT NOW — AND IT'S NOT WHAT YOU THINK"


def value_text_prompts(topics: list[str] | None = None) -> list[str]:
    """Scenes 2-5: value points rendered into the image."""
    if topics:
        return topics
    return [
        f"50+ AI tools in production\nAlready used on 1,000+ films\nSaving millions in post-production\nBut no one talks about the risk",
        "AI script breakdowns\nCut below-the-line guesswork by 40%\nPredictable budget ranges\nDay-count accuracy improving",
        "Black box estimation\nAI hallucinates crew needs\nBias toward big-budget patterns\nNo way to audit the logic",
        "The smart way forward\nUse AI for estimation only\nHuman overrides everything\nFinal numbers stay in YOUR hands",
    ]


def cta_text_prompt(topic: str = "") -> str:
    """Scene 6: CTA rendered into the image."""
    if topic:
        return f"{topic}\ngarybudgets.com"
    return "BUILD BUDGETS THAT ACTUALLY WORK\ngarybudgets.com"


# ─── spec generators ─────────────────────────────────────────────────

def write_kinematic_spec(slug: str, title: str, scenes: list[dict],
                         music: str, music_volume: float,
                         out_dir: Path | None = None) -> Path:
    """Write spec.json for the kinetic-text engine.

    Each scene has: name, duration, bg filename, kenburns motion,
    and blocks (headline / sub / check with lines, stagger, delay, y pos).
    """
    out_dir = out_dir or (ROOT / "scripts" / "reels" / slug)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec = {
        "slug": slug,
        "title": title,
        "fps": FPS,
        "music": f"public/reels/{music}",
        "music_volume": music_volume,
        "scenes": scenes,
    }

    path = out_dir / "spec.json"
    path.write_text(json.dumps(spec, indent=2))
    return path


def write_designed_spec(slug: str, title: str, scenes: list[dict],
                        music: str, music_volume: float,
                        out_dir: Path | None = None) -> Path:
    """Write designed.json for the designed-slide v2 renderer.

    Each scene has: img (path to AI-generated frame), duration, motion.
    """
    out_dir = out_dir or (ROOT / "scripts" / "reels" / slug)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec = {
        "slug": slug,
        "title": title,
        "music": f"public/reels/{music}",
        "music_volume": music_volume,
        "out_video": f"public/reels/{slug}.mp4",
        "out_montage": f"public/reels/{slug}-montage.jpg",
        "scenes": scenes,
    }

    path = out_dir / "designed.json"
    path.write_text(json.dumps(spec, indent=2))
    return path


# ─── content extraction from queue ───────────────────────────────────

def fetch_queue_entry(slug: str) -> dict | None:
    """Pull a single entry from the live queue API."""
    try:
        import urllib.request
        req = urllib.request.Request(
            "https://garybudgets-command-center.vercel.app/api/queue",
            headers={"User-Agent": "make_reel.py"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        queue = data.get("queue", []) if isinstance(data, dict) else data
        for item in queue:
            if item.get("slug", "") == slug:
                return item
        return None
    except Exception as e:
        print(f"[ERROR] Failed to fetch queue: {e}")
        return None


def extract_topic_content(entry: dict) -> tuple[str, str]:
    """Pull title + content from a queue entry, return (title, body)."""
    title = entry.get("title", "").replace(" (Reel)", "")
    content = entry.get("content", entry.get("caption", ""))
    return title, content


# ─── main pipeline ───────────────────────────────────────────────────

def build_reel(topic_title: str, topic_body: str,
               slug: str | None = None,
               music: str | None = None,
               output_dir: str | None = None,
               engine: str = "designed",
               text_hooks: list[str] | None = None) -> Path:
    """Build a complete reel from a topic.

    If text_hooks is provided, it replaces the default text prompts.
    Must contain exactly 6 strings: [hook, val1, val2, val3, val4, cta].

    Returns the path to the final MP4.
    """
    # Normalize slug
    if not slug:
        slug = topic_title.lower().replace(" ", "-").replace("'", "").replace(
            "&", "and").replace(",", "").replace("/", "-")
        slug = slug[:40]  # filesystem safety
    slug = f"reel-{slug}"

    print(f"=== REEL: {topic_title} ===")
    print(f"Slug: {slug}")

    # 1. Set up directories
    slug_bg = REELS_DIR / "bg" / slug
    slug_bg.mkdir(parents=True, exist_ok=True)
    REELS_DIR.mkdir(parents=True, exist_ok=True)

    # 2. Choose music (rotate, avoid recent tracks)
    if not music:
        music = MUSIC_DEFAULT

    # 3. Generate 6 designed-slide frames (AI renders text INTO image)
    print(f"\n[1/4] Generating 6 AI frames...")
    prompts = [hook_visual_prompt(topic_title)]
    for i in range(2, 6):
        prompts.append(value_visual_prompt(i, topic_title))
    prompts.append(cta_visual_prompt())

    # Text prompts for the AI (baked into the image)
    if text_hooks:
        text_prompts = list(text_hooks)  # use provided text directly
    else:
        text_prompts = [hook_text_prompt()]
        text_prompts.extend(value_text_prompts())
        text_prompts.append(cta_text_prompt())

    frames = []
    env = dict(os.environ)
    env["PATH"] = PATH

    for i, (visual, text) in enumerate(zip(prompts, text_prompts)):
        n = i + 1
        fname = f"{n:02d}.jpg"
        out = slug_bg / fname
        prompt = f"{visual}\n\nEXACT TEXT TO PLACE ON THE SLIDE:\n{text}"

        cmd = [
            "chatgpt-imagegen", prompt,
            "--size", "1080x1920",
            "--format", "jpeg",
            "--backend", "web",
            "-o", str(out),
        ]

        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               env=env, timeout=280)
            if r.returncode != 0 or not out.exists() or out.stat().st_size < 500_000:
                print(f"  Frame {n}: FAILED ({r.stderr[-200:]})")
                return Path()
            print(f"  Frame {n}: {out.stat().st_size / 1024:.0f}KB ✓")
        except subprocess.TimeoutExpired:
            print(f"  Frame {n}: TIMEOUT")
            return Path()

        frames.append({"img": f"public/reels/bg/{slug}/{fname}", "duration": SCENE_DURATIONS[i], "motion": "zoom_in"})

    # 4. Write designed.json spec
    print(f"\n[2/4] Writing spec...")
    designed_spec = write_designed_spec(
        slug, topic_title.replace(" (Reel)", ""),
        frames, music, MUSIC_VOLUME
    )
    print(f"  {designed_spec}")

    # 5. Render MP4
    print(f"\n[3/4] Rendering MP4 ({len(frames)} scenes, {sum(d for _,d in frames)}s)...")
    r = subprocess.run(
        [PYTHON, str(RENDERER), str(designed_spec)],
        capture_output=True, text=True, env=env, timeout=1200
    )
    if r.returncode != 0:
        print(f"  RENDER FAILED: {r.stderr[-300:]}")
        return Path()
    print(f"  {r.stdout.strip()}")

    mp4 = REELS_DIR / f"{slug}.mp4"
    if not mp4.exists():
        print(f"  ERROR: No output at {mp4}")
        return Path()

    print(f"  MP4: {mp4} ({mp4.stat().st_size / 1024 / 1024:.1f}MB)")

    # 6. Generate cover image
    print(f"\n[4/4] Generating cover image...")
    cta_frame = slug_bg / "06.jpg"
    if cta_frame.exists():
        cover = REELS_DIR / f"{slug}-cover.jpg"
        code = (
            f"from PIL import Image\n"
            f"im = Image.open({cta_frame!r}).convert('RGB')\n"
            f"im = im.resize((1080, 1920), Image.LANCZOS)\n"
            f"im.save({cover!r}, 'JPEG', quality=90)\n"
        )
        subprocess.run([PYTHON, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ))
        print(f"  Cover: {cover} ({cover.stat().st_size / 1024:.0f}KB)")

    print(f"\n✓ DONE: {mp4}")
    return mp4


# ─── CLI ──────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="Gary Budgets Reels pipeline")
    ap.add_argument("topic", nargs="?", help="Topic title")
    ap.add_argument("body", nargs="?", help="Topic body/content")
    ap.add_argument("--slug", help="Custom slug (auto-generated if omitted)")
    ap.add_argument("--music", help="Music filename (default: music-licensing-traps-bed.m4a)")
    ap.add_argument("--out", help="Output directory (default: public/reels)")
    ap.add_argument("--queue", help="Fetch content from queue by slug")
    ap.add_argument("--engine", choices=["designed", "kinetic"], default="designed",
                    help="Renderer: designed-slide v2 (default) or kinetic-text")
    ap.add_argument("--montage-only", action="store_true",
                    help="Only generate QA montage from existing frames")
    ap.add_argument("--text-hook", help="Scene 1 hook text (AI renders into image)")
    ap.add_argument("--text-val1", help="Scene 2 value text")
    ap.add_argument("--text-val2", help="Scene 3 value text")
    ap.add_argument("--text-val3", help="Scene 4 value text")
    ap.add_argument("--text-val4", help="Scene 5 value text")
    ap.add_argument("--text-cta", help="Scene 6 CTA text")

    args = ap.parse_args()

    if args.queue:
        entry = fetch_queue_entry(args.queue)
        if not entry:
            print(f"ERROR: No queue entry found for slug '{args.queue}'")
            sys.exit(1)
        title, body = extract_topic_content(entry)
    elif args.topic and args.body:
        title, body = args.topic, args.body
    else:
        ap.print_help()
        sys.exit(1)

    # Build text_hooks from CLI args if any are provided
    text_hooks = None
    if args.text_hook or args.text_val1 or args.text_val4:
        text_hooks = [
            args.text_hook or "HOLLYWOOD IS USING AI RIGHT NOW",
            args.text_val1 or "AI tools in production\nCut guesswork by 40%",
            args.text_val2 or "Black box estimation\nAI hallucinates crew needs",
            args.text_val3 or "Bias toward big-budget patterns\nNo audit trail",
            args.text_val4 or "The smart way forward\nHuman overrides everything",
            args.text_cta or "BUILD BUDGETS THAT ACTUALLY WORK\ngarybudgets.com",
        ]

    out = build_reel(title, body, slug=args.slug, music=args.music,
                     output_dir=args.out, engine=args.engine,
                     text_hooks=text_hooks)

    if out.exists():
        print(f"\nReel saved to: {out}")
        # Copy to Desktop if requested
        if args.out == "desktop":
            import shutil
            dst = Path.home() / "Desktop" / out.name
            shutil.copy2(out, dst)
            print(f"Copied to Desktop: {dst}")


if __name__ == "__main__":
    main()
