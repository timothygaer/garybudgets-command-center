# The Violinist — carousel + cinematic reel

## Review state
Independent parent QA PASS received. Deployed assets and registered both exact IDs ready for in-app review; see QA.md final delivery and qa/live-assets.json for verification. **Do not approve, publish or assign a schedule.** The original build/deployment procedure below is preserved for reproduction.

- Carousel ID: `scout-1796318746902-1`
- Reel ID: `scout-1796318746902-1-reel`
- Slug: `reel-the-violinist-aaca`
- Source: https://variety.com/2026/tv/awards/annecy-winner-the-violinist-asian-academy-creative-awards-1236964323/

## Source and copy
User explicitly permitted attributed single-source coverage for this story after research could not independently corroborate the grand-final results. News slides/frames visibly state **According to Variety**. Both captions in `content.json` attribute the news, state its verification limitation, and include the full actual article URL. Only feature + animation awards and Singapore representation are reported. Japan's tally and unrelated claims are omitted. Producer checklist material is our recommendation, not reporting about this film's budget or profit.

- `content.json`: six carousel texts, both complete captions, source and exact IDs.
- `scenes.json`: six reel scene texts.
- `carousel-prompts/01.txt`–`06.txt`: exact embedded-text carousel prompts.
- `prompts/01.txt`–`06.txt`: text-free cinematic reel background prompts.
- `prepare.py`: regenerates prompts and source JSON; avoid running after editing copy without reconciling it first.

## Generation
All 12 generations use the same logged-in ChatGPT `chrome-use --session chatgpt-web`, strictly sequential. Six carousel images were generated and individually visually checked before reel-background generation. Six distinct conceptual production photographs, not purported film stills. No stock film/IP imagery was passed to the model.

`generate.py` derives from the canonical `chatgpt_web_drive.py`. First image generated successfully but the canonical broad stop-button selector misclassified completion, returning a timeout. Recovered its existing blob without regenerating. Local driver waits for a new large blob image and eight seconds to settle. The image backend returned WebP bytes under .png names; decoded/re-encoded to true PNG before QA. Final carousel resize is 1080x1350 with no added or corrected typography.

```sh
python3 scripts/reels/reel-the-violinist-aaca/generate.py --prompt-file scripts/reels/reel-the-violinist-aaca/carousel-prompts/01.txt --out public/images/scout-1796318746902-1/1.png --session chatgpt-web --timeout 300
python3 scripts/reels/reel-the-violinist-aaca/generate_backgrounds.py
```

Background runner skips existing healthy files, pauses 45 seconds between images, retries at most three times. Carousel generation was one at a time with per-slide visual QA, not the background batch runner.

## Composition and motion
`build.py` composes 1080x1920 frames with Archivo Black headlines (auto-fit), Roboto Medium 44px body and Roboto Bold 36px attribution. Off-white text, restrained red divider. Each finished text block centered within safe band x60–1020/y240–1632 and inset by at least 40px. Gradient scrim plus blurred panel behind glyphs. Type remains stationary while photographic backgrounds move.

Six scenes, 5 seconds each, 30fps, 30 seconds total:
1. Slow photographic push; attributed feature + animation wins.
2. Lateral background slide; attributed Singapore representation.
3. Hard cut to static hold; awards are not a budget.
4. Rack-focus reveal; production pipeline planning.
5. Reverse lateral background slide; financing/revisions reminder.
6. Static CTA; SAVE THIS and garybudgets.com.

Hard cuts preserve crisp text and avoid crossfading different claims. No identical Ken Burns motion applied across all six scenes. No off-safe-area progress counters. Output raw frames pipe directly to ffmpeg; no pruned temporary image sequence is required.

```sh
/usr/bin/python3 scripts/reels/reel-the-violinist-aaca/build.py --render
```

## Music (private source, licensed pool)
Selected by `scripts/reels/pick_track.py --mood warm_emotive --mark --json`; recorded usage index 106 in the existing music library. Track was unused before selection and comes from the library's owned Motion Array/local_only pool, not a public-domain assertion. `music-selection.json` records the exact private file, title and rotation evidence. The source audio stays outside the repository/public tree. Only the mixed MP4 is shipped. Twelve-second source offset, 30-second cut, stereo 44.1kHz AAC 160k, loudnorm target -16 LUFS / -1.5dBTP and entry/exit fades. Pre-render measurement is not substituted for final-file audio QA.

## Encoding and QA
H.264, 1080x1920, 30fps, full-range yuvj420p, pc/bt470bg/bt470bg/bt709 metadata, AAC stereo 44.1kHz, faststart. Cover is true 1080x1920 JPEG from final reel CTA frame, not a carousel image.

- `qa/layout.json`: exact type bboxes, margins and sampled minimum glyph contrast (asserted >=8).
- `qa/ocr.json`: macOS Vision OCR of all 12 final source frames, expected-text line comparison, hashes.
- `qa/carousel-montage.jpg`: 2x3 1080x2025 carousel montage.
- `qa/reel-montage.jpg`: 2x3 1080x2880 reel source-frame montage.
- `qa/technical.json`: deterministic existing reel_qa.py video+cover gate.
- `qa/ffprobe.json`: explicit color/audio/frame-rate verification.
- `qa/rendered-montage.jpg`: montage extracted from actual MP4, not only source frames.
- `qa/audio.json`: final integrated loudness/true peak.

Compile OCR helper and run:
```sh
swiftc -O scripts/reels/reel-the-violinist-aaca/ocr.swift -o "$TMPDIR/gb-ocr"
python3 scripts/reels/reel-the-violinist-aaca/verify_ocr.py
python3 scripts/gb_agents/reel_qa.py --check public/reels/reel-the-violinist-aaca.mp4 --cover public/reels/reel-the-violinist-aaca-cover.jpg --json
```
`verify_ocr.py` currently uses the explicit Hermes scratch path for compiled OCR binary; source itself is durable in this folder.

## Parent review and eventual registration
Review full-resolution images as needed plus both montages and actual MP4. Fresh-context independent review is not replaced by builder vision passes or OCR.

After parent PASS only: commit/push scoped assets and durable source, deploy to Vercel, fetch live exact assets and verify bytes/hash/content types. Update only these two IDs using fresh remote manifest/SHA with bounded 409/422 retries, preserving all other entries. Never commit a stale local manifest. Carousel gets six image URLs and real slide metadata. Reel gets media_type=reel, image_urls=[], absolute video_url/cover_url. Both captions from content.json. Leave approved_at/approved_by and proposed/original schedule null. Status ready is for review, not publication.

Intended asset URLs after deployment:
- https://garybudgets-command-center.vercel.app/images/scout-1796318746902-1/1.png through /6.png
- https://garybudgets-command-center.vercel.app/reels/reel-the-violinist-aaca.mp4
- https://garybudgets-command-center.vercel.app/reels/reel-the-violinist-aaca-cover.jpg

Verify rendered app modal for both exact IDs, six-slide carousel, playable reel, captions with attribution/full link and Approve & Schedule button. Schedules are assigned only at user's later approval by current approve-route slot selection; no schedule is assigned during this build.
