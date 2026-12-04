# YoutubeGenerator

An agent that turns a video idea into a published YouTube video presented by an AI avatar — and
refuses to spend render credits on a weak script.

```
idea ─▶ promise ─▶ 6 hooks ─▶ HOOK GATE ─▶ script ─▶ SCRIPT GATE ─▶ title+thumbnail ─▶ TITLE GATE ─▶ description + chapters
                     ▲  rewrite weakest property │      ▲ rewrite with reasons │        ▲ rewrite with lint issues │
                     └───────────────────────────┘      └──────────────────────┘        └──────────────────────────┘
   ─▶ ✋ you approve the script ─▶ avatar render (HeyGen) ─▶ DEAD-AIR + CHAPTER GATES on the real captions
   ─▶ ✋ you approve the video ─▶ upload to YouTube (private by default, AI disclosure on)
```

## The quality gates

The gates are the scoring tools from [youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill)
(MIT), vendored unchanged under `ytgen/vendor/` — see `NOTICE.md` there.

| Gate | Tool | Passes when | On failure |
|---|---|---|---|
| Hook | `hookscore.py` | score ≥ 55 (target 72 = STRONG) across specificity, address, stakes, curiosity, brevity | the best hook is rewritten on its **weakest property** using the tool's fix hint, up to 2 rounds; still under 55 → job stops before the script is written |
| Script | built in | opens with the approved hook verbatim · length within ±15 % of minutes × 150 wpm · ≥ 3 sections of ≥ 25 words · no subscribe ask in the first 60 words | sent back to the model with every failed check listed, up to 3 drafts |
| Title + thumbnail | `title.py` | lint score ≥ 70 and none of: over length, ALL-CAPS spam, thumbnail repeating title words, thumbnail over 4 words | 6 new options with the issues listed |
| Chapters | YouTube's rules | ≥ 3 chapters, first at 0:00, each ≥ 10 s | short chapters are folded into the previous one so the block is never silently ignored |
| Dead air | `deadair.py` | no gap over 1.5 s in the rendered captions | flagged in the review before you approve publishing |

After the render, chapters are re-timed to where each section really starts in the avatar's captions,
and `chapters.py` runs on the same captions as a second opinion.

## Quick start

Python 3.9+ and nothing else (standard library only). `ffmpeg` is optional (used by the mock renderer).

```bash
cp .env.example .env                       # add ANTHROPIC_API_KEY
cp templates/voice.example.md voice.md     # describe how the channel talks

python -m ytgen new "How a container terminal decides where your box goes" --minutes 8 --run
# -> jobs/<id>/review.md : hook + scores, script, title options, description, chapters

python -m ytgen approve <id> --run         # renders the avatar video, checks dead air + chapters
python -m ytgen approve <id> --final --run # uploads (private unless YOUTUBE_PRIVACY says otherwise)
```

Other commands:

```bash
python -m ytgen reject <id> "lead with the cost, not the technology"   # rewrite with your note
python -m ytgen status
python -m ytgen run <id> --no-wait                 # check a long render without blocking
python -m ytgen approve <id> --final --at 2026-12-10T15:00:00Z   # scheduled publish
python -m ytgen check-hook "your hook"             # any gate on its own
python -m ytgen check-title "Your title" "THUMB TEXT"
```

Start with `YTGEN_AVATAR_PROVIDER=mock` and `YTGEN_PUBLISHER=mock` to run the whole loop for free.
Then switch to `heygen` (set the API key, avatar id and voice id) and `youtube`
(run `python tools/youtube_auth.py` once for the refresh token).

## Layout

```
ytgen/
  writer.py        promise, hooks, script, package, SEO — each behind its gate
  gates.py         wraps the vendored tools; returns ok + reasons
  pipeline.py      state machine and the review file
  avatar/          heygen.py (scene splitting, captions on), mock.py
  publish/         youtube.py (resumable upload, synthetic-media flag), mock.py
  vendor/youtube_agent_skill/   hookscore, hooks.json, title, chapters, deadair (MIT)
templates/voice.example.md
tools/youtube_auth.py
tests/             offline tests with a scripted model and the mocks
```

Each job lives in `jobs/<id>/`: `job.json` (every candidate and score), `review.md`, `video.mp4`,
`captions.srt`, `thumbnail.jpg`.

## Policy notes

- Every upload sets `containsSyntheticMedia: true`: the presenter is an AI avatar.
- Nothing renders without script approval; nothing publishes without final approval.
- Uploads default to private. Use the avatar and voice you have the rights to.

## Roadmap

- Shorts: 45–60 s cut from the strongest section, vertical render, its own hook gate
- TikTok, Instagram, Facebook and LinkedIn publishers behind the same interface
- Thumbnail image generation and upload (the text is already gated)
- Retention review from YouTube Analytics feeding back into the hook and script prompts
- Arabic hook formulas and scoring

## Tests

```bash
python -m unittest discover -s tests -t .
```
