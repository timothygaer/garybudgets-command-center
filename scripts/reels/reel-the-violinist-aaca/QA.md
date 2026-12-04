# Local build QA — awaiting independent parent review

## PASS: builder checks (not independent approval)
- Carousel: six true PNG slides, 1080x1350, exact embedded text; individually inspected using vision before next carousel slide generation.
- Reel: six generated cinematic backgrounds, locally composed exact typography, 30-second H.264 MP4, 1080x1920 at 30fps.
- OCR: 12/12 final source images passed expected-line comparison with no missing lines; 6/6 actual encoded video midframes passed separately.
- Readable attribution: carousel slides 1–3 and reel scenes 1–2 say `According to Variety`.
- Both captions contain the exact full article URL once and attribute the report to Variety. Both explicitly disclose lack of independent corroboration; advice is labeled separately.
- Layout: minimum safe-band inset 50px; minimum sampled glyph contrast 10.9646:1.
- Existing deterministic video + cover QA: all pass (`technical.json`).
- Encoding: 1080x1920, h264/yuvj420p, 30/1 fps, pc/bt470bg color metadata, AAC stereo 44100Hz; faststart moov at start; 30.000 seconds.
- Final video size: 4,721,025 bytes.
- Final audio: -15.84 LUFS integrated; -1.01 dBTP true peak (measured actual encoded MP4).
- Cover: true JPEG 1080x1920 from reel CTA frame.
- Music: unused owned-library bed selected and marked once at rotation index 106; source file stays private outside repo. No separate downloadable audio created.
- Six distinct backgrounds, mixed motion: push, lateral slide, static hard cut, rack focus, reverse lateral slide, static CTA. Text stationary throughout.

## Independent review handoff
- `qa/carousel-montage.jpg` (2x3)
- `qa/reel-montage.jpg` (2x3 source-frame preview)
- `qa/rendered-montage.jpg` (2x3 frames extracted from actual encoded MP4)
- Actual MP4: `public/reels/reel-the-violinist-aaca.mp4`
- Exact copy: `content.json`, `scenes.json`

Builder vision found no content/layout failures. Reel vision noted that the first two violin photographs are similar in subject but distinct shots; accepted by builder, parent can judge independently. No independent PASS has been claimed.

## Safety and remaining steps
No deploy, manifest registration, approval, publication, or schedule changes performed. Live exact targets remain existing empty ready placeholders, with null approval/schedule fields; see `qa/live-queue-before-review.json`. User requested parent quality gate before final deployment. After parent PASS: deploy scoped assets, verify live bytes/hashes and rendered app, fresh-SHA patch only these two records, leave approval/schedule unset.

Repo changes limited to this content's source/assets plus music rotation bookkeeping. Pre-existing untracked `scripts/make_reel.py` untouched. Do not accidentally stage it. No local manifest edits.

## Issues resolved
- First generation timed out despite an existing completed image: recovered browser blob without regenerating.
- Backend supplied WebP under .png: re-encoded PNG before QA; no visual typography repair/compositing was used for carousel.
- Referenced repository OCR Swift helper absent: created a durable post-scoped Vision OCR source and compiled to allowed scratch directory.
- Existing designed renderer has identical motion fallback and montage/crossfade pitfalls; used post-scoped `build.py` for distinct background-only motion, fixed typography and actual MP4-derived montage.
